"""The read-only call sequence used to record real Food response shapes.

This knows Swiggy's response layout (which field holds the next step's id), so it lives in the
Swiggy adapter package. Every tool here is annotated read-only by Swiggy, and the recorder
re-checks that live before each call.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from swiggy_agent.application.services.shape_recorder import Context, RecordingStep

QUERY = "biryani"


def _first(items: object, key: str, where: tuple[str, object] | None = None) -> str | None:
    if not isinstance(items, list):
        return None
    for item in items:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(item, Mapping):
            continue
        row: Mapping[str, Any] = item  # pyright: ignore[reportUnknownVariableType]
        if where is not None and row.get(where[0]) != where[1]:
            continue
        value = row.get(key)
        if value is not None:
            return str(value)
    return None


def _addresses(data: Mapping[str, Any], ctx: Context) -> None:
    resolution: object = data.get("resolution")
    default: object = None
    if isinstance(resolution, Mapping):
        res: Mapping[str, object] = resolution  # pyright: ignore[reportUnknownVariableType]
        default = res.get("defaultAddressId")
    found = str(default) if default else _first(data.get("addresses"), "id")
    if found:
        ctx["addressId"] = found


def _restaurants(data: Mapping[str, Any], ctx: Context) -> None:
    rows = data.get("restaurants")
    found = _first(rows, "id", ("availabilityStatus", "OPEN")) or _first(rows, "id")
    if found:
        ctx["restaurantId"] = found


def _orders(data: Mapping[str, Any], ctx: Context) -> None:
    rows = data.get("orders")
    if order := _first(rows, "orderId"):
        ctx["orderId"] = order
    if active := _first(rows, "orderId", ("isActiveOrder", True)):
        ctx["activeOrderId"] = active


def _need(ctx: Context, *keys: str) -> bool:
    return all(k in ctx for k in keys)


FOOD_STEPS: list[RecordingStep] = [
    RecordingStep("get_addresses", lambda c: {}, _addresses),
    RecordingStep(
        "search_restaurants",
        lambda c: {"query": QUERY, "addressId": c["addressId"]} if _need(c, "addressId") else None,
        _restaurants,
    ),
    RecordingStep(
        "get_restaurant_menu",
        lambda c: (
            {"restaurantId": c["restaurantId"], "addressId": c["addressId"], "page": 1}
            if _need(c, "restaurantId", "addressId")
            else None
        ),
    ),
    RecordingStep(
        "search_menu",
        lambda c: (
            {
                "query": QUERY,
                "addressId": c["addressId"],
                "restaurantIdOfAddedItem": c["restaurantId"],
            }
            if _need(c, "restaurantId", "addressId")
            else None
        ),
    ),
    RecordingStep(
        "get_food_cart",
        lambda c: {"addressId": c["addressId"]} if _need(c, "addressId") else None,
    ),
    RecordingStep(
        "fetch_food_coupons",
        lambda c: (
            {"restaurantId": c["restaurantId"], "addressId": c["addressId"]}
            if _need(c, "restaurantId", "addressId")
            else None
        ),
    ),
    RecordingStep(
        "get_payment_options",
        lambda c: {"addressId": c["addressId"]} if _need(c, "addressId") else None,
    ),
    RecordingStep(
        "get_food_orders",
        lambda c: {"addressId": c["addressId"], "orderCount": 5} if _need(c, "addressId") else None,
        _orders,
    ),
    RecordingStep(
        "get_food_order_details",
        lambda c: {"orderId": c["orderId"]} if _need(c, "orderId") else None,
    ),
    RecordingStep("track_food_order", lambda c: {}),
    RecordingStep(
        "get_food_delivery_status",
        lambda c: {"orderId": c["activeOrderId"]} if _need(c, "activeOrderId") else None,
    ),
]
