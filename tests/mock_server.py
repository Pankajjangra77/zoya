"""Run the mock Swiggy Food server in-process for a test, on a free local port."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import uvicorn

from mock_swiggy.scenario import Scenario
from mock_swiggy.server import build_app
from mock_swiggy.world import World
from swiggy_agent.infrastructure.resilience.retry import RetryPolicy
from swiggy_agent.infrastructure.swiggy.mcp_pool import McpSessionPool
from swiggy_agent.infrastructure.swiggy.static_tokens import StaticAccessTokenProvider

FAST_RETRY = RetryPolicy(base_delay_s=0.01, default_retry_after_s=0.0)


@dataclass
class MockHandle:
    base_url: str
    world: World
    pool: McpSessionPool


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@asynccontextmanager
async def running_mock(
    scenario: Scenario | None = None, seed: int = 7
) -> AsyncGenerator[MockHandle]:
    app, world = build_app(seed=seed, scenario=scenario)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 (uvicorn exposes a flag, not an event)
        await asyncio.sleep(0.01)
    base = f"http://127.0.0.1:{port}"
    pool = McpSessionPool(
        base_url=base, tokens=StaticAccessTokenProvider(), retry_policy=FAST_RETRY, timeout_s=10
    )
    try:
        yield MockHandle(base, world, pool)
    finally:
        await pool.aclose()
        server.should_exit = True
        await task
