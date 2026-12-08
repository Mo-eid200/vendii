"""Owner dashboard → Pricing on PostgreSQL: one screen to read every price and discount, one save that
changes only what differs and leaves an audit entry."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Forbidden, ValidationFailed  # noqa: E402
from vendii.modules.admin import pricing  # noqa: E402

OWNER = uuid.UUID("00000000-0000-7000-8000-0000000b0001")


def ctx(perms: tuple[str, ...]) -> RequestContext:
    return RequestContext(actor=Actor(kind="staff", user_id=OWNER, account_id=None, locale="en", staff_permissions=frozenset(perms)),
                          trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"INSERT INTO identity.users (id, email) VALUES ('{OWNER}', 'owner@vendii.test');")
    yield sess
    sess.rollback()
    sess.close()


def test_snapshot_has_every_price_and_the_discounts(s) -> None:
    snap = run(pricing.get_pricing(ctx(("ads.read",))))
    kinds = [g["kind"] for g in snap["promotions"]["groups"]]
    assert kinds == ["tier", "flash", "ribbon", "social"]
    tier = {i["key"]: i for i in snap["promotions"]["groups"][0]["items"]}
    assert tier["premium"]["prices"]["7d"] == 600 and tier["halo"]["prices"]["30d"] == 4900
    flash = snap["promotions"]["groups"][1]["items"][0]
    assert set(flash["prices"]) == {"1d", "3d", "7d"}
    assert snap["banners"][0]["placement_key"] == "home.after_homes" and [p["price"] for p in snap["banners"][0]["plans"]] == [1500, 2700, 4500]
    assert snap["design"]["price"] == 1500 and {p["key"] for p in snap["social_packages"]} == {"social_one", "social_duo", "social_tiktok", "social_all"}
    assert snap["discounts"]["promotions"]["pct"] == 50 and snap["discounts"]["promotions"]["running"] is True


def test_save_changes_only_what_differs_and_audits_it(s) -> None:
    out = run(pricing.save_pricing(pricing.PricingIn(
        promotion_prices=[pricing.PromoPrice(product_key="premium", duration_key="7d", amount=700),
                          pricing.PromoPrice(product_key="top", duration_key="7d", amount=900)],   # unchanged
        banner_plans=[pricing.PlanPrice(key="search.top.7", price=1100)],
        design_price=1900,
        service_prices=[pricing.ServicePrice(service_key="social_all", days=30, price=4500)],
        discounts=pricing.Discounts(promotions=pricing.Discount(pct=30, until=datetime(2027, 3, 1, tzinfo=UTC)),
                                    allow_stacking=True),
    ), ctx(("ads.write",))))
    assert out["saved"] == 7
    tier = {i["key"]: i for i in out["promotions"]["groups"][0]["items"]}
    assert tier["premium"]["prices"]["7d"] == 700
    assert out["discounts"]["promotions"]["pct"] == 30 and out["discounts"]["promotions"]["until"].startswith("2027-03-01")
    assert out["discounts"]["allow_stacking"] is True and out["design"]["price"] == 1900
    assert out["history"][0]["who"] == "owner@vendii.test" and len(out["history"][0]["changes"]) == 7


def test_off_switch_and_guards(s) -> None:
    out = run(pricing.save_pricing(pricing.PricingIn(discounts=pricing.Discounts(marketing=pricing.Discount(pct=0))),
                                   ctx(("ads.write",))))
    assert out["discounts"]["marketing"]["running"] is False
    with pytest.raises(ValidationFailed):  # flash deals are not sold for a month
        run(pricing.save_pricing(pricing.PricingIn(promotion_prices=[pricing.PromoPrice(product_key="flash_deal", duration_key="30d", amount=100)]),
                                 ctx(("ads.write",))))
    with pytest.raises(Forbidden):
        run(pricing.save_pricing(pricing.PricingIn(), ctx(("ads.read",))))
