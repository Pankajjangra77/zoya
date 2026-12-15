"""The MCP Food adapter end to end against the mock server (real MCP, synthetic data)."""

from __future__ import annotations

import pytest

from mock_swiggy.scenario import FaultRule, Scenario
from swiggy_agent.domain.errors import ToolCallFailed
from swiggy_agent.domain.food import CartRequestLine
from swiggy_agent.infrastructure.swiggy.food_catalog import McpFoodCatalog
from tests.fakes import user
from tests.mock_server import running_mock


async def test_browse_to_cart_flow() -> None:
    async with running_mock() as mock:
        food = McpFoodCatalog(mock.pool, user())
        book = await food.addresses()
        assert book.needs_confirmation
        assert book.suggested_id
        address = book.suggested_id

        restaurants = await food.search_restaurants("biryani", address)
        assert restaurants
        assert all(r.id.startswith("rest_") for r in restaurants)

        items = await food.search_menu("chicken dum biryani", address)
        biryani = next(i for i in items if i.in_stock)
        assert await food.cart(address) is None

        cart = await food.set_cart(biryani.restaurant_id, [CartRequestLine(biryani.id, 2)], address)
        assert cart is not None
        assert cart.lines[0].quantity == 2
        assert cart.pricing.item_total == biryani.price.times(2)
        p = cart.pricing
        assert p.to_pay == p.item_total + p.delivery + p.taxes_and_charges - p.coupon_discount


async def test_addon_is_priced_into_the_line() -> None:
    async with running_mock() as mock:
        food = McpFoodCatalog(mock.pool, user())
        address = (await food.addresses()).addresses[0].id
        item = next(i for i in await food.search_menu("biryani", address) if i.addons)
        addon = item.addons[0]
        line = CartRequestLine(item.id, 1, addons=((addon.group_id, addon.choice_id),))
        cart = await food.set_cart(item.restaurant_id, [line], address)
        assert cart is not None
        assert cart.lines[0].total == item.price + addon.price


async def test_orders_history_maps() -> None:
    async with running_mock() as mock:
        food = McpFoodCatalog(mock.pool, user())
        address = (await food.addresses()).addresses[0].id
        orders = await food.orders(address)
        assert orders
        assert all(o.total.paise > 0 for o in orders)
        assert any(o.ordered_at is not None for o in orders)


async def test_tool_error_surfaces_typed() -> None:
    scenario = Scenario(
        name="menu-down",
        faults=[FaultRule(type="tool_error", tool="search_menu", message="Menu unavailable")],
    )
    async with running_mock(scenario) as mock:
        food = McpFoodCatalog(mock.pool, user())
        with pytest.raises(ToolCallFailed, match="Menu unavailable"):
            await food.search_menu("biryani", "addr_home_01")
