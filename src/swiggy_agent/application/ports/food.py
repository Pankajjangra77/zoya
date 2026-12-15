"""Port for the Food capability's read and cart operations, in domain terms.

Placement, payment and confirmation are deliberately absent. They belong to the gateway and the
order state machine (Days 4 and 5), behind the human approval token, never to a plain port method.
"""

from __future__ import annotations

from typing import Protocol

from swiggy_agent.domain.food import (
    AddressBook,
    Cart,
    CartRequestLine,
    MenuItem,
    OrderSummary,
    Restaurant,
)


class FoodCatalog(Protocol):
    async def addresses(self) -> AddressBook: ...

    async def search_restaurants(self, query: str, address_id: str) -> list[Restaurant]: ...

    async def search_menu(
        self, query: str, address_id: str, restaurant_id: str | None = None
    ) -> list[MenuItem]: ...

    async def cart(self, address_id: str) -> Cart | None: ...

    async def set_cart(
        self, restaurant_id: str, lines: list[CartRequestLine], address_id: str
    ) -> Cart | None: ...

    async def orders(self, address_id: str, count: int = 15) -> list[OrderSummary]: ...
