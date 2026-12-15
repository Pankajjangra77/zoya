"""Value-free JSON shapes: the structure of a response without any of its data.

Swiggy publishes no output schemas, so we record what real responses look like by keeping only
the structure. Shapes hold key names and type names, never values, so recordings made on a
real account can be committed while the raw responses stay local. The mock server is then
checked against these shapes (``missing_paths``), which keeps the mock honest.

Shape grammar (plain JSON, easy to diff):
    leaf   -> "string" | "number" | "boolean" | "null" | "a|b" (union, sorted)
    object -> {"field": shape, "maybe?": shape}  (a "?" suffix means some samples lacked it)
    array  -> [shape]  (all elements merged) or [] (only ever seen empty)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

Shape = str | dict[str, "Shape"] | list["Shape"]

_OPTIONAL = "?"


def shape_of(value: object) -> Shape:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, Mapping):
        items: Mapping[object, object] = value  # pyright: ignore[reportUnknownVariableType]
        return {str(k): shape_of(v) for k, v in items.items()}
    if isinstance(value, Sequence):
        elements: Sequence[object] = value  # pyright: ignore[reportUnknownVariableType]
        merged: Shape | None = None
        for element in elements:
            merged = shape_of(element) if merged is None else merge(merged, shape_of(element))
        return [] if merged is None else [merged]
    return "unknown"


def merge(a: Shape, b: Shape) -> Shape:
    """Least shape covering both. Fields seen in only one object become optional."""
    if isinstance(a, dict) and isinstance(b, dict):
        return _merge_objects(a, b)
    if isinstance(a, list) and isinstance(b, list):
        if not a or not b:
            return a or b
        return [merge(a[0], b[0])]
    return _union(a, b)


def _merge_objects(a: dict[str, Shape], b: dict[str, Shape]) -> dict[str, Shape]:
    plain_a = {_bare(k): (k, v) for k, v in a.items()}
    plain_b = {_bare(k): (k, v) for k, v in b.items()}
    out: dict[str, Shape] = {}
    for name in sorted(plain_a.keys() | plain_b.keys()):
        in_a, in_b = plain_a.get(name), plain_b.get(name)
        if in_a and in_b:
            optional = in_a[0].endswith(_OPTIONAL) or in_b[0].endswith(_OPTIONAL)
            out[name + (_OPTIONAL if optional else "")] = merge(in_a[1], in_b[1])
        elif in_a or in_b:
            out[name + _OPTIONAL] = (in_a or in_b or ("", "null"))[1]
    return out


def _union(a: Shape, b: Shape) -> Shape:
    if isinstance(a, str) and isinstance(b, str):
        return "|".join(sorted(set(a.split("|")) | set(b.split("|"))))
    return f"{_kind(a)}|{_kind(b)}" if _kind(a) != _kind(b) else a


def _kind(shape: Shape) -> str:
    if isinstance(shape, dict):
        return "object"
    if isinstance(shape, list):
        return "array"
    return shape


def _bare(key: str) -> str:
    return key[:-1] if key.endswith(_OPTIONAL) else key


def missing_paths(reference: Shape, candidate: Shape, path: str = "$") -> list[str]:
    """Paths the reference has (required, non-null) that the candidate lacks or types differently.

    Used as "does the mock produce at least what the real server produces?". Optional
    reference fields and null-only leaves are not required.
    """
    if isinstance(reference, dict):
        if not isinstance(candidate, dict):
            return [f"{path}: expected object, got {_kind(candidate)}"]
        found = {_bare(k): v for k, v in candidate.items()}
        problems: list[str] = []
        for key, sub in reference.items():
            if key.endswith(_OPTIONAL):
                continue
            if key not in found:
                problems.append(f"{path}.{key}: missing")
            else:
                problems.extend(missing_paths(sub, found[key], f"{path}.{key}"))
        return problems
    if isinstance(reference, list):
        if not isinstance(candidate, list):
            return [f"{path}: expected array, got {_kind(candidate)}"]
        if not reference or not candidate:
            return []
        return missing_paths(reference[0], candidate[0], f"{path}[]")
    return _leaf_problems(reference, candidate, path)


def _leaf_problems(reference: str, candidate: Shape, path: str) -> list[str]:
    ref_types = set(reference.split("|")) - {"null"}
    if not ref_types:
        return []
    cand_types = (
        set(_kind(candidate).split("|")) if isinstance(candidate, str) else {_kind(candidate)}
    )
    if ref_types & cand_types:
        return []
    return [f"{path}: expected {reference}, got {_kind(candidate)}"]
