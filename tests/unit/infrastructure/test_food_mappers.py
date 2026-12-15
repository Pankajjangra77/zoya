"""Food anti-corruption mappers on hand-written synthetic payloads (no network)."""

from __future__ import annotations

from typing import Any

import pytest

from swiggy_agent.application.ports.mcp import ToolResult
from swiggy_agent.domain.errors import ResponseShapeError, ToolCallFailed
from swiggy_agent.domain.money import Money
from swiggy_agent.infrastructure.swiggy.mappers import food as m


def ok(tool: str, structured: dict[str, Any] | None, text: str = "") -> ToolResult:
    return ToolResult(tool=tool, structured=structured, text=text)


def test_error_envelope_becomes_tool_call_failed() -> None:
    result = ToolResult(
        tool="search_menu",
        structured={"success": False, "error": {"message": "Restaurant closed"}},
        is_error=True,
    )
    with pytest.raises(ToolCallFailed, match="Restaurant closed"):
        m.to_menu_items(result)


def test_missing_structured_content_is_shape_error() -> None:
    with pytest.raises(ResponseShapeError):
        m.to_orders(ok("get_food_orders", None, "prose only"))


def test_address_book_drops_phone_and_flags_ambiguity() -> None:
    book = m.to_address_book(
        ok(
            "get_addresses",
            {
                "addresses": [
                    {
                        "id": "a1",
                        "addressLine": "1 Test Rd",
                        "addressTag": "Home",
                        "phoneNumber": "x",
                    },
                    {
                        "id": "a2",
                        "addressLine": "2 Test Rd",
                        "addressTag": "Work",
                        "phoneNumber": "y",
                    },
                ],
                "resolution": {"defaultAddressId": "a1", "needsUserClarification": False},
            },
        )
    )
    assert [a.id for a in book.addresses] == ["a1", "a2"]
    assert book.suggested_id == "a1"
    assert book.needs_confirmation  # two addresses: never silently pick one
    assert not hasattr(book.addresses[0], "phone")


def test_search_item_coerces_swiggy_types() -> None:
    [item] = m.to_menu_items(
        ok(
            "search_menu",
            {
                "items": [
                    {
                        "menu_item_id": "i1",
                        "name": "Paneer Roll",
                        "price": 149.5,
                        "inStock": 1,
                        "rating": "4.4",
                        "restaurant_id": "r1",
                        "restaurant_name": "Roll Co",
                        "hasVariants": False,
                        "addons": [
                            {
                                "groupId": "g1",
                                "choices": [{"id": "c1", "name": "Cheese", "price": 20}],
                            }
                        ],
                    }
                ]
            },
        )
    )
    assert item.price == Money(14950)
    assert item.in_stock is True
    assert item.is_veg is None  # absent diet flag is unknown, not "non-veg"
    assert item.addons[0].price == Money(2000)


def test_bad_flag_names_the_path() -> None:
    payload = {"items": [{"menu_item_id": "i1", "name": "x", "price": 1, "inStock": "yes"}]}
    with pytest.raises(ResponseShapeError, match=r"\$\.items\[0\]\.inStock"):
        m.to_menu_items(ok("search_menu", payload))


def test_empty_cart_is_none() -> None:
    envelope = {"statusCode": 0, "successful": True, "statusMessage": "empty", "data": None}
    assert m.to_cart(ok("get_food_cart", envelope)) is None


def test_unsuccessful_cart_is_not_an_empty_cart() -> None:
    envelope = {
        "statusCode": 1,
        "successful": False,
        "statusMessage": "Item unavailable",
        "data": None,
    }
    with pytest.raises(ToolCallFailed, match="Item unavailable"):
        m.to_cart(ok("get_food_cart", envelope))


def test_cart_pricing_and_coupon() -> None:
    cart = m.to_cart(
        ok(
            "get_food_cart",
            {
                "successful": True,
                "data": {
                    "cart_id": "c1",
                    "restaurant": {"id": "r1", "name": "Roll Co"},
                    "items": [
                        {
                            "menu_item_id": "i1",
                            "name": "Roll",
                            "quantity": 2,
                            "final_price": 299,
                            "in_stock": False,
                        }
                    ],
                    "pricing": {
                        "item_total": 299,
                        "delivery_charge": 39,
                        "taxes_and_charges": "30.95",
                        "to_pay": "318.95",
                    },
                    "offers": {"coupon_applied": "FLAT50", "coupon_discount": 50},
                },
            },
        )
    )
    assert cart is not None
    assert cart.pricing.to_pay == Money(31895)
    assert cart.coupon_applied
    assert cart.has_unavailable_items


def test_coupon_with_zero_discount_is_not_applied() -> None:
    cart = m.to_cart(
        ok(
            "get_food_cart",
            {
                "data": {
                    "restaurant": {"id": "r1", "name": "R"},
                    "items": [],
                    "pricing": {"item_total": 100, "to_pay": 100},
                    "offers": {"coupon_applied": "TRYNEW", "coupon_discount": 0},
                }
            },
        )
    )
    assert cart is not None
    assert not cart.coupon_applied


def test_orders_parse_string_total_and_bad_time() -> None:
    [order] = m.to_orders(
        ok(
            "get_food_orders",
            {
                "orders": [
                    {
                        "orderId": "o1",
                        "restaurantId": "r1",
                        "restaurantName": "R",
                        "orderTotal": "642",
                        "orderStatus": "DELIVERED",
                        "orderedTime": "last Friday",
                        "isActiveOrder": False,
                    }
                ]
            },
        )
    )
    assert order.total == Money(64200)
    assert order.ordered_at is None
