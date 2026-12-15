import pytest

from swiggy_agent.application.ports.mcp import JsonObject, ToolDescriptor, ToolResult
from swiggy_agent.application.services.tool_traits import traits_from_descriptor
from swiggy_agent.application.services.write_guard import ReadOnlyGuard, WriteBlocked
from swiggy_agent.domain.errors import PolicyViolation
from swiggy_agent.domain.ids import UserHash
from swiggy_agent.domain.servers import SwiggyServer, ToolTraits
from tests.fakes import user


class FakeClient:
    def __init__(self, traits: dict[str, ToolTraits]) -> None:
        self.traits = traits
        self.calls: list[str] = []

    async def list_tools(self, user: UserHash, server: SwiggyServer) -> list[ToolDescriptor]:
        return []

    async def tool_traits(self, user: UserHash, server: SwiggyServer, name: str) -> ToolTraits:
        return self.traits.get(name, ToolTraits.unknown(name))

    async def call_tool(
        self, user: UserHash, server: SwiggyServer, name: str, arguments: JsonObject
    ) -> ToolResult:
        self.calls.append(name)
        return ToolResult(tool=name, structured={"success": True})

    async def aclose(self) -> None:
        return None


READ = ToolTraits("get_food_cart", read_only=True, idempotent=True, destructive=False)
PLACE = ToolTraits("place_food_order", read_only=False, idempotent=False, destructive=True)
IDEMPOTENT_WRITE = ToolTraits("flush_food_cart", read_only=False, idempotent=True, destructive=True)


async def test_reads_pass_through() -> None:
    inner = FakeClient({"get_food_cart": READ})
    guard = ReadOnlyGuard(inner, environment="prod")
    await guard.call_tool(user(), SwiggyServer.FOOD, "get_food_cart", {"addressId": "a"})
    assert inner.calls == ["get_food_cart"]


@pytest.mark.parametrize("name", ["place_food_order", "flush_food_cart", "never_heard_of_it"])
async def test_every_write_or_unknown_tool_is_refused_before_any_request(name: str) -> None:
    inner = FakeClient({"place_food_order": PLACE, "flush_food_cart": IDEMPOTENT_WRITE})
    guard = ReadOnlyGuard(inner, environment="prod")
    with pytest.raises(WriteBlocked) as info:
        await guard.call_tool(user(), SwiggyServer.FOOD, name, {})
    assert isinstance(info.value, PolicyViolation)
    assert "real Swiggy account" in str(info.value)
    assert inner.calls == []


@pytest.mark.parametrize(
    ("annotations", "expected"),
    [
        (
            {"read_only_hint": True, "idempotent_hint": True, "destructive_hint": False},
            (True, True, False),
        ),
        ({"readOnlyHint": False, "idempotentHint": True}, (False, True, True)),
        (None, (False, False, True)),  # MCP spec defaults: assume the worst
    ],
)
def test_traits_from_annotations_in_both_spellings(
    annotations: dict[str, bool] | None, expected: tuple[bool, bool, bool]
) -> None:
    t = traits_from_descriptor(ToolDescriptor("x", "", {}, None, annotations))
    assert (t.read_only, t.idempotent, t.destructive) == expected
