"""Promotion pricing: pure functions, no database. The server always recomputes the total;
whatever the browser shows is only a preview."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from vendii.core.errors import ValidationFailed


@dataclass(frozen=True)
class Product:
    key: str
    kind: str                 # tier | ribbon | flash | social
    level: int | None
    allowed_durations: tuple[str, ...]


@dataclass(frozen=True)
class Price:
    product_key: str
    duration_key: str
    sector_key: str | None
    amount: int
    currency: str


@dataclass(frozen=True)
class Wanted:
    product_key: str
    duration_key: str
    flash_price: int | None = None   # minor units, flash deals only


@dataclass
class Line:
    product_key: str
    kind: str
    level: int | None
    duration_key: str
    hours: int
    amount: int
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class Quote:
    lines: list[Line]
    currency: str
    subtotal: int
    discount: int
    total: int


def best_price(prices: list[Price], product_key: str, duration_key: str, sector: str | None) -> Price | None:
    """A sector-specific price beats the country-wide one."""
    matches = [p for p in prices if p.product_key == product_key and p.duration_key == duration_key
               and p.sector_key in (None, sector)]
    if not matches:
        return None
    return sorted(matches, key=lambda p: p.sector_key is None)[0]


def quote(wanted: list[Wanted], *, products: dict[str, Product], prices: list[Price], hours: dict[str, int],
          sector: str | None, listing_price: int | None, listing_currency: str | None,
          max_ribbons: int = 2, flash_min_discount_pct: int = 5, launch_pct: int = 0,
          allow_stacking: bool = False) -> Quote:
    if not wanted:
        raise ValidationFailed("choose at least one option", code="empty_order")
    seen: set[str] = set()
    lines: list[Line] = []
    currencies: set[str] = set()
    tiers = ribbons = flashes = socials = 0
    for w in wanted:
        p = products.get(w.product_key)
        if p is None:
            raise ValidationFailed(f"unknown option {w.product_key}", code="unknown_product")
        if p.key in seen:
            raise ValidationFailed(f"{p.key} is in the order twice", code="duplicate_product")
        seen.add(p.key)
        if w.duration_key not in hours or (p.allowed_durations and w.duration_key not in p.allowed_durations):
            raise ValidationFailed(f"{p.key} is not sold for {w.duration_key}", code="bad_duration")
        price = best_price(prices, p.key, w.duration_key, sector)
        if price is None:
            raise ValidationFailed(f"{p.key} has no price here yet", code="no_price")
        currencies.add(price.currency)
        options: dict[str, Any] = {}
        if p.kind == "tier":
            tiers += 1
        elif p.kind == "ribbon":
            ribbons += 1
        elif p.kind == "social":
            socials += 1
        else:
            flashes += 1
            if listing_price is None or listing_price <= 0:
                raise ValidationFailed("a flash deal needs a listing with a price", code="flash_needs_price")
            if w.flash_price is None or w.flash_price <= 0:
                raise ValidationFailed("enter the flash price", code="flash_price_required")
            ceiling = listing_price * (100 - flash_min_discount_pct) // 100
            if w.flash_price > ceiling:
                raise ValidationFailed(f"the flash price must be at least {flash_min_discount_pct}% lower",
                                       code="flash_price_too_high")
            options = {"price_amount": w.flash_price, "original_amount": listing_price, "currency": listing_currency}
        lines.append(Line(p.key, p.kind, p.level, w.duration_key, hours[w.duration_key], price.amount, options))
    if tiers > 1:
        raise ValidationFailed("choose one level", code="one_tier")
    if ribbons > max_ribbons:
        raise ValidationFailed(f"at most {max_ribbons} ribbons", code="too_many_ribbons")
    if flashes > 1:
        raise ValidationFailed("one flash deal at a time", code="one_flash")
    if socials > 1:
        raise ValidationFailed("choose one social media option", code="one_social")
    if len(currencies) != 1:
        raise ValidationFailed("prices are set in different currencies", code="mixed_currency")
    subtotal = sum(line.amount for line in lines)
    # Bundle: a level together with ribbons or a flash deal takes 10% off the add-ons.
    bundle = sum(line.amount for line in lines if line.kind != "tier") // 10 if tiers and len(lines) > 1 else 0
    # Launch offer: a percentage off the whole order. It replaces the bundle discount (the larger one wins)
    # unless the owner allows stacking.
    launch = subtotal * launch_pct // 100
    discount = min(subtotal, bundle + launch) if allow_stacking else max(bundle, launch)
    return Quote(lines=lines, currency=currencies.pop(), subtotal=subtotal, discount=discount, total=subtotal - discount)


def signature(active: list[tuple[str, Any]]) -> str:
    """Stable fingerprint of a listing's active boosts (id + end) to detect changes cheaply."""
    return ",".join(sorted(f"{bid}@{end}" for bid, end in active))
