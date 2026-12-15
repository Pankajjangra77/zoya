"""Money as an exact integer number of paise. Never a float: floats break totals and splits."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


@dataclass(frozen=True, slots=True, order=True)
class Money:
    paise: int

    def __post_init__(self) -> None:
        if type(self.paise) is not int:  # rejects float and bool (a bool is an int subclass)
            raise TypeError("Money.paise must be an int")

    @classmethod
    def zero(cls) -> Money:
        return cls(0)

    @classmethod
    def from_rupees(cls, value: int | float | str | Decimal) -> Money:
        """Parse a rupee amount from a tool (``499``, ``499.5``, ``"499.50"``, ``"₹1,099"``)."""
        text = str(value).replace("₹", "").replace(",", "").strip()
        try:
            amount = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"not a rupee amount: {value!r}") from exc
        if not amount.is_finite():
            raise ValueError(f"not a finite rupee amount: {value!r}")
        return cls(int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)))

    def __add__(self, other: Money) -> Money:
        return Money(self.paise + other.paise)

    def __sub__(self, other: Money) -> Money:
        return Money(self.paise - other.paise)

    def times(self, quantity: int) -> Money:
        return Money(self.paise * quantity)

    @property
    def rupees(self) -> Decimal:
        return Decimal(self.paise) / 100

    def __str__(self) -> str:
        sign = "-" if self.paise < 0 else ""
        whole, frac = divmod(abs(self.paise), 100)
        return f"{sign}₹{whole:,}" + (f".{frac:02d}" if frac else "")
