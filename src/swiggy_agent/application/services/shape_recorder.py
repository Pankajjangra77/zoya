"""Records real Food responses through a scripted, read-only call sequence.

Each step derives its arguments from earlier results (address → restaurant → menu ...). The
recorder checks every tool's live annotations and refuses anything that is not read-only,
independently of the production write guard (defence in depth).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from swiggy_agent.application.ports.mcp import JsonObject, McpToolClient
from swiggy_agent.application.services.shapes import Shape, shape_of
from swiggy_agent.domain.errors import PolicyViolation, UpstreamError
from swiggy_agent.domain.ids import UserHash
from swiggy_agent.domain.servers import SwiggyServer

Context = dict[str, str]
ArgsBuilder = Callable[[Context], JsonObject | None]  # None = skip (prerequisite missing)
Extractor = Callable[[Mapping[str, Any], Context], None]


@dataclass(frozen=True, slots=True)
class RecordingStep:
    tool: str
    args: ArgsBuilder
    extract: Extractor = field(default=lambda _data, _ctx: None)


@dataclass(frozen=True, slots=True)
class Recording:
    tool: str
    raw: Mapping[str, Any] | None
    shape: Shape | None
    skipped: str | None = None


def payload(structured: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """The ``data`` object inside Swiggy's ``{success, data, message}`` envelope."""
    if not structured:
        return {}
    data = structured.get("data", structured)
    return data if isinstance(data, Mapping) else {}  # pyright: ignore[reportUnknownVariableType]


class ShapeRecorder:
    def __init__(self, client: McpToolClient, server: SwiggyServer) -> None:
        self._client = client
        self._server = server

    async def record(self, user: UserHash, steps: list[RecordingStep]) -> list[Recording]:
        ctx: Context = {}
        out: list[Recording] = []
        for step in steps:
            out.append(await self._run(user, step, ctx))
        return out

    async def _run(self, user: UserHash, step: RecordingStep, ctx: Context) -> Recording:
        traits = await self._client.tool_traits(user, self._server, step.tool)
        if not traits.read_only:
            raise PolicyViolation(f"recorder refuses non-read-only tool '{step.tool}'")
        args = step.args(ctx)
        if args is None:
            return Recording(step.tool, None, None, skipped="prerequisite missing")
        try:
            result = await self._client.call_tool(user, self._server, step.tool, args)
        except UpstreamError as exc:
            return Recording(step.tool, None, None, skipped=f"{type(exc).__name__}: {exc}")
        structured = result.structured or {}
        step.extract(payload(structured), ctx)
        return Recording(step.tool, structured, shape_of(structured))
