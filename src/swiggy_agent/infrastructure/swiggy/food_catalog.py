"""MCP adapter for the ``FoodCatalog`` port: builds tool arguments, maps results to domain.

One adapter serves every environment (mock, staging, prod); only the pool's base URL differs.
Writes (``update_food_cart``) still pass through whatever guard wraps the client, so in prod
read-only mode ``set_cart`` is refused before any request leaves the process.
"""

from __future__ import annotations

from typing import Any

from swiggy_agent.application.ports.mcp import McpToolClient, ToolResult
from swiggy_agent.domain.food import (
    AddressBook,
    Cart,
    CartRequestLine,
    MenuItem,
    OrderSummary,
    Restaurant,
)
from swiggy_agent.domain.ids import UserHash
from swiggy_agent.domain.servers import SwiggyServer
from swiggy_agent.infrastructure.swiggy.mappers import food as m


class McpFoodCatalog:
    def __init__(self, client: McpToolClient, user: UserHash) -> None:
        self._client = client
        self._user = user

    async def _call(self, tool: str, arguments: dict[str, Any]) -> ToolResult:
        return await self._client.call_tool(self._user, SwiggyServer.FOOD, tool, arguments)

    async def addresses(self) -> AddressBook:
        return m.to_address_book(await self._call("get_addresses", {}))

    async def search_restaurants(self, query: str, address_id: str) -> list[Restaurant]:
        args = {"addressId": address_id, "query": query}
        return m.to_restaurants(await self._call("search_restaurants", args))

    async def search_menu(
        self, query: str, address_id: str, restaurant_id: str | None = None
    ) -> list[MenuItem]:
        args: dict[str, Any] = {"addressId": address_id, "query": query}
        if restaurant_id is not None:
            args["restaurantIdOfAddedItem"] = restaurant_id
        return m.to_menu_items(await self._call("search_menu", args))

    async def cart(self, address_id: str) -> Cart | None:
        return m.to_cart(await self._call("get_food_cart", {"addressId": address_id}))

    async def set_cart(
        self, restaurant_id: str, lines: list[CartRequestLine], address_id: str
    ) -> Cart | None:
        """Replace the cart, then re-read it: the docs say the update reply is not authoritative."""
        args = {
            "restaurantId": restaurant_id,
            "addressId": address_id,
            "cartItems": [_cart_item(line) for line in lines],
        }
        m.to_cart(await self._call("update_food_cart", args))  # raises on a failed update
        return await self.cart(address_id)

    async def orders(self, address_id: str, count: int = 15) -> list[OrderSummary]:
        args = {"addressId": address_id, "orderCount": count}
        return m.to_orders(await self._call("get_food_orders", args))


def _cart_item(line: CartRequestLine) -> dict[str, Any]:
    item: dict[str, Any] = {"menu_item_id": line.item_id, "quantity": line.quantity}
    if line.variations:
        item["variantsV2"] = [{"group_id": g, "variation_id": v} for g, v in line.variations]
    if line.addons:
        item["addons"] = [{"group_id": g, "choice_id": c} for g, c in line.addons]
    return item
