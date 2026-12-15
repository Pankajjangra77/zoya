"""Seeded synthetic catalog: fictional restaurants, Indian dishes, addresses and order history.

The same seed always produces the same catalog. Internal prices are integer paise. Catalog
objects are mutable on purpose: scenarios mark items out of stock, change prices and inject
text while the world runs.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
# Fixed "now" (a Saturday evening), so "last Friday" and other relative dates are deterministic.
DEFAULT_NOW = datetime(2026, 12, 5, 20, 0, tzinfo=IST)


@dataclass(slots=True)
class Variation:
    id: str
    name: str
    extra_paise: int
    in_stock: bool = True
    default: bool = False


@dataclass(slots=True)
class VariantGroup:
    id: str
    name: str
    variations: list[Variation]


@dataclass(slots=True)
class AddonChoice:
    id: str
    name: str
    price_paise: int


@dataclass(slots=True)
class AddonGroup:
    id: str
    name: str
    max_addons: int
    choices: list[AddonChoice]


@dataclass(slots=True)
class MenuItem:
    id: str
    name: str
    description: str
    category: str
    price_paise: int
    is_veg: bool
    in_stock: bool = True
    is_bestseller: bool = False
    rating: str = "4.2"
    variant_groups: list[VariantGroup] = field(default_factory=lambda: list[VariantGroup]())
    addon_groups: list[AddonGroup] = field(default_factory=lambda: list[AddonGroup]())


@dataclass(slots=True)
class Restaurant:
    id: str
    name: str
    area: str
    cuisines: list[str]
    rating: float
    total_ratings: str
    cost_for_two: int
    distance_km: float
    eta_min: int
    is_open: bool
    items: list[MenuItem]
    city: str = "Bengaluru"
    address: str = ""


@dataclass(slots=True)
class Address:
    id: str
    line: str
    category: str
    tag: str
    phone: str
    lat: float
    lng: float


@dataclass(slots=True)
class PastOrder:
    order_id: str
    restaurant_id: str
    item_ids: list[tuple[str, int]]  # (item id, quantity)
    ordered_at: datetime


@dataclass(slots=True)
class Catalog:
    restaurants: list[Restaurant]
    addresses: list[Address]
    past_orders: list[PastOrder]

    def restaurant(self, restaurant_id: str) -> Restaurant | None:
        return next((r for r in self.restaurants if r.id == restaurant_id), None)

    def item(self, item_id: str) -> tuple[Restaurant, MenuItem] | None:
        for r in self.restaurants:
            for i in r.items:
                if i.id == item_id:
                    return r, i
        return None


# (name, is_veg, base price in rupees, description, category)
_DISHES: dict[str, list[tuple[str, bool, int, str, str]]] = {
    "Biryani": [
        (
            "Chicken Dum Biryani",
            False,
            299,
            "Slow-cooked dum biryani with tender chicken",
            "Biryani",
        ),
        ("Veg Dum Biryani", True, 219, "Basmati rice layered with spiced vegetables", "Biryani"),
        ("Paneer Biryani", True, 249, "Biryani with marinated paneer cubes", "Biryani"),
        ("Mutton Biryani", False, 389, "Hyderabadi-style mutton biryani", "Biryani"),
        ("Raita", True, 49, "Chilled curd with cucumber and roasted jeera", "Sides"),
        ("Mirchi ka Salan", True, 59, "Tangy chilli and peanut curry", "Sides"),
        ("Double ka Meetha", True, 89, "Bread pudding with saffron and dry fruits", "Desserts"),
    ],
    "North Indian": [
        (
            "Paneer Butter Masala",
            True,
            269,
            "Paneer in a rich tomato and butter gravy",
            "Main Course",
        ),
        ("Dal Makhani", True, 229, "Black lentils simmered overnight with cream", "Main Course"),
        ("Butter Chicken", False, 329, "Tandoori chicken in makhani gravy", "Main Course"),
        ("Butter Naan", True, 49, "Soft tandoor naan brushed with butter", "Breads"),
        ("Tandoori Roti", True, 25, "Whole wheat tandoor roti", "Breads"),
        ("Jeera Rice", True, 149, "Basmati rice tempered with cumin", "Rice"),
        ("Gulab Jamun", True, 69, "Two warm gulab jamuns", "Desserts"),
    ],
    "South Indian": [
        ("Masala Dosa", True, 99, "Crisp dosa with potato masala, chutney and sambar", "Dosa"),
        ("Rava Dosa", True, 109, "Lacy semolina dosa", "Dosa"),
        ("Idli Vada", True, 79, "Two idlis and one medu vada", "Breakfast"),
        ("Ven Pongal", True, 89, "Rice and moong dal with pepper and ghee", "Breakfast"),
        ("Filter Coffee", True, 39, "Strong South Indian filter coffee", "Beverages"),
    ],
    "Chinese": [
        ("Veg Hakka Noodles", True, 179, "Wok-tossed noodles with vegetables", "Noodles"),
        ("Chilli Chicken", False, 249, "Indo-Chinese chilli chicken, dry", "Starters"),
        ("Veg Manchurian", True, 189, "Vegetable balls in Manchurian gravy", "Starters"),
        ("Egg Fried Rice", False, 169, "Fried rice with scrambled egg", "Rice"),
    ],
    "Momos": [
        ("Veg Steamed Momos", True, 119, "Eight steamed vegetable momos", "Momos"),
        ("Chicken Steamed Momos", False, 149, "Eight steamed chicken momos", "Momos"),
        ("Paneer Fried Momos", True, 139, "Crispy fried paneer momos", "Momos"),
    ],
    "Pizza": [
        ("Margherita Pizza", True, 199, "Classic cheese and tomato pizza", "Pizza"),
        ("Farmhouse Pizza", True, 299, "Onion, capsicum, tomato and mushroom", "Pizza"),
        ("Chicken Tikka Pizza", False, 349, "Chicken tikka, onion and jalapeno", "Pizza"),
        ("Garlic Bread", True, 129, "Four slices of garlic bread", "Sides"),
    ],
    "Rolls": [
        ("Paneer Tikka Roll", True, 149, "Paneer tikka wrapped in a rumali roti", "Rolls"),
        ("Egg Roll", False, 99, "Kolkata-style egg roll", "Rolls"),
        ("Chicken Kathi Roll", False, 169, "Chicken kathi roll with onions", "Rolls"),
    ],
    "Thali": [
        ("Veg Thali", True, 199, "Dal, two sabzis, rice, three rotis and sweet", "Thali"),
        ("Special Thali", True, 299, "Paneer, dal, two sabzis, rice, rotis and sweet", "Thali"),
    ],
    "Street Food": [
        ("Masala Chai", True, 30, "Kadak masala chai", "Beverages"),
        ("Samosa", True, 25, "Punjabi samosa with chutney", "Snacks"),
        ("Vada Pav", True, 35, "Mumbai vada pav", "Snacks"),
        ("Bun Maska", True, 40, "Soft bun with butter", "Snacks"),
    ],
    "Burgers": [
        ("Aloo Tikki Burger", True, 79, "Crispy aloo tikki burger", "Burgers"),
        ("Chicken Burger", False, 149, "Grilled chicken burger", "Burgers"),
        ("Peri Peri Fries", True, 99, "Fries with peri peri seasoning", "Sides"),
    ],
}

_RESTAURANTS: list[tuple[str, list[str], str]] = [
    ("Dum Pukht Kitchen", ["Biryani", "North Indian"], "Koramangala"),
    ("Hyderabadi Handi House", ["Biryani"], "HSR Layout"),
    ("Paneer Palace", ["North Indian"], "Indiranagar"),
    ("Udupi Upahar", ["South Indian"], "Jayanagar"),
    ("Wok Wala", ["Chinese", "Momos"], "BTM Layout"),
    ("Momo Mania", ["Momos"], "Koramangala"),
    ("Pizza Adda", ["Pizza"], "Indiranagar"),
    ("Rolls Raja", ["Rolls"], "HSR Layout"),
    ("Thali Ghar", ["Thali", "North Indian"], "Whitefield"),
    ("Chai Sutta Corner", ["Street Food"], "Koramangala"),
    ("Burger Bhai", ["Burgers"], "Bellandur"),
    ("Andhra Spice House", ["Biryani", "South Indian"], "Marathahalli"),
]


def _pizza_sizes(prefix: str) -> VariantGroup:
    return VariantGroup(
        f"{prefix}_size",
        "Size",
        [
            Variation(f"{prefix}_reg", "Regular", 0, default=True),
            Variation(f"{prefix}_med", "Medium", 15000),
            Variation(f"{prefix}_lrg", "Large", 30000),
        ],
    )


def _addons_for(name: str, prefix: str) -> list[AddonGroup]:
    if "Biryani" in name:
        return [
            AddonGroup(
                f"{prefix}_extras",
                "Extras",
                3,
                [
                    AddonChoice(f"{prefix}_raita", "Extra Raita", 4900),
                    AddonChoice(f"{prefix}_egg", "Boiled Egg", 2000),
                    AddonChoice(f"{prefix}_salan", "Extra Salan", 3900),
                ],
            )
        ]
    if "Pizza" in name:
        return [
            AddonGroup(
                f"{prefix}_toppings",
                "Extra Toppings",
                0,
                [
                    AddonChoice(f"{prefix}_cheese", "Extra Cheese", 5900),
                    AddonChoice(f"{prefix}_jalapeno", "Jalapeno", 3900),
                ],
            )
        ]
    return []


def build_catalog(seed: int = 7, now: datetime = DEFAULT_NOW) -> Catalog:
    # Seeded, reproducible fake catalogue data; not used for anything security related.
    rng = random.Random(seed)  # noqa: S311  # nosec B311
    restaurants: list[Restaurant] = []
    item_seq = 0
    for r_idx, (name, cuisines, area) in enumerate(_RESTAURANTS):
        items: list[MenuItem] = []
        for cuisine in cuisines:
            for dish, veg, price, desc, category in _DISHES[cuisine]:
                item_seq += 1
                iid = f"itm_{item_seq:04d}"
                factor = rng.uniform(0.9, 1.15)
                items.append(
                    MenuItem(
                        id=iid,
                        name=dish,
                        description=desc,
                        category=category,
                        price_paise=round(price * factor) * 100,
                        is_veg=veg,
                        in_stock=rng.random() > 0.05,
                        is_bestseller=rng.random() < 0.2,
                        rating=f"{rng.uniform(3.8, 4.8):.1f}",
                        variant_groups=[_pizza_sizes(iid)] if "Pizza" in dish else [],
                        addon_groups=_addons_for(dish, iid),
                    )
                )
        restaurants.append(
            Restaurant(
                id=f"rest_{r_idx + 1:03d}",
                name=name,
                area=area,
                cuisines=cuisines,
                rating=round(rng.uniform(3.7, 4.7), 1),
                total_ratings=f"{rng.randint(1, 20)}K+",
                cost_for_two=rng.choice([200, 300, 400, 500, 600]),
                distance_km=round(rng.uniform(0.8, 9.5), 1),
                eta_min=rng.randint(20, 55),
                is_open=r_idx != 10,  # one restaurant (Burger Bhai) is closed
                items=items,
                address=f"{rng.randint(1, 120)}, {area} Main Road, Bengaluru",
            )
        )
    addresses = [
        Address(
            "addr_home_01",
            "Flat 402, Sunrise Apartments, 5th Cross, Koramangala",
            "Home",
            "Home",
            "+91-90000-00001",
            12.9352,
            77.6245,
        ),
        Address(
            "addr_work_02",
            "Tower B, Tech Park, Outer Ring Road, Bellandur",
            "Work",
            "Office",
            "+91-90000-00001",
            12.9260,
            77.6762,
        ),
    ]
    return Catalog(restaurants, addresses, _history(restaurants, rng, now))


def _history(restaurants: list[Restaurant], rng: random.Random, now: datetime) -> list[PastOrder]:
    """12 past orders over ~6 weeks, newest first. Includes a biryani order on the last Friday."""
    open_rs = [r for r in restaurants if r.is_open]
    last_friday = now - timedelta(days=(now.weekday() - 4) % 7 or 7)
    biryani_r = restaurants[0]
    biryani = next(i for i in biryani_r.items if i.name == "Chicken Dum Biryani")
    raita = next(i for i in biryani_r.items if i.name == "Raita")
    orders = [
        PastOrder(
            "ord_900012",
            biryani_r.id,
            [(biryani.id, 2), (raita.id, 1)],
            last_friday.replace(hour=20, minute=40),
        )
    ]
    for n in range(11):
        r = rng.choice(open_rs)
        picks = rng.sample(r.items, k=min(len(r.items), rng.randint(1, 3)))
        when = now - timedelta(days=rng.randint(9, 45), hours=rng.randint(0, 10))
        orders.append(
            PastOrder(f"ord_{900011 - n}", r.id, [(i.id, rng.randint(1, 2)) for i in picks], when)
        )
    orders.sort(key=lambda o: o.ordered_at, reverse=True)
    return orders
