"""Food capability: domain objects the agent reasons about, free of Swiggy's wire format.

Swiggy's raw shapes are inconsistent (field names, numeric types, envelopes). The
anti-corruption mappers in ``infrastructure/swiggy/mappers`` turn them into these immutable
values, and nothing outside the adapter ever sees a raw Swiggy dict.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from swiggy_agent.domain.money import Money


@dataclass(frozen=True, slots=True)
class Address:
    id: str
    label: str
    line: str


@dataclass(frozen=True, slots=True)
class AddressBook:
    addresses: tuple[Address, ...]
    suggested_id: str | None
    needs_confirmation: bool  # several saved addresses: suggested_id is only a guess


@dataclass(frozen=True, slots=True)
class Restaurant:
    id: str
    name: str
    area: str
    cuisines: tuple[str, ...]
    rating: float | None
    distance_km: float | None
    eta_minutes: int | None
    is_open: bool


@dataclass(frozen=True, slots=True)
class AddonChoice:
    group_id: str
    choice_id: str
    name: str
    price: Money


@dataclass(frozen=True, slots=True)
class MenuItem:
    id: str
    name: str
    price: Money
    is_veg: bool | None  # None = Swiggy did not say; never guess a diet flag
    in_stock: bool
    restaurant_id: str
    restaurant_name: str
    has_variants: bool
    addons: tuple[AddonChoice, ...] = ()


@dataclass(frozen=True, slots=True)
class CartRequestLine:
    item_id: str
    quantity: int
    variations: tuple[tuple[str, str], ...] = ()  # (group_id, variation_id)
    addons: tuple[tuple[str, str], ...] = ()  # (group_id, choice_id)


@dataclass(frozen=True, slots=True)
class CartLine:
    item_id: str
    name: str
    quantity: int
    total: Money
    in_stock: bool
    is_veg: bool | None


@dataclass(frozen=True, slots=True)
class CartPricing:
    item_total: Money
    delivery: Money
    taxes_and_charges: Money
    coupon_discount: Money
    to_pay: Money  # what the cap and every user-facing total must use


@dataclass(frozen=True, slots=True)
class Cart:
    cart_id: str
    restaurant_id: str
    restaurant_name: str
    lines: tuple[CartLine, ...]
    pricing: CartPricing
    coupon_code: str | None

    @property
    def coupon_applied(self) -> bool:
        """Docs: a coupon counts as applied only when its discount is > 0."""
        return self.coupon_code is not None and self.pricing.coupon_discount.paise > 0

    @property
    def has_unavailable_items(self) -> bool:
        return any(not line.in_stock for line in self.lines)


@dataclass(frozen=True, slots=True)
class OrderSummary:
    order_id: str
    restaurant_id: str
    restaurant_name: str
    total: Money
    status: str
    ordered_at: datetime | None
    items_text: str
    is_active: bool
