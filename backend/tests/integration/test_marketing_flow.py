"""Advertising on PostgreSQL: catalogue, business-only orders, own artwork → live and rotating,
design-for-me → desk delivers → live, social package → delivered, the order conversation."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, ValidationFailed  # noqa: E402
from vendii.modules.adslots import service as adslots  # noqa: E402
from vendii.modules.marketing import service  # noqa: E402

USER, PERSON_USER, STAFF = (uuid.UUID(f"00000000-0000-7000-8000-0000000d000{i}") for i in (1, 2, 3))
ORG, BIZ, PERSON = (uuid.UUID(f"00000000-0000-7000-8000-0000000d001{i}") for i in (1, 2, 3))
ART, ART_M, DESK_ART = (uuid.UUID(f"00000000-0000-7000-8000-0000000d002{i}") for i in (1, 2, 3))
SETTINGS = Settings.model_construct(env="dev", public_web_url="https://vendii.test", s3_public_url="https://media.vendii.test")


def ctx(user: uuid.UUID, account: uuid.UUID, staff: tuple[str, ...] = ()) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en",
                                      staff_permissions=frozenset(staff)), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    sent: list[str] = []

    async def fake_notify(conn, *, account_id, kind, title_key, params=None, link=None, dedupe_window_s=0):
        sent.append(kind)

    async def fake_email(conn, settings, account_id, template, params, link_path=None):
        sent.append(f"email:{template}")
        return True

    import vendii.modules.notify.service as notify_service

    monkeypatch.setattr(notify_service, "notify", fake_notify)
    monkeypatch.setattr(notify_service, "email_account", fake_email)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run("UPDATE admin.settings SET value = '0' WHERE key = 'billing.vat_pct'")  # amounts below are net; VAT has its own tests
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{USER}', 'biz@m.test'), ('{PERSON_USER}', 'p@m.test'), ('{STAFF}', 'desk@m.test');
      INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'real_estate_agency', 'Acme Homes', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code) VALUES ('{BIZ}', 'organization', '{ORG}', 'Acme Homes', 'AL');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES ('{PERSON}', 'individual', '{PERSON_USER}', 'Pat', 'AL');
      INSERT INTO media.assets (id, kind, purpose, owner_account_id, uploaded_by, status, mime_type, bytes, storage_key, sha256) VALUES
        ('{ART}', 'image', 'ad_creative', '{BIZ}', '{USER}', 'ready', 'image/png', 1000, 'private/ad_creative/a/original', 'a'),
        ('{ART_M}', 'image', 'ad_creative', '{BIZ}', '{USER}', 'ready', 'image/png', 1000, 'private/ad_creative/m/original', 'm'),
        ('{DESK_ART}', 'image', 'ad_creative', '{PERSON}', '{STAFF}', 'ready', 'image/png', 1000, 'private/ad_creative/d/original', 'd');
      INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes) VALUES
        ('{ART}', 'full_1600', 'public/ad_creative/a/full_1600', 1600, 267, 900),
        ('{ART_M}', 'card_640', 'public/ad_creative/m/card_640', 640, 640, 300),
        ('{DESK_ART}', 'full_1600', 'public/ad_creative/d/full_1600', 1600, 267, 900);""")
    sess.sent = sent  # type: ignore[attr-defined]
    yield sess
    sess.rollback()
    sess.close()


def test_catalogue_has_slots_sizes_prices_and_packages(s) -> None:
    cat = run(service.catalog(ctx(USER, BIZ)))
    keys = [p["key"] for p in cat["placements"]]
    assert keys[0] == "home.after_homes" and "listing.below_details" in keys
    home = cat["placements"][0]
    assert home["sizes"]["desktop"] == {"w": 1200, "h": 200} and [p["days"] for p in home["plans"]] == [7, 14, 30]
    assert {x["key"] for x in cat["services"]} == {"banner_design", "social_one", "social_duo", "social_tiktok", "social_all"}
    allp = next(x for x in cat["services"] if x["key"] == "social_all")
    assert allp["channels"] == ["facebook", "instagram", "tiktok"] and allp["includes"]
    assert [(d["days"], d["price"]) for d in allp["durations"]] == [(7, 1800), (14, 3000), (30, 4900)]
    assert cat["launch"]["pct"] == 50 and home["plans"][2]["price"] == 4500
    assert cat["can_order"] is True
    assert run(service.catalog(ctx(PERSON_USER, PERSON)))["can_order"] is False


def test_only_businesses_can_order(s) -> None:
    with pytest.raises(Forbidden):
        run(service.create_order(SETTINGS, ctx(PERSON_USER, PERSON), {"kind": "service", "service_key": "social_one"}, "en"))


def test_own_artwork_goes_live_and_rotates_in_the_slot(s) -> None:
    with pytest.raises(ValidationFailed):  # no artwork and no design request
        run(service.create_order(SETTINGS, ctx(USER, BIZ), {"kind": "banner", "plan_key": "home.after_homes.7"}, "en"))
    o = run(service.create_order(SETTINGS, ctx(USER, BIZ), {
        "kind": "banner", "plan_key": "home.after_homes.7", "desktop_asset_id": ART, "mobile_asset_id": ART_M,
        "link_url": "https://acme.test", "headline": "New homes in Blloku", "brief": "Spring campaign"}, "en"))
    assert o["status"] == "pending_payment" and o["total"] == 750  # 15 € less the 50 % launch offer
    run(service.pay_test(SETTINGS, ctx(USER, BIZ), o["order_id"]))
    got = run(service.get_order(ctx(USER, BIZ), o["order_id"]))
    assert got["status"] == "live" and got["banner_id"] and "marketing_paid" in s.sent
    assert [m["author"] for m in got["messages"]] == ["customer", "system"]
    slots = run(adslots.slots(ctx(USER, BIZ), "home", None))
    banner = next(b for sl in slots if sl["key"] == "home.after_homes" for b in sl["banners"] if b["id"] == got["banner_id"])
    assert banner["kind"] == "creative" and banner["image_url"].endswith("/a/full_1600")
    assert banner["image_mobile_url"].endswith("/m/card_640") and banner["alt"] == "New homes in Blloku"


def test_design_for_me_then_the_desk_delivers(s) -> None:
    o = run(service.create_order(SETTINGS, ctx(USER, BIZ), {
        "kind": "banner", "plan_key": "search.top.14", "with_design": True, "brief": "Make it elegant, navy and gold",
        "link_url": "/u/acme"}, "en"))
    assert o["total"] == (2200 + 1500) // 2
    run(service.pay_test(SETTINGS, ctx(USER, BIZ), o["order_id"]))
    desk = ctx(STAFF, PERSON, ("ads.write",))
    got = run(service.desk_order(desk, o["order_id"]))
    assert got["status"] == "in_design" and got["due_at"] is not None
    run(service.staff_message(desk, o["order_id"], "Here is a first idea", None))
    assert run(service.get_order(ctx(USER, BIZ), o["order_id"]))["messages"][-1]["author"] == "staff"
    with pytest.raises(ValidationFailed):
        run(service.deliver(SETTINGS, desk, o["order_id"], {}))
    done = run(service.deliver(SETTINGS, desk, o["order_id"], {"desktop_asset_id": DESK_ART, "note": "Live now"}))
    assert done["status"] == "live" and done["banner_id"] and "email:marketing_banner_live" in s.sent
    with pytest.raises(Conflict):
        run(service.deliver(SETTINGS, desk, o["order_id"], {"desktop_asset_id": DESK_ART}))


def test_social_package_is_delivered_with_a_link(s) -> None:
    with pytest.raises(ValidationFailed):  # social packages need a duration
        run(service.create_order(SETTINGS, ctx(USER, BIZ), {"kind": "service", "service_key": "social_all"}, "en"))
    o = run(service.create_order(SETTINGS, ctx(USER, BIZ), {"kind": "service", "service_key": "social_all",
                                                            "service_days": 7, "brief": "Our new tower"}, "en"))
    assert o["total"] == 900
    run(service.pay_test(SETTINGS, ctx(USER, BIZ), o["order_id"]))
    desk = ctx(STAFF, PERSON, ("ads.write",))
    got = run(service.desk_order(desk, o["order_id"]))
    assert got["status"] == "in_progress" and got["service_days"] == 7 and got["ends_at"] is not None
    assert got["subtotal"] == 1800 and got["discount"] == 900
    done = run(service.deliver(SETTINGS, desk, o["order_id"], {"deliverable_url": "https://instagram.com/p/x"}))
    assert done["status"] == "delivered" and done["deliverable_url"] == "https://instagram.com/p/x"


def test_inquiry_opens_a_conversation_without_payment(s) -> None:
    o = run(service.create_order(SETTINGS, ctx(USER, BIZ), {"kind": "inquiry", "brief": "Can you shoot our office?"}, "en"))
    assert o["status"] == "open"
    rows = run(service.desk_orders(None))
    assert any(r["id"] == o["order_id"] and r["staff_unread"] == 1 for r in rows)
