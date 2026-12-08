"""Promotion pricing rules, Stripe signatures, weighted ad rotation (pure)."""

from __future__ import annotations

import hashlib
import hmac
import random

import pytest

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.core.errors import ValidationFailed  # noqa: E402
from vendii.modules.adslots.service import pick_weighted  # noqa: E402
from vendii.modules.promotions import payments  # noqa: E402
from vendii.modules.promotions.pricing import Price, Product, Wanted, best_price, quote  # noqa: E402

PRODUCTS = {
    "featured": Product("featured", "tier", 1, ()),
    "halo": Product("halo", "tier", 4, ()),
    "urgent_sale": Product("urgent_sale", "ribbon", None, ()),
    "new_price": Product("new_price", "ribbon", None, ()),
    "installments": Product("installments", "ribbon", None, ()),
    "flash_deal": Product("flash_deal", "flash", None, ("1d", "3d", "7d")),
    "social_duo": Product("social_duo", "social", None, ("3d", "7d", "14d", "30d")),
    "social_all": Product("social_all", "social", None, ("3d", "7d", "14d", "30d")),
}
HOURS = {"1d": 24, "3d": 72, "7d": 168, "14d": 336, "30d": 720}
PRICES = [Price(k, d, None, a, "EUR") for k, d, a in [
    ("featured", "7d", 900), ("halo", "7d", 6900), ("halo", "30d", 19900), ("urgent_sale", "7d", 400),
    ("new_price", "7d", 400), ("installments", "7d", 400), ("flash_deal", "3d", 700), ("social_duo", "7d", 1200),
    ("social_all", "7d", 1800)]]
PRICES.append(Price("featured", "7d", "vehicles", 700, "EUR"))


def q(*wanted: Wanted, listing_price: int | None = 100_000_00) -> object:
    return quote(list(wanted), products=PRODUCTS, prices=PRICES, hours=HOURS, sector="real_estate",
                 listing_price=listing_price, listing_currency="EUR")


def test_sector_price_beats_country_price() -> None:
    assert best_price(PRICES, "featured", "7d", "vehicles").amount == 700  # type: ignore[union-attr]
    assert best_price(PRICES, "featured", "7d", "real_estate").amount == 900  # type: ignore[union-attr]


def test_bundle_takes_ten_percent_off_add_ons() -> None:
    r = q(Wanted("halo", "7d"), Wanted("urgent_sale", "7d"), Wanted("flash_deal", "3d", 90_000_00))
    assert r.subtotal == 6900 + 400 + 700  # type: ignore[attr-defined]
    assert r.discount == (400 + 700) // 10  # type: ignore[attr-defined]
    assert r.total == r.subtotal - r.discount  # type: ignore[attr-defined]
    flash = next(ln for ln in r.lines if ln.kind == "flash")  # type: ignore[attr-defined]
    assert flash.options == {"price_amount": 90_000_00, "original_amount": 100_000_00, "currency": "EUR"}
    solo = q(Wanted("urgent_sale", "7d"))
    assert solo.discount == 0  # type: ignore[attr-defined]


def test_launch_discount_replaces_the_bundle_unless_stacking_is_on() -> None:
    wanted = [Wanted("halo", "7d"), Wanted("urgent_sale", "7d"), Wanted("social_duo", "7d")]
    kw = dict(products=PRODUCTS, prices=PRICES, hours=HOURS, sector="real_estate", listing_price=100_000_00, listing_currency="EUR")
    base = quote(wanted, **kw)  # type: ignore[arg-type]
    assert base.discount == (400 + 1200) // 10
    launch = quote(wanted, launch_pct=50, **kw)  # type: ignore[arg-type]
    assert launch.subtotal == 6900 + 400 + 1200 and launch.discount == launch.subtotal // 2  # larger one wins
    stacked = quote(wanted, launch_pct=50, allow_stacking=True, **kw)  # type: ignore[arg-type]
    assert stacked.discount == launch.subtotal // 2 + (400 + 1200) // 10
    social = next(ln for ln in launch.lines if ln.product_key == "social_duo")
    assert social.kind == "social" and social.hours == 168


@pytest.mark.parametrize(("wanted", "code"), [
    ((Wanted("social_duo", "7d"), Wanted("social_all", "7d")), "one_social"),
    ((Wanted("featured", "7d"), Wanted("halo", "7d")), "one_tier"),
    ((Wanted("urgent_sale", "7d"), Wanted("new_price", "7d"), Wanted("installments", "7d")), "too_many_ribbons"),
    ((Wanted("flash_deal", "7d", 90_000_00),), "no_price"),
    ((Wanted("flash_deal", "14d", 90_000_00),), "bad_duration"),
    ((Wanted("flash_deal", "3d", 99_000_00),), "flash_price_too_high"),
    ((Wanted("flash_deal", "3d"),), "flash_price_required"),
    ((Wanted("featured", "7d"), Wanted("featured", "7d")), "duplicate_product"),
    ((Wanted("nope", "7d"),), "unknown_product"),
    ((), "empty_order"),
])
def test_rules(wanted: tuple[Wanted, ...], code: str) -> None:
    with pytest.raises(ValidationFailed) as e:
        q(*wanted)
    assert e.value.code == code


def test_flash_needs_a_priced_listing() -> None:
    with pytest.raises(ValidationFailed) as e:
        q(Wanted("flash_deal", "3d", 1000), listing_price=None)
    assert e.value.code == "flash_needs_price"


def test_stripe_signature() -> None:
    body, secret, ts = b'{"type":"checkout.session.completed"}', "whsec_test", 1_800_000_000
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    payments.verify_stripe_signature(body, f"t={ts},v1={sig}", secret, now=ts + 10)
    for header, now in ((f"t={ts},v1={sig}", ts + 1000), (f"t={ts},v1=deadbeef", ts), ("v1=x", ts)):
        with pytest.raises(ValidationFailed):
            payments.verify_stripe_signature(body, header, secret, now=now)


def test_weighted_rotation_prefers_heavier_banners() -> None:
    rows = [{"id": "a", "weight": 90}, {"id": "b", "weight": 10}]
    rnd = random.Random(1)
    counts = {"a": 0, "b": 0}
    for _ in range(2000):
        counts[pick_weighted(rows, 1, rnd)[0]["id"]] += 1
    assert counts["a"] > counts["b"] * 5
    assert {r["id"] for r in pick_weighted(rows, 5, rnd)} == {"a", "b"}
