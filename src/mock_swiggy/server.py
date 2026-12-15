"""The mock Food MCP server: Swiggy's exact tool definitions, a seeded world, and fault layers.

Request path::

    HTTP  -> FaultMiddleware   bearer check; http / apply_then_fail / latency faults
    MCP   -> on_call_tool      schema validation -> world faults -> handler -> CallToolResult

It runs like Swiggy: streamable HTTP in stateless JSON mode at ``/food``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, cast

import mcp.types as mcp_types
from jsonschema import Draft202012Validator
from mcp.server.lowlevel import Server

from mock_swiggy.catalog import DEFAULT_NOW, build_catalog
from mock_swiggy.handlers import Outcome, run
from mock_swiggy.scenario import FaultRule, Scenario
from mock_swiggy.world import World

SNAPSHOT = Path(__file__).resolve().parents[2] / "contracts" / "swiggy" / "food.tools.json"
PATH = "/food"

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


@cache
def tool_definitions() -> tuple[dict[str, Any], ...]:
    data: dict[str, Any] = json.loads(SNAPSHOT.read_text("utf-8"))
    return tuple(data["tools"])


def _tools() -> list[mcp_types.Tool]:
    return [
        mcp_types.Tool(
            name=t["name"],
            description=t["description"],
            input_schema=t["input_schema"],
            annotations=mcp_types.ToolAnnotations(**t["annotations"]) if t["annotations"] else None,
        )
        for t in tool_definitions()
    ]


@cache
def _validators() -> dict[str, Draft202012Validator]:
    return {t["name"]: Draft202012Validator(t["input_schema"]) for t in tool_definitions()}


def validation_error(tool: str, args: dict[str, Any]) -> str | None:
    """First schema violation, worded like Swiggy's errors ("Missing ..." / "Invalid ...")."""
    validator = _validators().get(tool)
    if validator is None:
        return f"Invalid tool: {tool}"
    # jsonschema's stubs leave iter_errors partly untyped; the result is a ValidationError.
    error = next(iter(validator.iter_errors(args)), None)  # pyright: ignore[reportUnknownMemberType]
    if error is None:
        return None
    if error.validator == "required":
        return f"Missing required argument: {error.message.split(chr(39))[1]}"
    where = ".".join(str(p) for p in error.absolute_path) or "input"
    return f"Invalid {where}: {error.message}"


def _to_result(outcome: Outcome) -> mcp_types.CallToolResult:
    return mcp_types.CallToolResult(
        content=[mcp_types.TextContent(type="text", text=outcome.text)],
        structured_content=outcome.structured,
        is_error=outcome.is_error,
    )


def build_server(world: World) -> Server[Any]:
    async def list_tools(
        _ctx: Any, _params: mcp_types.PaginatedRequestParams | None
    ) -> mcp_types.ListToolsResult:
        return mcp_types.ListToolsResult(tools=_tools())

    async def call_tool(
        _ctx: Any, params: mcp_types.CallToolRequestParams
    ) -> mcp_types.CallToolResult:
        args = dict(params.arguments or {})
        tool_error = world.record_call(params.name)
        invalid = validation_error(params.name, args)
        if invalid is not None:
            return _to_result(Outcome.error(invalid))
        if tool_error is not None:
            return _to_result(Outcome.error(tool_error.message))
        return _to_result(run(world, params.name, args))

    return Server(
        "swiggy-food-mock", version="0.1.0", on_list_tools=list_tools, on_call_tool=call_tool
    )


class FaultMiddleware:
    """HTTP-level faults, which the MCP layer cannot express (status codes, lost responses)."""

    def __init__(self, app: ASGIApp, world: World) -> None:
        self._app = app
        self._world = world

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self._app(scope, receive, send)
            return
        body = await _read_body(receive)
        if not dict(scope["headers"]).get(b"authorization", b"").startswith(b"Bearer "):
            await _respond(
                send,
                401,
                {"error": "invalid_token", "error_description": "Authentication required"},
            )
            return
        tool = _tool_name(body)
        rule: FaultRule | None = None
        if tool is not None:
            self._world.http_calls[tool] += 1
            n = self._world.http_calls[tool]
            rule = next((r for r in self._world.scenario.http_rules() if r.matches(tool, n)), None)
        replay = _replayer(body, receive)
        if rule is None:
            await self._app(scope, replay, send)
        elif rule.type == "latency":
            await asyncio.sleep(rule.ms / 1000)
            await self._app(scope, replay, send)
        elif rule.type == "apply_then_fail":  # the server acted, but the client never hears back
            self._world.http_faults_fired += 1
            await self._app(scope, replay, _discard)
            await _respond(send, rule.status, {"error": "upstream timeout"})
        else:
            self._world.http_faults_fired += 1
            headers = {"retry-after": str(rule.retry_after)} if rule.retry_after is not None else {}
            await _respond(send, rule.status, {"error": "injected fault"}, headers)


async def _read_body(receive: Receive) -> bytes:
    body = b""
    while True:
        message = await receive()
        body += message.get("body", b"")
        if not message.get("more_body"):
            return body


def _replayer(body: bytes, receive: Receive) -> Receive:
    sent = False

    async def replay() -> Message:
        nonlocal sent
        if sent:
            return await receive()
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replay


async def _discard(_message: Message) -> None:
    return None


def _tool_name(body: bytes) -> str | None:
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    if (
        not isinstance(payload, dict)
        or cast(dict[str, object], payload).get("method") != "tools/call"
    ):
        return None
    params = cast(dict[str, object], payload).get("params")
    if not isinstance(params, dict):
        return None
    return str(cast(dict[str, object], params).get("name"))


async def _respond(
    send: Send, status: int, body: dict[str, Any], headers: dict[str, str] | None = None
) -> None:
    raw = [(b"content-type", b"application/json")] + [
        (k.encode(), v.encode()) for k, v in (headers or {}).items()
    ]
    await send({"type": "http.response.start", "status": status, "headers": raw})
    await send({"type": "http.response.body", "body": json.dumps(body).encode()})


def build_app(
    *, seed: int = 7, scenario: Scenario | None = None, now: datetime = DEFAULT_NOW
) -> tuple[ASGIApp, World]:
    world = World(build_catalog(seed, now), scenario or Scenario(), now)
    starlette = build_server(world).streamable_http_app(
        streamable_http_path=PATH, json_response=True, stateless_http=True
    )
    return FaultMiddleware(starlette, world), world
