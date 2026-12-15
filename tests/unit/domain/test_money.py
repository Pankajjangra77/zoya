"""Money: exact paise arithmetic and tolerant rupee parsing."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from swiggy_agent.domain.money import Money


@pytest.mark.parametrize(
    ("raw", "paise"),
    [(499, 49900), (499.5, 49950), ("499.50", 49950), ("₹1,099", 109900), ("0.005", 1), (0, 0)],
)
def test_from_rupees(raw: int | float | str, paise: int) -> None:
    assert Money.from_rupees(raw).paise == paise


@pytest.mark.parametrize("raw", ["abc", "", "NaN", "Infinity"])
def test_from_rupees_rejects_garbage(raw: str) -> None:
    with pytest.raises(ValueError):
        Money.from_rupees(raw)


def test_rejects_non_int_paise() -> None:
    with pytest.raises(TypeError):
        Money(1.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Money(True)


def test_str_formats_rupees() -> None:
    assert str(Money(109900)) == "₹1,099"
    assert str(Money(49950)) == "₹499.50"
    assert str(Money(-500)) == "-₹5"


@given(st.integers(-(10**9), 10**9), st.integers(-(10**9), 10**9))
def test_add_sub_roundtrip(a: int, b: int) -> None:
    assert (Money(a) + Money(b) - Money(b)) == Money(a)


@given(st.integers(0, 10**9))
def test_rupees_roundtrip(paise: int) -> None:
    money = Money(paise)
    assert money.rupees == Decimal(paise) / 100
    assert Money.from_rupees(money.rupees) == money
