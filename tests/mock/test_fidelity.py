"""Mock fidelity: the eval that must pass before anything is built on the mock.

1. The mock serves exactly Swiggy's live ``tools/list`` (names, input schemas, annotations).
2. Every tool in the snapshot has a handler.
3. For every response shape recorded from real Swiggy, the mock returns at least those fields
   with compatible types (same read-only call sequence as the recorder).
4. Bad arguments are rejected the way Swiggy rejects them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mock_swiggy.handlers import HANDLERS
from swiggy_agent.application.services import tool_contract
from swiggy_agent.application.services.shape_recorder import ShapeRecorder
from swiggy_agent.application.services.shapes import missing_paths
from swiggy_agent.domain.servers import SwiggyServer
from swiggy_agent.infrastructure.swiggy.food_recording_plan import FOOD_STEPS
from tests.fakes import user
from tests.mock_server import running_mock

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "contracts" / "swiggy" / "food.tools.json"
SHAPES = ROOT / "contracts" / "swiggy" / "shapes" / "food"


def _snapshot() -> dict[str, Any]:
    return json.loads(SNAPSHOT.read_text("utf-8"))


async def test_tools_list_matches_live_snapshot_exactly() -> None:
    async with running_mock() as mock:
        tools = await mock.pool.list_tools(user(), SwiggyServer.FOOD)
    live = _snapshot()
    served = tool_contract.to_snapshot(SwiggyServer.FOOD, tools)
    drift = tool_contract.diff(live, served)
    assert not drift.has_drift, drift.summary()
    live_ann = {t["name"]: t["annotations"] for t in live["tools"]}
    assert {t.name: t.annotations for t in tools} == live_ann


def test_every_snapshot_tool_has_a_handler() -> None:
    assert set(HANDLERS) == {t["name"] for t in _snapshot()["tools"]}


async def test_mock_covers_every_recorded_real_response_shape() -> None:
    async with running_mock() as mock:
        recordings = await ShapeRecorder(mock.pool, SwiggyServer.FOOD).record(user(), FOOD_STEPS)
    checked = 0
    for rec in recordings:
        reference = SHAPES / f"{rec.tool}.json"
        if not reference.exists():
            continue
        assert rec.shape is not None, f"{rec.tool} was skipped on the mock: {rec.skipped}"
        problems = missing_paths(json.loads(reference.read_text("utf-8")), rec.shape)
        assert problems == [], f"{rec.tool}: {problems}"
        checked += 1
    assert checked >= 9


async def test_missing_required_argument_is_rejected_like_swiggy() -> None:
    async with running_mock() as mock:
        result = await mock.pool.call_tool(user(), SwiggyServer.FOOD, "search_restaurants", {})
    assert result.is_error
    assert result.structured is not None
    assert result.structured["success"] is False
    assert str(result.structured["error"]["message"]).startswith(("Invalid", "Missing"))
