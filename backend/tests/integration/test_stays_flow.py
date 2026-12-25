"""Stays end to end on PostgreSQL: a hotel's setup, room types, prices for dates, instant and requested bookings,
rooms counted per night, payment in test mode, cancellation refunds, check-in and check-out, no-shows, reviews,
seasonal prices and blocks, the clock, the payments ledger, and the search by dates and guests."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pydantic
import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import db  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402
from vendii.modules.payouts import service as payouts  # noqa: E402
from vendii.modules.stays import service as st  # noqa: E402

SETTINGS = Settings.model_construct(env="dev")
ORG = uuid.UUID("00000000-0000-7000-8000-0000000d0001")
CO = uuid.UUID("00000000-0000-7000-8000-0000000d0011")          # the hotel company's account
OWNER = uuid.UUID("00000000-0000-7000-8000-0000000d0002")
GUEST, GUEST_ACC = uuid.UUID("00000000-0000-7000-8000-0000000d0004"), uuid.UUID("00000000-0000-7000-8000-0000000d0014")
OTHER, OTHER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000d0005"), uuid.UUID("00000000-0000-7000-8000-0000000d0015")
HOTEL = uuid.UUID("00000000-0000-7000-8000-0000000d0101")
FLAT = uuid.UUID("00000000-0000-7000-8000-0000000d0102")         # an apartment for daily rent
TZ = ZoneInfo("Europe/Tirane")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


HOST, BUYER, OTHER_CTX = ctx(OWNER, CO), ctx(GUEST, GUEST_ACC), ctx(OTHER, OTHER_ACC)


def run(coro):
    return asyncio.run(coro)


def day(n: int) -> date:
    return datetime.now(TZ).date() + timedelta(days=n)


def at(d: date, t: time = time(14, 0)) -> datetime:
    return datetime.combine(d, t, tzinfo=TZ).astimezone(UTC)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    async def mail(conn, settings, account_id, template, params, link_path=None, **k):
        return True

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "email_account", mail)
    monkeypatch.setattr(st, "_card_open", lambda settings, ctx: asyncio.sleep(0, True))
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{OWNER}', 'o@st.test'), ('{GUEST}', 'g@st.test'), ('{OTHER}', 'x@st.test');
      INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'hospitality', 'Hotel Blloku shpk', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code, handle)
        VALUES ('{CO}', 'organization', '{ORG}', 'Hotel Blloku', 'AL', 'hotel_blloku');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{GUEST_ACC}', 'individual', '{GUEST}', 'Arta', 'AL'), ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES ('{ORG}', '{OWNER}', 'owner');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories
         WHERE path IN ('real_estate.hospitality', 'real_estate.residential.apartments') ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_period, location_id, status, published_at, attributes)
      SELECT x.id, '{CO}', '{OWNER}', 'agency', 'real_estate', c.id, 'rent_short', 9999, 'AL', x.title, 'Nice', 'en',
             8000, 'EUR', 8000, 'night', l.id, 'active', now(), x.attrs::jsonb
        FROM (VALUES ('{HOTEL}'::uuid, 'Hotel Blloku', 'real_estate.hospitality', '{{}}'),
                     ('{FLAT}'::uuid, 'Sea flat', 'real_estate.residential.apartments', '{{"amenities": ["wifi", "kitchen"]}}'))
             AS x(id, title, cat, attrs)
        JOIN catalog.categories c ON c.path = x.cat::ltree, geo.locations l WHERE l.path = 'al.tirana.tirana.blloku';""")
    yield sess
    sess.rollback()
    sess.close()


def hotel(**kw) -> st.PropertyIn:
    base = {"property_type": "hotel", "stars": 4, "instant_book": True, "payment_methods": ["card", "cash"],
            "cancellation": "moderate", "city_tax": 100, "amenities": ["wifi", "pool", "breakfast_available"],
            "languages": ["en", "sq"]}
    return st.PropertyIn(**{**base, **kw})


DOUBLE = {"name": "Double room", "kind": "room", "inventory": 2, "max_adults": 2, "max_children": 1,
          "base_price": 8000, "weekend_price": 10000, "nonref_discount_pct": 10, "breakfast": "optional",
          "breakfast_price": 700, "amenities": ["private_bathroom", "tv"], "beds": [{"type": "double"}]}
DORM = {"name": "Bed in a 6-bed dorm", "kind": "dorm_bed", "inventory": 6, "base_price": 2000}


def setup(**kw) -> dict:
    run(st.put_property(HOST, HOTEL, hotel(**kw)))
    run(st.add_room(HOST, HOTEL, st.RoomIn(**DOUBLE)))
    out = run(st.add_room(HOST, HOTEL, st.RoomIn(**DORM)))
    return {r["name"]: r for r in out["rooms"]}


def stay(room, ci: date, co: date, **kw) -> st.BookIn:
    return st.BookIn(**{"room_type_id": room["id"], "check_in": ci, "check_out": co, "adults": 2,
                        "payment_method": "cash", **kw})


def test_setup_defaults_and_rules(s) -> None:
    flat = run(st.get_setup(HOST, FLAT))
    assert flat["property"]["property_type"] == "apartment" and not flat["property"]["custom"]
    assert flat["property"]["amenities"] == ["kitchen", "wifi"]          # a home's facilities carry over
    rooms = setup()
    assert set(rooms) == {"Double room", "Bed in a 6-bed dorm"}
    assert rooms["Bed in a 6-bed dorm"]["max_adults"] == 1               # a dorm bed is one guest
    with pytest.raises(Forbidden):
        run(st.get_setup(BUYER, HOTEL))
    with pytest.raises(pydantic.ValidationError):
        st.RoomIn(**{**DOUBLE, "breakfast_price": None})
    with pytest.raises(pydantic.ValidationError):
        st.PropertyIn(amenities=["teleporter"])
    page = run(st.property_page(SETTINGS, BUYER, HOTEL))
    assert page["policies"]["stars"] == 4 and page["policies"]["check_in_from"] == "14:00"
    assert {r["name"]: r["from_price"] for r in page["rooms"]} == {"Double room": 8000, "Bed in a 6-bed dorm": 2000}
    assert page["full_nights"] == []


def test_instant_cash_booking_counts_rooms_per_night(s) -> None:
    rooms = setup()
    dbl = rooms["Double room"]
    ci, co = day(10), day(12)
    priced = run(st.property_page(SETTINGS, BUYER, HOTEL, check_in=ci, check_out=co, adults=4, rooms=2))
    offer = next(r for r in priced["rooms"] if r["name"] == "Double room")
    assert offer["available"] == 2 and [o["rate_plan"] for o in offer["offers"]] == ["standard", "non_refundable"]
    r = run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, ci, co, adults=4, rooms=2, guest_name="Arta Hoxha")))
    assert r["status"] == "confirmed" and r["rooms"] == 2 and r["pay_at_property"] == 4 * 2 * 100
    sold = run(st.property_page(SETTINGS, OTHER_CTX, HOTEL, check_in=ci, check_out=co))
    assert next(x for x in sold["rooms"] if x["name"] == "Double room")["reason"] == "sold_out"
    with pytest.raises(Conflict) as e:
        run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, day(11), day(13))))
    assert e.value.code == "not_available"
    # The night after is free again.
    assert run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, co, day(14))))["status"] == "confirmed"
    cal = run(st.calendar(HOST, HOTEL, ci, day(14)))
    row = next(x for x in cal["rooms"] if x["room"]["name"] == "Double room")
    assert [d["booked"] for d in row["days"]] == [2, 2, 1, 1]
    entry = next(p for p in run(payouts.mine(HOST))["items"] if str(p["source_id"]) == str(r["id"]))
    assert (entry["source"], entry["method"], entry["status"]) == ("stay", "cash", "pending")
    assert entry["platform_fee"] == round(r["total"] * 0.12)
    with pytest.raises(ValidationFailed) as own:
        run(st.book(SETTINGS, HOST, HOTEL, stay(dbl, day(20), day(22))))
    assert own.value.code == "own_listing"


def test_card_payment_and_refunds(s) -> None:
    dbl = setup()["Double room"]
    r = run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, day(20), day(22), payment_method="card")))
    assert r["status"] == "awaiting_payment" and "pay" in r["actions"]
    paid = run(st.pay_test(SETTINGS, BUYER, r["id"]))
    assert paid["status"] == "confirmed" and paid["payment"]["status"] == "paid" and paid["payment"]["test"]
    assert paid["refund_if_cancelled"] == paid["total"]                  # moderate, 20 days ahead
    out = run(st.cancel(BUYER, r["id"], "plans changed"))
    assert out["status"] == "cancelled" and out["payment"]["refund"] == paid["total"]
    entry = next(p for p in run(payouts.mine(HOST))["items"] if str(p["source_id"]) == str(r["id"]))
    assert entry["status"] == "cancelled" and entry["net"] == 0
    # The non-refundable rate keeps everything when the guest cancels.
    nr = run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, day(20), day(22), payment_method="card", rate_plan="non_refundable")))
    run(st.pay_test(SETTINGS, BUYER, nr["id"]))
    gone = run(st.cancel(BUYER, nr["id"], None))
    assert gone["payment"]["refund"] == 0
    kept = next(p for p in run(payouts.mine(HOST))["items"] if str(p["source_id"]) == str(nr["id"]))
    assert kept["status"] == "due" and kept["net"] > 0 and kept["due_on"] is not None


def test_requests_accept_decline_and_the_clock(s) -> None:
    dbl = setup(instant_book=False)["Double room"]
    a = run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, day(8), day(10), payment_method="card")))
    assert a["status"] == "requested" and a["respond_by"] is not None
    b = run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, day(8), day(10), rooms=2, adults=2)))
    assert {"accept", "decline"} <= set(run(st.get(HOST, a["id"]))["actions"])
    acc = run(st.accept(SETTINGS, HOST, a["id"]))
    assert acc["status"] == "awaiting_payment"
    # One of the two doubles is held, so the request for both is declined at once.
    assert run(st.get(OTHER_CTX, b["id"]))["status"] == "declined"
    c = run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, day(15), day(17))))
    run(st.decline(HOST, c["id"], "Closed for a wedding"))
    assert run(st.get(OTHER_CTX, c["id"]))["status"] == "declined"

    async def tick(when):
        async with db.transaction(HOST) as conn:
            return await st.tick(conn, now=when)

    run(tick(datetime.now(UTC) + timedelta(days=2)))          # the day to pay ran out
    assert run(st.get(BUYER, a["id"]))["status"] == "expired"
    late = run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, day(30), day(32))))
    run(tick(datetime.now(UTC) + timedelta(hours=25)))         # nobody answered
    assert run(st.get(OTHER_CTX, late["id"]))["status"] == "expired"


def test_stay_runs_reviews_and_no_show(s) -> None:
    dbl = setup()["Double room"]
    ci, co = day(3), day(5)
    r = run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, ci, co)))
    with pytest.raises(Conflict):
        run(st.check_in(HOST, r["id"], now=datetime.now(UTC)))       # too early
    assert run(st.check_in(HOST, r["id"], now=at(ci)))["status"] == "checked_in"
    done = run(st.check_out(HOST, r["id"], now=at(co, time(10))))
    assert done["status"] == "completed" and "review" in done["actions"]
    owed = next(p for p in run(payouts.mine(HOST))["items"] if str(p["source_id"]) == str(r["id"]))
    assert owed["status"] == "owed" and owed["net"] == -owed["platform_fee"]
    with pytest.raises(pydantic.ValidationError):
        st.ReviewIn(overall=5, scores={"cleanliness": 9})
    run(st.review(BUYER, r["id"], st.ReviewIn(overall=5, scores={"cleanliness": 5, "staff": 4, "value": 4}, body="Lovely")))
    run(st.review(HOST, r["id"], st.ReviewIn(overall=5, body="Great guest")))
    with pytest.raises(Conflict):
        run(st.review(BUYER, r["id"], st.ReviewIn(overall=4)))
    page = run(st.property_page(SETTINGS, OTHER_CTX, HOTEL))
    assert page["reviews"]["count"] == 1 and page["reviews"]["score"] == 10.0
    assert page["reviews"]["scores"] == {"cleanliness": 10.0, "staff": 8.0, "value": 8.0}

    ns = run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, day(6), day(7), payment_method="card")))
    run(st.pay_test(SETTINGS, OTHER_CTX, ns["id"]))
    with pytest.raises(Conflict):
        run(st.no_show(HOST, ns["id"], now=datetime.now(UTC)))
    gone = run(st.no_show(HOST, ns["id"], now=at(day(6), time(23))))
    assert gone["status"] == "no_show"
    kept = next(p for p in run(payouts.mine(HOST))["items"] if str(p["source_id"]) == str(ns["id"]))
    assert kept["status"] == "due" and kept["gross"] == ns["total"]


def test_seasonal_prices_blocks_and_room_changes(s) -> None:
    dbl = setup()["Double room"]
    ci = day(40)
    while ci.weekday() != 0:      # a Monday, so no weekend price gets in the way
        ci += timedelta(days=1)
    run(st.set_rates(HOST, HOTEL, st.RateIn(room_type_id=dbl["id"], start=ci, end=ci + timedelta(days=1), price=15000)))
    q = run(st.make_quote(BUYER, HOTEL, st.StayIn(room_type_id=dbl["id"], check_in=ci, check_out=ci + timedelta(days=2))))
    assert [n["price"] for n in q["quote"]["nightly"]] == [15000, 8000]
    run(st.set_rates(HOST, HOTEL, st.RateIn(room_type_id=dbl["id"], start=ci + timedelta(days=1),
                                            end=ci + timedelta(days=2), closed=True)))
    with pytest.raises(ValidationFailed) as e:
        run(st.make_quote(BUYER, HOTEL, st.StayIn(room_type_id=dbl["id"], check_in=ci, check_out=ci + timedelta(days=2))))
    assert e.value.code == "closed"
    run(st.set_rates(HOST, HOTEL, st.RateIn(room_type_id=dbl["id"], start=ci, end=ci + timedelta(days=2))))  # clear
    q = run(st.make_quote(BUYER, HOTEL, st.StayIn(room_type_id=dbl["id"], check_in=ci, check_out=ci + timedelta(days=2))))
    assert [n["price"] for n in q["quote"]["nightly"]] == [8000, 8000]

    cal = run(st.add_block(HOST, HOTEL, st.BlockIn(room_type_id=dbl["id"], start=ci, end=ci + timedelta(days=2), rooms=1)))
    assert next(x for x in cal["rooms"] if x["room"]["name"] == "Double room")["days"][0]["free"] == 1
    run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, ci, ci + timedelta(days=2))))
    with pytest.raises(Conflict):       # one double booked, the other blocked
        run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, ci, ci + timedelta(days=2))))
    run(st.remove_block(HOST, HOTEL, cal["blocks"][0]["id"]))
    run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, ci, ci + timedelta(days=2))))
    with pytest.raises(Conflict) as used:   # both doubles are booked on those nights
        run(st.update_room(HOST, HOTEL, dbl["id"], st.RoomIn(**{**DOUBLE, "inventory": 1})))
    assert used.value.code == "rooms_in_use"
    with pytest.raises(Conflict):
        run(st.delete_room(HOST, HOTEL, dbl["id"]))           # it has upcoming stays
    with pytest.raises(Conflict):                             # rooms that are booked can't be blocked
        run(st.add_block(HOST, HOTEL, st.BlockIn(room_type_id=dbl["id"], start=ci, end=ci + timedelta(days=1))))


def test_search_by_dates_and_guests(s) -> None:
    setup()
    s.run(f"""
      INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type,
        location_path, price_eur_minor, price_period, status, tsv, search_text, locales, card, group_lead)
      VALUES ('{HOTEL}', 'AL', 'real_estate', 'real_estate.hospitality', 'rent_short', 'al.tirana.tirana.blloku', 8000,
              'night', 'active', ''::tsvector, '', '{{en}}', '{{"title": "Hotel Blloku", "map": {{"lat": 41.32, "lng": 19.82}}}}', true)
      ON CONFLICT (listing_id) DO UPDATE SET status = 'active'""")
    ci = day(50)
    while ci.weekday() != 0:
        ci += timedelta(days=1)
    co = ci + timedelta(days=2)
    one = run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=1, location="al.tirana"))
    assert [x["id"] for x in one["items"]] == [HOTEL]
    assert one["items"][0]["stay"]["room"]["name"] == "Bed in a 6-bed dorm" and one["items"][0]["stay"]["total"] == 4000
    two = run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=2))
    # Two adults: the cheapest fit is the double at its non-refundable rate (16000 less 10 %).
    assert two["items"][0]["stay"]["room"]["name"] == "Double room" and two["items"][0]["stay"]["total"] == 14400
    flex = run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=2,
                         filters=st.SearchFilters(free_cancellation=True)))
    assert flex["items"][0]["stay"]["total"] == 16000 and flex["items"][0]["stay"]["free_until"]
    assert run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=2, location="al.durres"))["items"] == []
    assert run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=2,
                         filters=st.SearchFilters(types=["hostel"])))["items"] == []
    assert run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=2,
                         filters=st.SearchFilters(stars=[4], price_max=15000)))["total"] == 1
    assert run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=3))["items"] == []   # no room for 3
    run(st.put_property(HOST, HOTEL, hotel(enabled=False)))
    with pytest.raises(NotAvailable):      # a paused place takes no bookings
        run(st.property_page(SETTINGS, BUYER, HOTEL))
    assert run(st.search(SETTINGS, BUYER, check_in=ci, check_out=co, adults=2))["items"] == []
    with pytest.raises(NotFound):
        run(st.get(OTHER_CTX, uuid.uuid4()))


def test_calendar_feed_shows_full_nights_only(s) -> None:
    rooms = setup()
    dbl = rooms["Double room"]
    out = run(st.rotate_room_ical(HOST, HOTEL, dbl["id"]))
    token = next(r for r in out["rooms"] if r["id"] == dbl["id"])["ical_token"]
    assert token and len(token) >= 24
    with pytest.raises(Forbidden):
        run(st.rotate_room_ical(OTHER_CTX, HOTEL, dbl["id"]))
    # One of the two doubles taken: still bookable, so the feed shows nothing for those nights.
    run(st.book(SETTINGS, BUYER, HOTEL, stay(dbl, day(10), day(12), guest_name="Arta Hoxha")))
    assert "BEGIN:VEVENT" not in run(st.room_ical(token))
    # Both taken on the 10th and 11th: one stretch, with no guest name in it.
    run(st.book(SETTINGS, OTHER_CTX, HOTEL, stay(dbl, day(10), day(12))))
    ics = run(st.room_ical(token))
    assert ics.count("BEGIN:VEVENT") == 1 and f"DTSTART;VALUE=DATE:{day(10):%Y%m%d}" in ics
    assert f"DTEND;VALUE=DATE:{day(12):%Y%m%d}" in ics and "Arta" not in ics
    # A new address stops the old one; turning it off stops both.
    fresh = next(r for r in run(st.rotate_room_ical(HOST, HOTEL, dbl["id"]))["rooms"] if r["id"] == dbl["id"])["ical_token"]
    with pytest.raises(NotFound):
        run(st.room_ical(token))
    run(st.rotate_room_ical(HOST, HOTEL, dbl["id"], off=True))
    with pytest.raises(NotFound):
        run(st.room_ical(fresh))
