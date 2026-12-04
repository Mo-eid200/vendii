"""Money in integer minor units. Never floats.

Amounts cross the API as {"amount": 15000000, "currency": "EUR"} (minor units) so clients never
round. Parsing helpers exist for humans typing "150.000 €" into a form or a chat.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

MINOR_UNITS: dict[str, int] = {"EUR": 2, "ALL": 2, "USD": 2, "GBP": 2, "JPY": 0, "KWD": 3}


class MoneyError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Money:
    amount: int  # minor units
    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.amount, int) or isinstance(self.amount, bool):
            raise MoneyError("amount must be an int in minor units")
        if len(self.currency) != 3 or not self.currency.isupper():
            raise MoneyError(f"bad currency code {self.currency!r}")

    @classmethod
    def from_major(cls, value: Decimal | str | int, currency: str) -> Money:
        try:
            d = Decimal(str(value))
        except InvalidOperation as exc:
            raise MoneyError(f"not a number: {value!r}") from exc
        exp = Decimal(1).scaleb(-minor_units(currency))
        minor = (d.quantize(exp, rounding=ROUND_HALF_EVEN) * (10 ** minor_units(currency))).to_integral_value()
        return cls(int(minor), currency)

    def to_major(self) -> Decimal:
        return Decimal(self.amount).scaleb(-minor_units(self.currency))

    def _same(self, other: Money) -> None:
        if other.currency != self.currency:
            raise MoneyError(f"currency mismatch {self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount - other.amount, self.currency)

    def percent_bps(self, bps: int) -> Money:
        """Basis-point share, banker's rounding: 250 bps of 100.00 EUR = 2.50 EUR."""
        q = (Decimal(self.amount) * bps / 10_000).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
        return Money(int(q), self.currency)

    def allocate(self, ratios: list[int]) -> list[Money]:
        """Split without losing a cent: remainders go to the first shares."""
        total = sum(ratios)
        if total <= 0:
            raise MoneyError("ratios must sum to > 0")
        shares = [self.amount * r // total for r in ratios]
        for i in range(self.amount - sum(shares)):
            shares[i % len(shares)] += 1
        return [Money(s, self.currency) for s in shares]


def minor_units(currency: str) -> int:
    return MINOR_UNITS.get(currency, 2)


_NUM = re.compile(r"(?P<num>\d[\d.,\s']*)\s*(?P<mult>k|m|mln|mije|milion[ëe]?)?\b", re.IGNORECASE)


def parse_human_amount(text: str) -> Decimal | None:
    """'150.000', '150,000', '150k', '1.2m', '85 mijë' -> Decimal in major units.

    A single separator followed by exactly 3 digits is a thousands separator (European and
    Anglo usage both); otherwise it is the decimal mark.
    """
    m = _NUM.search(text)
    if not m:
        return None
    raw = re.sub(r"[\s']", "", m.group("num")).rstrip(".,")
    seps = [c for c in raw if c in ".,"]
    if seps:
        last = max(raw.rfind("."), raw.rfind(","))
        tail = raw[last + 1 :]
        if len(set(seps)) == 1 and len(tail) == 3 and (len(seps) > 1 or len(raw[:last]) <= 3):
            raw = raw.replace(seps[0], "")
        else:
            whole = re.sub(r"[.,]", "", raw[:last])
            raw = f"{whole}.{tail}"
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    mult = (m.group("mult") or "").lower()
    if mult in {"k", "mije"}:
        value *= 1_000
    elif mult.startswith(("m", "milion")):
        value *= 1_000_000
    return value
