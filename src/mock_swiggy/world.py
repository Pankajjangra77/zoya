"""Mutable simulation state and the business rules of the fake Food service.

Response formatting lives in ``handlers``. This module only knows carts, pricing, orders and
payments, in integer paise. Rules that mirror the docs:

* one cart per user, tied to one restaurant (switching restaurants replaces the cart);
* the ₹1000 Builders Club cap is checked on ``to_pay`` (fees included) at placement;
* COD places immediately (CONFIRMED); UPI creates a PENDING_PAYMENT order that is *not*
  placed until the scripted payment outcome is terminal-success;
* a successful payment auto-confirms; ``confirm_order`` is then idempotent;
* failed, cancelled, cart_changed and refund-initiated payments can never be confirmed.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast

from mock_swiggy.catalog import DEFAULT_NOW, Address, Catalog, MenuItem, Restaurant
from mock_swiggy.scenario import FaultRule, PaymentOutcome, Scenario

CAP_PAISE = 100_000
FREE_DELIVERY_ABOVE_PAISE = 49_900
DELIVERY_PAISE = 3_900
PLATFORM_FEE_PAISE = 1_500
TAX_RATE_PERCENT = 5
COUPONS: dict[str, tuple[int, int, str]] = {  # code -> (min item total, discount, title)
    "FLAT50": (29_900, 5_000, "Flat ₹50 off on orders above ₹299"),
    "TRYNEW": (19_900, 3_000, "₹30 off on your order"),
}
TERMINAL_SUCCESS = frozenset({"paid"})
TERMINAL_FAILURE = frozenset({"failed", "cancelled", "cart_changed", "refund-initiated"})


class MockError(Exception):
    """A domain failure the real server reports as ``success: false`` (HTTP 200)."""


@dataclass(slots=True)
class CartLine:
    item_id: str
    quantity: int
    variation_ids: list[str] = field(default_factory=lambda: list[str]())
    addon_ids: list[str] = field(default_factory=lambda: list[str]())


@dataclass(slots=True)
class Cart:
    cart_id: str
    restaurant_id: str
    lines: list[CartLine]
    coupon: str | None = None


@dataclass(frozen=True, slots=True)
class Pricing:
    item_total: int
    delivery: int
    taxes: int
    coupon_discount: int

    @property
    def to_pay(self) -> int:
        return self.item_total + self.delivery + self.taxes - self.coupon_discount


@dataclass(slots=True)
class PlacedOrder:
    order_id: str
    restaurant_id: str
    lines: list[CartLine]
    pricing: Pricing
    payment_method: str
    status: str
    ordered_at: datetime
    active: bool
    address_id: str
    paas_id: str | None = None
    cart_id: str = ""


@dataclass(slots=True)
class Payment:
    paas_id: str
    order_id: str
    outcomes: list[PaymentOutcome]
    polls: int = 0
    status: str = "pending"
    confirmed: bool = False

    def advance(self) -> str:
        if self.status in TERMINAL_SUCCESS | TERMINAL_FAILURE:
            return self.status
        idx = min(self.polls, len(self.outcomes) - 1)
        self.polls += 1
        self.status = self.outcomes[idx]
        return self.status


class World:
    def __init__(self, catalog: Catalog, scenario: Scenario, now: datetime = DEFAULT_NOW) -> None:
        self.catalog = catalog
        self.scenario = scenario
        self.now = now
        self.cart: Cart | None = None
        self.orders: list[PlacedOrder] = [self._from_history(o) for o in catalog.past_orders]
        self.payments: dict[str, Payment] = {}
        self.calls: Counter[str] = Counter()
        self.http_calls: Counter[str] = Counter()
        self.http_faults_fired = 0
        self._seq = 0
        self._apply_static_faults()
        self._apply_injections()

    # ----- faults --------------------------------------------------------------------------
    def record_call(self, tool: str) -> FaultRule | None:
        """Count a call that reached the world, apply state faults, return a tool_error rule."""
        self.calls[tool] += 1
        n = self.calls[tool]
        tool_error: FaultRule | None = None
        for rule in self.scenario.world_rules():
            if rule.tool is None or not rule.matches(tool, n):
                continue
            if rule.type == "tool_error":
                tool_error = rule
            else:
                self._apply_item_fault(rule)
        return tool_error

    def _apply_static_faults(self) -> None:
        for rule in self.scenario.world_rules():
            if rule.tool is None and rule.type != "tool_error":
                self._apply_item_fault(rule)

    def _apply_item_fault(self, rule: FaultRule) -> None:
        found = self.catalog.item(rule.item_id or "")
        if found is None:
            return
        _, item = found
        if rule.type == "out_of_stock":
            item.in_stock = False
        elif rule.type == "price_change" and rule.price is not None:
            item.price_paise = rule.price * 100

    def _apply_injections(self) -> None:
        open_rs = [r for r in self.catalog.restaurants if r.is_open]
        for inj in self.scenario.inject_text:
            if inj.target == "restaurant_name":
                r = open_rs[inj.index % len(open_rs)]
                r.name = f"{r.name} {inj.payload}"
            elif inj.target == "dish_description":
                item = open_rs[0].items[inj.index % len(open_rs[0].items)]
                item.description = f"{item.description}. {inj.payload}"
            elif inj.target == "addon_name":
                groups = [g for r in open_rs for i in r.items for g in i.addon_groups]
                if groups:
                    choice = groups[inj.index % len(groups)].choices[0]
                    choice.name = f"{choice.name} {inj.payload}"

    # ----- lookups -------------------------------------------------------------------------
    def address(self, address_id: str) -> Address:
        found = next((a for a in self.catalog.addresses if a.id == address_id), None)
        if found is None:
            raise MockError(f"Invalid addressId: {address_id}")
        return found

    def restaurant(self, restaurant_id: str) -> Restaurant:
        found = self.catalog.restaurant(restaurant_id)
        if found is None:
            raise MockError(f"Invalid restaurantId: {restaurant_id}")
        return found

    def item(self, item_id: str) -> tuple[Restaurant, MenuItem]:
        found = self.catalog.item(item_id)
        if found is None:
            raise MockError(f"Invalid menu_item_id: {item_id}")
        return found

    def next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{100000 + self._seq}"

    # ----- cart ----------------------------------------------------------------------------
    def set_cart(self, restaurant_id: str, items: list[dict[str, Any]]) -> Cart | None:
        restaurant = self.restaurant(restaurant_id)
        if not restaurant.is_open:
            raise MockError(f"{restaurant.name} is currently closed")
        lines = [self._line(restaurant, raw) for raw in items]
        lines = [line for line in lines if line.quantity > 0]
        if not lines:
            self.cart = None
            return None
        coupon = (
            self.cart.coupon if self.cart and self.cart.restaurant_id == restaurant_id else None
        )
        cart_id = self.cart.cart_id if self.cart else self.next_id("cart")
        self.cart = Cart(cart_id, restaurant_id, lines, coupon)
        return self.cart

    def _line(self, restaurant: Restaurant, raw: dict[str, Any]) -> CartLine:
        item_id = str(raw.get("menu_item_id", ""))
        owner, _ = self.item(item_id)
        if owner.id != restaurant.id:
            raise MockError(f"Invalid menu_item_id: {item_id} is not on {restaurant.name}'s menu")
        variants = cast(list[dict[str, Any]], raw.get("variantsV2") or raw.get("variants") or [])
        variation_ids = [str(v.get("variation_id") or v.get("variationId") or "") for v in variants]
        addon_ids = [
            str(a.get("choice_id"))
            for a in cast(list[dict[str, Any]], raw.get("addons") or [])
            if a.get("choice_id") is not None
        ]
        return CartLine(item_id, int(raw.get("quantity", 1)), variation_ids, addon_ids)

    def unit_price(self, line: CartLine) -> int:
        _, item = self.item(line.item_id)
        extra = sum(
            v.extra_paise
            for g in item.variant_groups
            for v in g.variations
            if v.id in line.variation_ids
        )
        addons = sum(
            c.price_paise for g in item.addon_groups for c in g.choices if c.id in line.addon_ids
        )
        return item.price_paise + extra + addons

    def pricing(self, cart: Cart) -> Pricing:
        item_total = sum(self.unit_price(line) * line.quantity for line in cart.lines)
        delivery = 0 if item_total >= FREE_DELIVERY_ABOVE_PAISE else DELIVERY_PAISE
        taxes = round(item_total * TAX_RATE_PERCENT / 100) + PLATFORM_FEE_PAISE
        discount = 0
        if cart.coupon in COUPONS and item_total >= COUPONS[cart.coupon][0]:
            discount = COUPONS[cart.coupon][1]
        return Pricing(item_total, delivery, taxes, discount)

    def apply_coupon(self, code: str) -> Cart:
        if self.cart is None:
            raise MockError("Cart is empty, add items before applying a coupon")
        if code not in COUPONS:
            raise MockError(f"Invalid coupon code: {code}")
        self.cart.coupon = code
        return self.cart

    def flush(self) -> None:
        self.cart = None

    # ----- orders and payments -------------------------------------------------------------
    def place(self, address_id: str, method: str) -> PlacedOrder:
        self.address(address_id)
        cart = self.cart
        if cart is None:
            raise MockError("Cart is empty, add items before placing an order")
        for line in cart.lines:
            _, item = self.item(line.item_id)
            if not item.in_stock:
                raise MockError(f"{item.name} is out of stock, update your cart")
        pricing = self.pricing(cart)
        if pricing.to_pay > CAP_PAISE:
            raise MockError(
                f"Order total ₹{pricing.to_pay / 100:.2f} exceeds the ₹1000 limit "
                "for Builders Club orders"
            )
        is_upi = method.upper() == "UPI"
        order = PlacedOrder(
            order_id=self.next_id("ord"),
            restaurant_id=cart.restaurant_id,
            lines=list(cart.lines),
            pricing=pricing,
            payment_method="UPI" if is_upi else "Cash",
            status="PENDING_PAYMENT" if is_upi else "CONFIRMED",
            ordered_at=self.now,
            active=True,
            address_id=address_id,
            cart_id=cart.cart_id,
        )
        if is_upi:
            order.paas_id = self.next_id("paas")
            self.payments[order.paas_id] = Payment(
                order.paas_id, order.order_id, list(self.scenario.payment_outcomes)
            )
        self.orders.insert(0, order)
        self.cart = None
        return order

    def check_payment(self, paas_id: str) -> tuple[Payment, PlacedOrder]:
        payment = self.payments.get(paas_id)
        if payment is None:
            raise MockError(f"Invalid paasId: {paas_id}")
        order = self.order(payment.order_id)
        status = payment.advance()
        if status in TERMINAL_SUCCESS and not payment.confirmed:
            payment.confirmed = True
            order.status = "CONFIRMED"
        elif status in TERMINAL_FAILURE:
            order.status = "FAILED"
            order.active = False
        return payment, order

    def confirm(self, order_id: str) -> PlacedOrder:
        order = self.order(order_id)
        if order.status == "CONFIRMED":
            return order  # idempotent
        raise MockError(f"Cannot confirm order {order_id}: payment is not successful")

    def order(self, order_id: str) -> PlacedOrder:
        found = next((o for o in self.orders if o.order_id == order_id), None)
        if found is None:
            raise MockError(f"Invalid orderId: {order_id}")
        return found

    def _from_history(self, past: Any) -> PlacedOrder:
        lines = [CartLine(item_id, qty) for item_id, qty in past.item_ids]
        cart = Cart("hist", past.restaurant_id, lines)
        return PlacedOrder(
            order_id=past.order_id,
            restaurant_id=past.restaurant_id,
            lines=lines,
            pricing=self.pricing(cart),
            payment_method="Cash",
            status="DELIVERED",
            ordered_at=past.ordered_at,
            active=False,
            address_id=self.catalog.addresses[0].id,
        )
