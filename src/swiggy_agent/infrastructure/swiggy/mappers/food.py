"""Anti-corruption mappers for the Food server: Swiggy ``structuredContent`` → domain objects.

Reality differs from the docs in ways these functions absorb (see docs/notes/swiggy-responses.md):

* payloads sit at the top level of ``structuredContent``, not inside ``{success, data}``;
* the cart tools wrap the cart as ``{statusCode, successful, data}``, ``data`` null when empty;
* ``inStock`` is ``1``/``0`` in search, a bool in the cart; ``orderTotal`` is a rupee string.

Fields we do not need (image URLs, phone numbers, actions) are dropped here on purpose, so
personal data such as phone numbers never leaves the adapter.
"""

from __future__ import annotations

from datetime import datetime

from swiggy_agent.application.ports.mcp import ToolResult
from swiggy_agent.domain.errors import ResponseShapeError, ToolCallFailed
from swiggy_agent.domain.food import (
    AddonChoice,
    Address,
    AddressBook,
    Cart,
    CartLine,
    CartPricing,
    MenuItem,
    OrderSummary,
    Restaurant,
)
from swiggy_agent.domain.money import Money
from swiggy_agent.infrastructure.swiggy.mappers.reader import Node


def payload(result: ToolResult) -> Node:
    """The structured payload of a successful call; error envelopes become ``ToolCallFailed``."""
    if result.is_error:
        raise ToolCallFailed(result.tool, _error_message(result))
    if result.structured is None:
        raise ResponseShapeError(result.tool, "$", "no structuredContent")
    return Node(result.tool, result.structured)


def _error_message(result: ToolResult) -> str:
    if result.structured is not None:
        root = Node(result.tool, result.structured)
        error = root.opt_obj("error")
        if error is not None and error.has("message"):
            return error.str("message")
    return result.text or "tool returned an error"


# ----- addresses ---------------------------------------------------------------------------
def to_address_book(result: ToolResult) -> AddressBook:
    root = payload(result)
    addresses = tuple(
        Address(id=a.str("id"), label=a.opt_str("addressTag") or "", line=a.str("addressLine"))
        for a in root.objs("addresses")
    )
    resolution = root.opt_obj("resolution")
    suggested = resolution.opt_str("defaultAddressId") if resolution else None
    unsure = resolution.flag("needsUserClarification", default=False) if resolution else False
    return AddressBook(addresses, suggested, needs_confirmation=unsure or len(addresses) > 1)


# ----- discovery ---------------------------------------------------------------------------
def to_restaurants(result: ToolResult) -> list[Restaurant]:
    return [_restaurant(r) for r in payload(result).objs("restaurants")]


def _restaurant(r: Node) -> Restaurant:
    status = (r.opt_str("availabilityStatus") or "OPEN").upper()
    return Restaurant(
        id=r.str("id"),
        name=r.str("name"),
        area=r.opt_str("areaName") or "",
        cuisines=r.strs("cuisines"),
        rating=r.opt_float("avgRating"),
        distance_km=r.opt_float("distanceKm"),
        eta_minutes=r.opt_int("deliveryTimeMinutes"),
        is_open=status == "OPEN",
    )


def to_menu_items(result: ToolResult) -> list[MenuItem]:
    return [_search_item(i) for i in payload(result).objs("items")]


def _search_item(i: Node) -> MenuItem:
    addons = tuple(
        AddonChoice(
            group_id=g.str("groupId"),
            choice_id=c.str("id"),
            name=c.str("name"),
            price=c.money("price"),
        )
        for g in i.objs("addons")
        for c in g.objs("choices")
    )
    return MenuItem(
        id=i.str("menu_item_id"),
        name=i.str("name"),
        price=i.money("price"),
        is_veg=i.opt_flag("isVeg"),
        in_stock=i.flag("inStock", default=False),
        restaurant_id=i.str("restaurant_id"),
        restaurant_name=i.str("restaurant_name"),
        has_variants=i.flag("hasVariants", default=False),
        addons=addons,
    )


# ----- cart --------------------------------------------------------------------------------
def to_cart(result: ToolResult) -> Cart | None:
    """``None`` means an empty cart. ``successful: false`` is a failed call, not an empty cart."""
    root = payload(result)
    if not root.flag("successful", default=True):
        raise ToolCallFailed(result.tool, root.opt_str("statusMessage") or "cart call unsuccessful")
    data = root.opt_obj("data")
    if data is None:
        return None
    restaurant = data.obj("restaurant")
    pricing = data.obj("pricing")
    offers = data.opt_obj("offers")
    return Cart(
        cart_id=data.opt_str("cart_id") or "",
        restaurant_id=restaurant.str("id"),
        restaurant_name=restaurant.str("name"),
        lines=tuple(_cart_line(x) for x in data.objs("items")),
        pricing=CartPricing(
            item_total=pricing.money("item_total"),
            delivery=pricing.money_or_zero("delivery_charge"),
            taxes_and_charges=pricing.money_or_zero("taxes_and_charges"),
            coupon_discount=offers.money_or_zero("coupon_discount") if offers else Money.zero(),
            to_pay=pricing.money("to_pay"),
        ),
        coupon_code=offers.opt_str("coupon_applied") if offers else None,
    )


def _cart_line(x: Node) -> CartLine:
    return CartLine(
        item_id=x.str("menu_item_id"),
        name=x.str("name"),
        quantity=x.opt_int("quantity") or 0,
        total=x.money("final_price") if x.has("final_price") else x.money("total"),
        in_stock=x.flag("in_stock", default=True),
        is_veg=x.opt_flag("is_veg"),
    )


# ----- order history -----------------------------------------------------------------------
def to_orders(result: ToolResult) -> list[OrderSummary]:
    return [_order(o) for o in payload(result).objs("orders")]


def _order(o: Node) -> OrderSummary:
    return OrderSummary(
        order_id=o.str("orderId"),
        restaurant_id=o.str("restaurantId"),
        restaurant_name=o.str("restaurantName"),
        total=o.money("orderTotal"),
        status=o.str("orderStatus"),
        ordered_at=_parse_time(o.opt_str("orderedTime")),
        items_text=o.opt_str("orderedItems") or "",
        is_active=o.flag("isActiveOrder", default=False),
    )


def _parse_time(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None  # an unknown format is kept out of the domain rather than guessed
