"""VAT on what customers pay.

Prices set in the Owner Dashboard are net. VAT (`billing.vat_pct`) is added on top at checkout, so the customer pays
net + VAT and the invoice shows both. `billing.prices_include_vat = true` switches to VAT-inclusive prices (VAT is
then taken out of the price instead of added).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core.platform_settings import setting


@dataclass(frozen=True)
class Vat:
    pct: float
    included: bool


@dataclass(frozen=True)
class Charge:
    net: int      # after discounts, before VAT
    vat: int
    gross: int    # what the customer pays

    def meta(self, v: Vat) -> dict[str, Any]:
        return {"net": self.net, "vat": self.vat, "vat_pct": v.pct, "vat_included": v.included}


async def terms(conn: AsyncConnection) -> Vat:
    pct = float(await setting(conn, "billing.vat_pct", 0) or 0)
    included = str(await setting(conn, "billing.prices_include_vat", False)).lower() == "true"
    return Vat(max(pct, 0.0), included)


def charge(amount: int, v: Vat) -> Charge:
    """The charge for a price (minor units) under the VAT terms."""
    if v.pct <= 0 or amount <= 0:
        return Charge(amount, 0, amount)
    if v.included:
        net = round(amount * 100 / (100 + v.pct))
        return Charge(net, amount - net, amount)
    vat = round(amount * v.pct / 100)
    return Charge(amount, vat, amount + vat)
