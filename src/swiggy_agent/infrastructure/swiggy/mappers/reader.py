"""A typed, path-aware reader over untrusted JSON.

Swiggy mixes numeric types (``inStock`` is ``1``/``0`` in one tool and a bool in another,
``rating`` is a number or a string, ``orderTotal`` is a string of rupees). Every coercion lives
here, so the mappers stay declarative and every failure names the exact path that drifted.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from swiggy_agent.domain.errors import ResponseShapeError
from swiggy_agent.domain.money import Money


class Node:
    """A JSON object at ``path`` inside the response of ``tool``."""

    __slots__ = ("_data", "path", "tool")

    def __init__(self, tool: str, data: object, path: str = "$") -> None:
        if not isinstance(data, Mapping):
            raise ResponseShapeError(tool, path, f"expected an object, got {type(data).__name__}")
        self.tool = tool
        self.path = path
        self._data = cast(Mapping[str, object], data)

    # ----- presence ------------------------------------------------------------------------
    def has(self, key: str) -> bool:
        return self._data.get(key) is not None

    def _raw(self, key: str) -> object:
        value = self._data.get(key)
        if value is None:
            raise self._fail(key, "missing")
        return value

    def _fail(self, key: str, problem: str) -> ResponseShapeError:
        return ResponseShapeError(self.tool, f"{self.path}.{key}", problem)

    # ----- scalars -------------------------------------------------------------------------
    def str(self, key: str) -> str:
        value = self._raw(key)
        if isinstance(value, bool) or not isinstance(value, str | int):
            raise self._fail(key, f"expected a string, got {type(value).__name__}")
        return str(value)

    def opt_str(self, key: str) -> str | None:
        return self.str(key) if self.has(key) else None

    def flag(self, key: str, default: bool | None = None) -> bool:
        """Accept ``true``/``false`` and Swiggy's ``1``/``0``."""
        if not self.has(key):
            if default is None:
                raise self._fail(key, "missing")
            return default
        value = self._raw(key)
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return value == 1
        raise self._fail(key, f"expected a boolean, got {value!r}")

    def opt_flag(self, key: str) -> bool | None:
        return self.flag(key) if self.has(key) else None

    def opt_int(self, key: str) -> int | None:
        if not self.has(key):
            return None
        value = self._raw(key)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise self._fail(key, f"expected a number, got {type(value).__name__}")
        return int(value)

    def opt_float(self, key: str) -> float | None:
        """Numbers or numeric strings (``"4.5"``); non-numeric strings such as ``"--"`` → None."""
        if not self.has(key):
            return None
        value = self._raw(key)
        if isinstance(value, bool):
            raise self._fail(key, "expected a number, got bool")
        if isinstance(value, int | float):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return None
        raise self._fail(key, f"expected a number, got {type(value).__name__}")

    def money(self, key: str) -> Money:
        """A rupee amount sent as a number or a string; converted to exact paise."""
        value = self._raw(key)
        if isinstance(value, bool) or not isinstance(value, int | float | str):
            raise self._fail(key, f"expected a rupee amount, got {type(value).__name__}")
        try:
            return Money.from_rupees(value)
        except ValueError as exc:
            raise self._fail(key, str(exc)) from exc

    def money_or_zero(self, key: str) -> Money:
        return self.money(key) if self.has(key) else Money.zero()

    def strs(self, key: str) -> tuple[str, ...]:
        if not self.has(key):
            return ()
        value = self._raw(key)
        if not isinstance(value, list):
            raise self._fail(key, "expected a list")
        items = cast(list[object], value)
        return tuple(str(v) for v in items if isinstance(v, str))

    # ----- nesting -------------------------------------------------------------------------
    def obj(self, key: str) -> Node:
        return Node(self.tool, self._raw(key), f"{self.path}.{key}")

    def opt_obj(self, key: str) -> Node | None:
        return self.obj(key) if self.has(key) else None

    def objs(self, key: str) -> list[Node]:
        if not self.has(key):
            return []
        value = self._raw(key)
        if not isinstance(value, list):
            raise self._fail(key, "expected a list")
        items = cast(list[object], value)
        return [Node(self.tool, v, f"{self.path}.{key}[{i}]") for i, v in enumerate(items)]
