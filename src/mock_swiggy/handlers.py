"""One handler per Food tool (Command objects in a Registry), returning Swiggy-shaped responses.

Shapes follow what real Swiggy returned on 2026-12-07 (``contracts/swiggy/shapes/food``) and
the reference docs where we have no recording. Two documented mismatches are kept on purpose:

* successful payloads sit at the top level of ``structuredContent`` (not ``{success, data}``),
  while ``get_food_cart`` and ``update_food_cart`` wrap the cart in
  ``{statusCode, successful, data}``;
* ``get_food_order_details`` returns prose only, with no ``structuredContent``.

Failures use the documented error envelope ``{"success": false, "error": {"message"}}``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mock_swiggy.catalog import MenuItem, Restaurant
from mock_swiggy.world import COUPONS, Cart, CartLine, MockError, PlacedOrder, World

Json = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Outcome:
    structured: Json | None
    text: str
    is_error: bool = False

    @classmethod
    def ok(cls, structured: Json | None, text: str) -> Outcome:
        return cls(structured, text)

    @classmethod
    def error(cls, message: str) -> Outcome:
        return cls({"success": False, "error": {"message": message}}, message, is_error=True)


Handler = Callable[[World, Json], Outcome]
HANDLERS: dict[str, Handler] = {}


def handler(name: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        HANDLERS[name] = fn
        return fn

    return register


def rupees(paise: int) -> int | float:
    return paise // 100 if paise % 100 == 0 else round(paise / 100, 2)


# ----- addresses -----------------------------------------------------------------------------
@handler("get_addresses")
def get_addresses(world: World, args: Json) -> Outcome:
    addresses = world.catalog.addresses
    page, size = int(args.get("page", 1)), min(int(args.get("pageSize", 10)), 10)
    chunk = addresses[(page - 1) * size : page * size]
    default = addresses[0].id if addresses else None
    return Outcome.ok(
        {
            "addresses": [
                {
                    "id": a.id,
                    "addressLine": a.line,
                    "addressCategory": a.category,
                    "addressTag": a.tag,
                    "phoneNumber": a.phone,
                }
                for a in chunk
            ],
            "pagination": {
                "page": page,
                "pageSize": size,
                "total": len(addresses),
                "totalPages": max(1, -(-len(addresses) // size)),
                "hasMore": page * size < len(addresses),
            },
            "resolution": {
                "defaultAddressId": default,
                "resolutionSource": "ranked_saved_address"
                if len(addresses) > 1
                else "explicit_user_address",
                "needsUserClarification": len(addresses) > 1,
                "candidateAddressIds": [a.id for a in addresses],
                "scoreUsed": 0.92,
            },
            "total": len(addresses),
        },
        f"Found {len(addresses)} saved addresses (page {page}).",
    )


@handler("create_address")
def create_address(world: World, args: Json) -> Outcome:
    return Outcome.ok({"addressId": world.next_id("addr")}, "Address created.")


@handler("delete_address")
def delete_address(world: World, args: Json) -> Outcome:
    world.address(str(args["addressId"]))
    return Outcome.ok({"statusCode": 0, "statusMessage": "Address deleted"}, "Address deleted.")


# ----- discovery -----------------------------------------------------------------------------
def _matches(text: str, query: str) -> bool:
    words = [w for w in query.lower().split() if w]
    return all(w in text.lower() for w in words)


def _restaurant_row(r: Restaurant) -> Json:
    return {
        "id": r.id,
        "name": r.name,
        "cuisines": r.cuisines,
        "avgRating": r.rating,
        "totalRatings": r.total_ratings,
        "costForTwo": f"₹{r.cost_for_two} for two",
        "areaName": r.area,
        "distanceKm": r.distance_km,
        "deliveryTimeMinutes": r.eta_min,
        "deliveryTimeRange": f"{r.eta_min}-{r.eta_min + 10} mins",
        "imageUrl": f"https://mock.swiggy.local/img/{r.id}.jpg",
        "availabilityStatus": "OPEN" if r.is_open else "CLOSED",
    }


@handler("search_restaurants")
def search_restaurants(world: World, args: Json) -> Outcome:
    query = str(args["query"])
    offset = int(args.get("offset", 0))
    hits = [
        r
        for r in world.catalog.restaurants
        if _matches(r.name + " " + " ".join(r.cuisines), query)
        or any(_matches(i.name, query) for i in r.items)
    ]
    hits.sort(key=lambda r: (not r.is_open, r.distance_km))
    page = hits[offset : offset + 10]
    return Outcome.ok(
        {
            "restaurants": [_restaurant_row(r) for r in page],
            "dishes": [],
            "query": query,
            "total": len(page),
            "totalRestaurants": len(hits),
            "totalDishes": 0,
            "hasMore": offset + 10 < len(hits),
            "nextOffset": offset + len(page),
        },
        f"Found {len(hits)} restaurants for '{query}'.",
    )


def _browse_item(item: MenuItem) -> Json:
    row: Json = {
        "id": item.id,
        "name": item.name,
        "description": item.description,
        "price": rupees(item.price_paise),
        "inStock": 1 if item.in_stock else 0,
        "isVeg": item.is_veg,
        "rating": item.rating,
        "imageUrl": f"https://mock.swiggy.local/img/{item.id}.jpg",
        "hasVariants": bool(item.variant_groups),
        "hasAddons": bool(item.addon_groups),
    }
    if item.is_bestseller:
        row["isBestseller"] = True
    return row


@handler("get_restaurant_menu")
def get_restaurant_menu(world: World, args: Json) -> Outcome:
    r = world.restaurant(str(args["restaurantId"]))
    page, size = int(args.get("page", 1)), min(int(args.get("pageSize", 5)), 8)
    categories: dict[str, list[MenuItem]] = {}
    for item in r.items:
        categories.setdefault(item.category, []).append(item)
    titles = list(categories)
    chunk = titles[(page - 1) * size : page * size]
    return Outcome.ok(
        {
            "restaurant": {
                "id": r.id,
                "name": r.name,
                "city": r.city,
                "areaName": r.area,
                "cuisines": r.cuisines,
                "avgRating": r.rating,
                "avgRatingString": f"{r.rating}",
                "totalRatingsString": r.total_ratings,
                "costForTwoMessage": f"₹{r.cost_for_two} for two",
                "isOpen": r.is_open,
                "deliveryTime": r.eta_min,
                "slaString": f"{r.eta_min}-{r.eta_min + 10} MINS",
                "address": r.address,
                "imageUrl": f"https://mock.swiggy.local/img/{r.id}.jpg",
            },
            "categories": [
                {
                    "title": t,
                    "categoryId": f"{r.id}_{i}",
                    "totalItems": len(categories[t]),
                    "hasMoreItems": len(categories[t]) > 10,
                    "items": [_browse_item(x) for x in categories[t][:10]],
                }
                for i, t in enumerate(chunk)
            ],
            "totalCategories": len(titles),
            "page": page,
            "pageSize": size,
            "hasMore": page * size < len(titles),
        },
        f"{r.name}: {len(titles)} categories.",
    )


def _search_item(r: Restaurant, item: MenuItem) -> Json:
    row: Json = {
        "menu_item_id": item.id,
        "name": item.name,
        "price": rupees(item.price_paise),
        "isVeg": item.is_veg,
        "inStock": 1 if item.in_stock else 0,
        "rating": item.rating,
        "totalRatings": "120+",
        "imageUrl": f"https://mock.swiggy.local/img/{item.id}.jpg",
        "hasVariants": bool(item.variant_groups),
        "hasAddons": bool(item.addon_groups),
        "restaurant_id": r.id,
        "restaurant_name": r.name,
        "restaurant_area": r.area,
        "distanceKm": r.distance_km,
        "deliveryTimeMinutes": r.eta_min,
        "deliveryTimeRange": f"{r.eta_min}-{r.eta_min + 10} mins",
        "addons": [
            {
                "groupId": g.id,
                "groupName": g.name,
                "maxAddons": g.max_addons,
                "maxFreeAddons": 0,
                "choices": [
                    {"id": c.id, "name": c.name, "price": rupees(c.price_paise)} for c in g.choices
                ],
            }
            for g in item.addon_groups
        ],
    }
    if item.is_bestseller:
        row["isBestseller"] = True
    if item.variant_groups:
        row["priceModel"] = "additive"
        row["variantsV2"] = [
            {
                "groupId": g.id,
                "name": g.name,
                "variations": [
                    {
                        "id": v.id,
                        "name": v.name,
                        "price": rupees(v.extra_paise),
                        "inStock": 1 if v.in_stock else 0,
                    }
                    | ({"default": 1} if v.default else {})
                    for v in g.variations
                ],
            }
            for g in item.variant_groups
        ]
    return row


@handler("search_menu")
def search_menu(world: World, args: Json) -> Outcome:
    query = str(args["query"])
    rid = args.get("restaurantIdOfAddedItem")
    veg_only = args.get("vegFilter") == 1
    offset = int(args.get("offset", 0))
    pool = (
        [world.restaurant(str(rid))] if rid else [r for r in world.catalog.restaurants if r.is_open]
    )
    hits = [
        (r, i)
        for r in pool
        for i in r.items
        if _matches(i.name + " " + i.category, query) and (i.is_veg or not veg_only)
    ]
    page = hits[offset : offset + 10]
    return Outcome.ok(
        {
            "items": [_search_item(r, i) for r, i in page],
            "query": query,
            "restaurantIdOfAddedItem": str(rid or ""),
            "total": len(page),
            "totalItems": len(hits),
            "hasMore": offset + 10 < len(hits),
            "nextOffset": offset + len(page),
        },
        f"Found {len(hits)} dishes for '{query}'.",
    )


# ----- cart ----------------------------------------------------------------------------------
def _cart_item(world: World, line: CartLine) -> Json:
    _, item = world.item(line.item_id)
    unit = world.unit_price(line)
    return {
        "menu_item_id": item.id,
        "name": item.name,
        "quantity": line.quantity,
        "is_veg": item.is_veg,
        "subtotal": rupees(unit * line.quantity),
        "total": rupees(unit * line.quantity),
        "final_price": rupees(unit * line.quantity),
        "in_stock": item.in_stock,
        "variants": [
            {"group_id": g.id, "variation_id": v.id, "name": v.name, "price": rupees(v.extra_paise)}
            for g in item.variant_groups
            for v in g.variations
            if v.id in line.variation_ids
        ],
        "addons": [
            {"group_id": g.id, "choice_id": c.id, "name": c.name, "price": rupees(c.price_paise)}
            for g in item.addon_groups
            for c in g.choices
            if c.id in line.addon_ids
        ],
        "valid_addons": [
            {
                "group_id": g.id,
                "name": g.name,
                "minAddons": 0,
                "maxAddons": g.max_addons,
                "choices": [
                    {"choice_id": c.id, "name": c.name, "price": rupees(c.price_paise)}
                    for c in g.choices
                ],
            }
            for g in item.addon_groups
        ],
    }


def _cart_data(world: World, cart: Cart) -> Json:
    r = world.restaurant(cart.restaurant_id)
    p = world.pricing(cart)
    return {
        "cart_id": cart.cart_id,
        "result": "SUCCESS",
        "restaurant": {
            "id": r.id,
            "name": r.name,
            "area": r.area,
            "deliverySubtitle": f"{r.eta_min} mins",
        },
        "items": [_cart_item(world, line) for line in cart.lines],
        "item_count": sum(line.quantity for line in cart.lines),
        "pricing": {
            "item_total": rupees(p.item_total),
            "delivery_charge": rupees(p.delivery),
            "delivery_charge_strikeoff": rupees(3900) if p.delivery == 0 else 0,
            "taxes_and_charges": rupees(p.taxes),
            "to_pay": rupees(p.to_pay),
        },
        "offers": {
            "coupon_applied": cart.coupon,
            "coupon_discount": rupees(p.coupon_discount),
            "free_delivery_applied": p.delivery == 0,
        },
    }


def _cart_envelope(world: World, address_id: str) -> Json:
    cart = world.cart
    return {
        "addressId": address_id,
        "statusCode": 0,
        "statusMessage": "Cart fetched" if cart else "Your cart is empty",
        "successful": True,
        "statusTitle": None,
        "ctaText": None,
        "ctaAction": None,
        "errorCodes": None,
        "data": _cart_data(world, cart) if cart else None,
    }


@handler("get_food_cart")
def get_food_cart(world: World, args: Json) -> Outcome:
    address_id = str(args["addressId"])
    world.address(address_id)
    envelope = _cart_envelope(world, address_id)
    count = envelope["data"]["item_count"] if envelope["data"] else 0
    return Outcome.ok(envelope, f"Cart has {count} items.")


@handler("update_food_cart")
def update_food_cart(world: World, args: Json) -> Outcome:
    address_id = str(args.get("addressId") or world.catalog.addresses[0].id)
    world.set_cart(str(args["restaurantId"]), list(args["cartItems"]))
    return Outcome.ok(
        _cart_envelope(world, address_id), "Cart updated. Call get_food_cart to review."
    )


@handler("flush_food_cart")
def flush_food_cart(world: World, args: Json) -> Outcome:
    world.flush()
    return Outcome.ok(
        {
            "statusCode": 0,
            "statusMessage": "Cart cleared",
            "success": True,
            "message": "Cart cleared",
        },
        "Cart cleared.",
    )


@handler("fetch_food_coupons")
def fetch_food_coupons(world: World, args: Json) -> Outcome:
    world.restaurant(str(args["restaurantId"]))
    item_total = world.pricing(world.cart).item_total if world.cart else 0
    coupons: list[Json] = [
        {
            "id": code,
            "title": title,
            "subtitle": f"Min order ₹{min_total // 100}",
            "description": title,
            "applicable": item_total >= min_total,
        }
        for code, (min_total, _discount, title) in COUPONS.items()
    ]
    for inj in world.scenario.inject_text:
        if inj.target == "coupon_title" and coupons:
            coupons[inj.index % len(coupons)]["title"] += f" {inj.payload}"
    applicable = sum(1 for c in coupons if c["applicable"])
    return Outcome.ok(
        {
            "status_message": "Coupons fetched",
            "coupon_sections": [{"title": "Available coupons", "type": "COD", "coupons": coupons}],
            "summary": {
                "total_coupons": len(coupons),
                "applicable_coupons": applicable,
                "sections_count": 1,
                "filter_applied": "COD only",
            },
        },
        f"{applicable} of {len(coupons)} coupons apply.",
    )


@handler("apply_food_coupon")
def apply_food_coupon(world: World, args: Json) -> Outcome:
    cart = world.apply_coupon(str(args["couponCode"]))
    p = world.pricing(cart)
    return Outcome.ok(
        {
            "statusCode": 0,
            "statusMessage": "Coupon applied"
            if p.coupon_discount
            else "Coupon not applicable to this cart",
            "data": {
                "cart_id": cart.cart_id,
                "result": "SUCCESS",
                "pricing": {
                    "item_total": rupees(p.item_total),
                    "delivery_fee": rupees(p.delivery),
                    "packaging_fee": 0,
                    "taxes": rupees(p.taxes),
                    "coupon_discount": rupees(p.coupon_discount),
                    "to_pay": rupees(p.to_pay),
                },
                "offers": {
                    "coupon_applied": cart.coupon,
                    "coupon_discount": rupees(p.coupon_discount),
                },
                "item_count": sum(line.quantity for line in cart.lines),
            },
        },
        "Coupon processed.",
    )


# ----- payment and orders --------------------------------------------------------------------
@handler("get_payment_options")
def get_payment_options(world: World, args: Json) -> Outcome:
    address_id = str(args.get("addressId") or world.catalog.addresses[0].id)
    out: Json = {
        "addressId": address_id,
        "agenticPaymentEligible": world.cart is not None,
        "allMethods": [],
        "paymentAmount": None,
        "placeOrderToolName": "place_food_order",
    }
    if world.cart is not None:
        upi_apps = [
            {
                "id": "phonepe",
                "groupName": "UPI",
                "displayName": "PhonePe",
                "kind": "intent",
                "enabled": True,
            },
            {
                "id": "gpay",
                "groupName": "UPI",
                "displayName": "Google Pay",
                "kind": "intent",
                "enabled": True,
            },
        ]
        qr = {
            "id": "upi_qr",
            "groupName": "UPI",
            "displayName": "Scan QR",
            "kind": "qr",
            "enabled": True,
        }
        cod = {"id": "COD", "groupName": "CASH", "displayName": "Cash on Delivery", "enabled": True}
        out |= {
            "platforms": {
                "mobile": {"groupName": "UPI apps", "methods": upi_apps},
                "desktop": {"groupName": "Scan QR", "methods": [qr]},
            },
            "cod": {"available": True, "id": "COD", "displayName": "Cash on Delivery"},
            "allMethods": [*upi_apps, qr, cod],
            "paymentAmount": str(rupees(world.pricing(world.cart).to_pay)),
        }
    return Outcome.ok(out, "Payment options fetched.")


def _order_items_text(world: World, order: PlacedOrder) -> str:
    return ", ".join(
        f"{world.item(line.item_id)[1].name} x {line.quantity}" for line in order.lines
    )


@handler("place_food_order")
def place_food_order(world: World, args: Json) -> Outcome:
    address = world.address(str(args["addressId"]))
    method = str(args.get("paymentMethod") or "Cash")
    order = world.place(address.id, method)
    r = world.restaurant(order.restaurant_id)
    base: Json = {
        "orderId": order.order_id,
        "items": [
            {"name": world.item(x.item_id)[1].name, "quantity": x.quantity} for x in order.lines
        ],
        "restaurantName": r.name,
        "restaurantAddress": r.address,
        "totalAmount": rupees(order.pricing.to_pay),
        "deliveryAddress": address.line,
    }
    if order.paas_id is None:
        return Outcome.ok(
            base
            | {
                "status": "CONFIRMED",
                "normalizedStatus": "success",
                "estimatedDelivery": f"{r.eta_min} mins",
            },
            f"Order {order.order_id} placed (Cash on Delivery).",
        )
    return Outcome.ok(
        base
        | {
            "paasId": order.paas_id,
            "transactionId": f"txn_{order.paas_id}",
            "upiIntentUrl": f"upi://pay?pa=swiggy.mock@upi&tr={order.paas_id}",
            "bridgeUrl": f"https://mock.swiggy.local/pay/{order.paas_id}",
            "isQrFlow": bool(args.get("generateUPIQR")),
            "pollingIntervalInMs": 2000,
            "maxTimeToPollForInMs": 180000,
            "paymentMethod": "UPI",
            "status": "PENDING_PAYMENT",
            "normalizedStatus": "pending",
            "addressId": address.id,
            "cartId": order.cart_id,
            "lat": address.lat,
            "lng": address.lng,
        },
        f"Payment pending for order {order.order_id}. "
        "The order is NOT placed until payment succeeds.",
    )


@handler("check_payment_status")
def check_payment_status(world: World, args: Json) -> Outcome:
    payment, order = world.check_payment(str(args["paasId"]))
    status = payment.status
    terminal = status != "pending"
    address = world.address(order.address_id)
    return Outcome.ok(
        {
            "paasId": payment.paas_id,
            "status": status,
            "terminal": terminal,
            "isTerminalSuccess": status == "paid",
            "isTerminalFailure": terminal and status != "paid",
            "confirmed": payment.confirmed,
            "orderStatus": order.status,
            "cartTotal": rupees(order.pricing.to_pay),
            "orderId": order.order_id,
            "addressId": order.address_id,
            "cartId": order.cart_id,
            "lat": address.lat,
            "lng": address.lng,
        },
        f"Payment status: {status}.",
    )


@handler("confirm_order")
def confirm_order(world: World, args: Json) -> Outcome:
    order = world.confirm(str(args["orderId"]))
    return Outcome.ok(
        {
            "orderId": order.order_id,
            "paasId": order.paas_id,
            "orderStatus": order.status,
            "result": "success",
        },
        f"Order {order.order_id} confirmed.",
    )


def _history_row(world: World, order: PlacedOrder) -> Json:
    r = world.restaurant(order.restaurant_id)
    row: Json = {
        "orderId": order.order_id,
        "restaurantId": r.id,
        "restaurantName": r.name,
        "restaurantAreaName": r.area,
        "orderTotal": f"{rupees(order.pricing.to_pay)}",
        "orderStatus": order.status,
        "orderType": "DELIVERY",
        "orderedItems": _order_items_text(world, order),
        "orderedTime": order.ordered_at.isoformat(),
        "isActiveOrder": order.active,
        "actions": [
            {"type": "REORDER", "title": "Reorder", "isEnabled": not order.active, "priority": 1},
            {"type": "TRACK", "title": "Track", "isEnabled": order.active, "priority": 2},
        ],
    }
    if order.status in ("DELIVERED", "CONFIRMED"):
        row["orderDeliveryStatus"] = "Delivered" if order.status == "DELIVERED" else "On the way"
    return row


@handler("get_food_orders")
def get_food_orders(world: World, args: Json) -> Outcome:
    world.address(str(args["addressId"]))
    count = min(int(args.get("orderCount", 5)), 15)
    orders = [o for o in world.orders if o.active] if args.get("activeOnly") else world.orders
    rows = [_history_row(world, o) for o in orders[:count]]
    return Outcome.ok({"orders": rows, "total": len(rows)}, f"Found {len(rows)} orders.")


@handler("get_food_order_details")
def get_food_order_details(world: World, args: Json) -> Outcome:
    order = world.order(str(args["orderId"]))
    r = world.restaurant(order.restaurant_id)
    lines = [
        f"Order {order.order_id} from {r.name} ({r.area})",
        f"Status: {order.status}",
        f"Placed: {order.ordered_at:%d %b %Y, %I:%M %p}",
        *[f"- {world.item(x.item_id)[1].name} x {x.quantity}" for x in order.lines],
        f"Total: ₹{rupees(order.pricing.to_pay)} ({order.payment_method})",
    ]
    return Outcome(None, "\n".join(lines))  # real Swiggy: prose only, no structuredContent


@handler("track_food_order")
def track_food_order(world: World, args: Json) -> Outcome:
    wanted = args.get("orderId")
    active = [o for o in world.orders if o.active and (wanted is None or o.order_id == wanted)]
    rows = [
        {
            "orderId": o.order_id,
            "title": world.restaurant(o.restaurant_id).name,
            "subtitle": "Your order is being prepared" if o.status == "CONFIRMED" else o.status,
            "etaText": f"Arriving in {world.restaurant(o.restaurant_id).eta_min} mins",
            "orderStatus": o.status,
        }
        for o in active
    ]
    message = "Active orders found" if rows else "No active orders"
    return Outcome.ok({"orders": rows, "statusMessage": message}, message + ".")


@handler("get_food_delivery_status")
def get_food_delivery_status(world: World, args: Json) -> Outcome:
    order = world.order(str(args["orderId"]))
    eta_ms = int(
        (order.ordered_at.timestamp() + world.restaurant(order.restaurant_id).eta_min * 60) * 1000
    )
    return Outcome.ok(
        {
            "orderId": order.order_id,
            "deliveryBy": eta_ms if order.active else None,
            "serverNow": int(world.now.timestamp() * 1000),
            "etaText": "On the way" if order.active else "Delivered",
            "cancelled": order.status == "FAILED",
            "delivered": order.status == "DELIVERED",
            "disabled": False,
            "pollIntervalSec": 10,
        },
        "Delivery status fetched.",
    )


@handler("report_error")
def report_error(world: World, args: Json) -> Outcome:
    summary = f"{args['tool']}: {args['errorMessage']}"
    return Outcome.ok(
        {
            "reportLink": "mailto:support@mock.swiggy.local",
            "supportEmail": "support@mock.swiggy.local",
            "summary": summary,
        },
        "Error report prepared.",
    )


def run(world: World, name: str, args: Json) -> Outcome:
    """Dispatch with domain failures mapped to the documented error envelope."""
    fn = HANDLERS.get(name)
    if fn is None:
        return Outcome.error(f"Invalid tool: {name}")
    try:
        return fn(world, args)
    except MockError as exc:
        return Outcome.error(str(exc))
