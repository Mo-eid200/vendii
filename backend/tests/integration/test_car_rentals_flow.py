"""Car rentals end to end on PostgreSQL: terms, quotes, instant and requested bookings, fleets, payment in test
mode, cancellation refunds, pick-up and return with late fees and extra km, problems, reviews, the clock, search."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import db  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.carrental import service as cr  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

SETTINGS = Settings.model_construct(env="dev")
ORG = uuid.UUID("00000000-0000-7000-8000-0000000c0001")
CO = uuid.UUID("00000000-0000-7000-8000-0000000c0011")         # the rental company's account
OWNER = uuid.UUID("00000000-0000-7000-8000-0000000c0002")      # its owner
DRIVER = uuid.UUID("00000000-0000-7000-8000-0000000c0003")     # a driver in its team
RENTER, RENTER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000c0004"), uuid.UUID("00000000-0000-7000-8000-0000000c0014")
OTHER, OTHER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000c0005"), uuid.UUID("00000000-0000-7000-8000-0000000c0015")
DRIVER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000c0013")
CAR = uuid.UUID("00000000-0000-7000-8000-0000000c0101")
PHOTO = uuid.UUID("00000000-0000-7000-8000-0000000c0201")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


HOST, BUYER, OTHER_CTX = ctx(OWNER, CO), ctx(RENTER, RENTER_ACC), ctx(OTHER, OTHER_ACC)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    async def mail(conn, settings, account_id, template, params, link_path=None, **k):
        return True

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    monkeypatch.setattr(notify_service, "email_account", mail)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{OWNER}', 'o@cr.test'), ('{DRIVER}', 'd@cr.test'),
        ('{RENTER}', 'r@cr.test'), ('{OTHER}', 'x@cr.test');
      INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{ORG}', 'car_rental', 'Rent Tirana shpk', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code, handle)
        VALUES ('{CO}', 'organization', '{ORG}', 'Rent Tirana', 'AL', 'rent_tirana');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{RENTER_ACC}', 'individual', '{RENTER}', 'Arta', 'AL'), ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other', 'AL'),
        ('{DRIVER_ACC}', 'individual', '{DRIVER}', 'Dritan Driver', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
        ('{ORG}', '{OWNER}', 'owner'), ('{ORG}', '{DRIVER}', 'member');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'vehicles.cars' ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_period, location_id, status, published_at, attributes)
      SELECT '{CAR}', '{CO}', '{OWNER}', 'dealer', 'vehicles', c.id, 'rent_short', 9999, 'AL', 'VW Golf 8 2022',
        'Clean car', 'en', 4000, 'EUR', 4000, 'day', l.id, 'active', now(), '{{"make": "volkswagen"}}'
      FROM catalog.categories c, geo.locations l WHERE c.path = 'vehicles.cars' AND l.path = 'al.tirana.tirana.blloku';
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256, status)
      VALUES ('{PHOTO}', '{CO}', '{OWNER}', 'image', 'listing', 'private/listing/{PHOTO}/x/original', 'image/jpeg', 10,
              repeat('a', 64), 'ready');""")
    yield sess
    sess.rollback()
    sess.close()


def terms(**kw) -> cr.TermsIn:
    base = {"fleet_size": 1, "driver_mode": "optional", "driver_price_day": 3000, "delivery_fee": 1500,
            "one_way_fee": 5000, "weekly_discount_pct": 10, "km_per_day": 200, "extra_km_fee": 20,
            "late_fee_hour": 1000, "deposit_amount": 30000, "cancellation": "moderate", "instant_book": True,
            "payment_methods": ["cash", "card"], "notice_hours": 2,
            "extras": [{"key": "child_seat", "name": "Child seat", "price": 500, "per": "day"}],
            "points": [{"name": "Tirana airport", "address": "Rinas"}, {"name": "Durrës port", "dropoff": True}]}
    base.update(kw)
    return cr.TermsIn(**base)


def when(days_ahead: float, length_h: float) -> tuple[datetime, datetime]:
    start = (datetime.now(UTC) + timedelta(days=days_ahead)).replace(minute=0, second=0, microsecond=0)
    return start, start + timedelta(hours=length_h)


def booking(start: datetime, end: datetime, **kw) -> cr.BookIn:
    base = {"start": start, "end": end, "driver_age": 30, "license_years": 5, "payment_method": "cash"}
    base.update(kw)
    return cr.BookIn(**base)


def points() -> dict[str, uuid.UUID]:
    out = run(cr.get_terms(HOST, CAR))
    return {p["name"]: p["id"] for p in out["points"]}


def test_terms_quote_and_instant_cash_booking(s) -> None:
    with pytest.raises(Forbidden):
        run(cr.put_terms(BUYER, CAR, terms()))
    saved = run(cr.put_terms(HOST, CAR, terms()))
    assert saved["instant_book"] and len(saved["points"]) == 2
    pts = points()
    start, end = when(3, 72)
    q = run(cr.make_quote(SETTINGS, BUYER, CAR, cr.QuoteIn(start=start, end=end, with_driver=True,
                                                            pickup_point_id=pts["Tirana airport"],
                                                            dropoff_point_id=pts["Durrës port"], extras=["child_seat"])))
    assert q["available"] and q["days"] == 3 and q["one_way_trip"] and q["one_way"] == 5000
    assert q["total"] == 12000 + 9000 + 5000 + 1500 and q["points"] == 0

    # An airport point with its own fee: charged at pick-up and again at return when the car comes back there.
    run(cr.put_terms(HOST, CAR, terms(points=[{"name": "Tirana airport", "address": "Rinas", "kind": "airport", "fee": 1500},
                                              {"name": "Durrës port", "kind": "port"}])))
    assert points() == pts   # same points, same ids
    both = run(cr.make_quote(SETTINGS, BUYER, CAR, cr.QuoteIn(start=start, end=end, pickup_point_id=pts["Tirana airport"])))
    assert both["points"] == 3000 and both["total"] == 12000 + 3000 and not both["one_way_trip"]
    away = run(cr.make_quote(SETTINGS, BUYER, CAR, cr.QuoteIn(start=start, end=end, pickup_point_id=pts["Durrës port"],
                                                               dropoff_point_id=pts["Tirana airport"])))
    assert away["points"] == 1500 and away["one_way"] == 5000
    info = run(cr.public_info(SETTINGS, BUYER, CAR))
    assert {p["name"]: (p["kind"], p["fee"]) for p in info["points"]}["Tirana airport"] == ("airport", 1500)
    run(cr.put_terms(HOST, CAR, terms()))   # back to free points for the booking below

    with pytest.raises(ValidationFailed) as young:
        run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, driver_age=19, pickup_point_id=pts["Tirana airport"])))
    assert young.value.code == "driver_too_young"
    with pytest.raises(ValidationFailed) as where:
        run(cr.book(SETTINGS, BUYER, CAR, booking(start, end)))
    assert where.value.code == "pickup_required"
    with pytest.raises(ValidationFailed) as own:
        run(cr.book(SETTINGS, HOST, CAR, booking(start, end, pickup_point_id=pts["Tirana airport"])))
    assert own.value.code == "own_listing"

    out = run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, pickup_point_id=pts["Tirana airport"])))
    assert out["status"] == "confirmed" and out["unit"] == 1 and out["total"] == 12000
    assert "cancel" in out["actions"]
    # One car: the same time is gone for anyone else, an overlapping time too.
    with pytest.raises(Conflict) as gone:
        run(cr.book(SETTINGS, OTHER_CTX, CAR, booking(start + timedelta(hours=5), end + timedelta(hours=5),
                                                      pickup_point_id=pts["Tirana airport"])))
    assert gone.value.code == "not_available"
    info = run(cr.public_info(SETTINGS, OTHER_CTX, CAR))
    assert info["busy"][0]["start"] == start and info["payment"]["card"] is True
    # A second car in the fleet frees the time again.
    run(cr.put_terms(HOST, CAR, terms(fleet_size=2)))
    second = run(cr.book(SETTINGS, OTHER_CTX, CAR, booking(start, end, pickup_point_id=points()["Tirana airport"])))
    assert second["unit"] == 2
    with pytest.raises(Conflict) as shrink:
        run(cr.put_terms(HOST, CAR, terms(fleet_size=1)))
    assert shrink.value.code == "fleet_in_use"


def test_request_accept_decline_and_card_payment_in_test_mode(s) -> None:
    run(cr.put_terms(HOST, CAR, terms(instant_book=False, points=[])))
    start, end = when(6, 48)
    req = run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, payment_method="card")))
    assert req["status"] == "requested" and req["unit"] is None and req["respond_by"] is not None
    rival = run(cr.book(SETTINGS, OTHER_CTX, CAR, booking(start, end)))
    host_view = run(cr.get(HOST, req["id"]))
    assert {"accept", "decline"} <= set(host_view["actions"]) and host_view["payout"]["fee"] == 800

    acc = run(cr.accept(SETTINGS, HOST, req["id"]))
    assert acc["status"] == "awaiting_payment" and acc["unit"] == 1
    # The only car is now held, so the rival request for the same days is declined at once.
    assert run(cr.get(OTHER_CTX, rival["id"]))["status"] == "declined"
    with pytest.raises(Conflict):
        run(cr.decline(HOST, req["id"], None))
    paid = run(cr.pay_test(SETTINGS, BUYER, req["id"]))
    assert paid["status"] == "confirmed" and paid["payment"]["status"] == "paid" and paid["payment"]["test"]
    assert run(cr.get(HOST, req["id"]))["payout"]["status"] == "held"

    # Cancelling 6 days ahead on a moderate policy refunds everything paid.
    out = run(cr.cancel(BUYER, req["id"], "plans changed"))
    assert out["status"] == "cancelled" and out["payment"]["refund"] == 8000 and out["payment"]["status"] == "refunded"


def test_card_only_when_payments_open(s, monkeypatch) -> None:
    run(cr.put_terms(HOST, CAR, terms(points=[], payment_methods=["card"])))
    start, end = when(4, 24)

    async def closed(settings, ctx):
        return False

    monkeypatch.setattr(cr, "_card_open", closed)
    with pytest.raises(NotAvailable) as no:
        run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, payment_method="card")))
    assert no.value.code == "payments_unavailable"
    with pytest.raises(ValidationFailed) as cash:
        run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, payment_method="cash")))
    assert cash.value.code == "payment_not_accepted"


def test_pickup_return_late_fee_extra_km_dispute_and_reviews(s) -> None:
    run(cr.put_terms(HOST, CAR, terms(points=[], driver_mode="optional")))
    start, end = when(0.5, 48)
    r = run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, with_driver=True)))
    assert r["with_driver"] and r["renter"]["driver_age"] is None
    with pytest.raises(ValidationFailed):
        run(cr.assign_driver(HOST, r["id"], OTHER))          # not in the team
    with_driver = run(cr.assign_driver(HOST, r["id"], DRIVER))
    assert with_driver["driver"]["name"] == "Dritan Driver"
    # The driver sees the job in their list.
    assert [x["id"] for x in run(cr.mine(ctx(DRIVER, DRIVER_ACC), role="host"))["items"]] == [r["id"]]

    picked = run(cr.pickup(HOST, r["id"], cr.CheckIn(km=10000, fuel=8, photo_ids=[PHOTO], note="Scratch on the left door")))
    assert picked["status"] == "active" and picked["pickup_check"]["photos"] == [str(PHOTO)]
    assert "confirm_pickup" in run(cr.get(BUYER, r["id"]))["actions"]
    run(cr.confirm_check(BUYER, r["id"], "pickup"))
    with pytest.raises(ValidationFailed) as km:
        run(cr.return_car(HOST, r["id"], cr.CheckIn(km=9000, fuel=8)))
    assert km.value.code == "km_below_pickup"
    # Back 3 hours late, with 450 km driven on 400 included.
    late = end + timedelta(hours=3)
    back = run(cr.return_car(HOST, r["id"], cr.CheckIn(km=10450, fuel=6), now=late))
    assert back["status"] == "returned" and back["fees"] == {"late": 3000, "extra_km": 1000, "damage": None}
    assert "dispute" in back["actions"] and "review" in back["actions"]

    disputed = run(cr.dispute(HOST, r["id"], "A new dent on the rear bumper", 25000, now=late + timedelta(hours=1)))
    assert disputed["status"] == "disputed" and disputed["fees"]["damage"] == 25000

    with pytest.raises(Conflict):  # a disputed rental can't be reviewed until it is settled
        run(cr.review(BUYER, r["id"], 5, "Great car"))


def test_reviews_publish_when_both_wrote(s) -> None:
    run(cr.put_terms(HOST, CAR, terms(points=[])))
    start, end = when(0.5, 24)
    r = run(cr.book(SETTINGS, BUYER, CAR, booking(start, end)))
    run(cr.pickup(HOST, r["id"], cr.CheckIn(km=1, fuel=8)))
    run(cr.return_car(HOST, r["id"], cr.CheckIn(km=50, fuel=8), now=end))
    run(cr.review(BUYER, r["id"], 5, "Spotless car, easy pick-up"))
    with pytest.raises(Conflict):
        run(cr.review(BUYER, r["id"], 4, None))
    assert s.query(f"SELECT status FROM reputation.reviews WHERE car_rental_id = '{r['id']}'", None)[0]["status"] == "pending"
    run(cr.review(HOST, r["id"], 5, "Careful driver"))
    rows = s.query(f"SELECT status, subject_role FROM reputation.reviews WHERE car_rental_id = '{r['id']}' "
                   f"ORDER BY subject_role", None)
    assert [(x["subject_role"], x["status"]) for x in rows] == [("guest", "published"), ("host", "published")]


def test_the_clock_lapses_requests_and_unpaid_holds_and_closes_returned_rentals(s) -> None:
    run(cr.put_terms(HOST, CAR, terms(points=[], instant_book=False, fleet_size=3)))
    a = run(cr.book(SETTINGS, BUYER, CAR, booking(*when(2, 24))))
    run(cr.put_terms(HOST, CAR, terms(points=[], instant_book=True, fleet_size=3)))
    b = run(cr.book(SETTINGS, OTHER_CTX, CAR, booking(*when(3, 24), payment_method="card")))
    assert b["status"] == "awaiting_payment"
    c_start, c_end = when(0.2, 24)
    c = run(cr.book(SETTINGS, BUYER, CAR, booking(c_start, c_end)))
    run(cr.pickup(HOST, c["id"], cr.CheckIn(km=1, fuel=8)))
    run(cr.return_car(HOST, c["id"], cr.CheckIn(km=2, fuel=8), now=c_end))

    async def tick(at):
        async with db.transaction(HOST) as conn:
            return await cr.tick(conn, now=at)

    later = datetime.now(UTC) + timedelta(days=4)
    assert run(tick(later)) >= 3
    assert run(cr.get(BUYER, a["id"]))["status"] == "expired"
    assert run(cr.get(OTHER_CTX, b["id"]))["status"] == "expired"
    done = run(cr.get(HOST, c["id"]))
    assert done["status"] == "completed" and done["payout"]["status"] == "none"   # cash: nothing to pay out


def test_blocks_and_search_by_dates(s) -> None:
    run(cr.put_terms(HOST, CAR, terms(points=[], fleet_size=1)))
    s.run(f"""
      INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type,
        location_path, price_eur_minor, price_period, status, tsv, search_text, locales, card, group_lead)
      VALUES ('{CAR}', 'AL', 'vehicles', 'vehicles.cars', 'rent_short', 'al.tirana.tirana.blloku', 4000, 'day',
              'active', ''::tsvector, '', '{{en}}',
              '{{"title": "VW Golf 8 2022", "attributes": {{"transmission": "automatic", "fuel_type": "diesel", "seats": 5}},
                "map": {{"lat": 41.32, "lng": 19.82}}}}', true)
      ON CONFLICT (listing_id) DO UPDATE SET status = 'active'""")
    start, end = when(10, 72)
    found = run(cr.search(SETTINGS, BUYER, start=start, end=end, location="al.tirana", category=None, driver=True))
    assert [x["id"] for x in found["items"]] == [CAR]
    assert found["items"][0]["rental"]["total"] == 12000 + 9000 and found["days"] == 3
    assert run(cr.search(SETTINGS, BUYER, start=start, end=end, location="al.durres", category=None, driver=None))["items"] == []
    assert found["total"] == 1 and found["price_range_eur"] == {"min": 4000, "max": 4000}

    def ids(**kw):
        got = run(cr.search(SETTINGS, BUYER, start=start, end=end, location=None, category=None,
                            filters=cr.SearchFilters(**kw)))
        return [x["id"] for x in got["items"]]

    assert ids(transmission=["automatic"], fuel=["diesel", "petrol"], seats_min=5) == [CAR]
    assert ids(transmission=["manual"]) == [] and ids(seats_min=7) == [] and ids(fuel=["electric"]) == []
    assert ids(price_max_eur=3000) == [] and ids(price_max_eur=4000, sort="price_desc") == [CAR]
    assert ids(bbox=(19.7, 41.2, 19.9, 41.4)) == [CAR] and ids(bbox=(20.0, 40.0, 20.5, 40.5)) == []
    assert ids(make="bmw") == [] and ids(sort="rating") == [CAR] and ids(airport=True) == []

    blocked = run(cr.add_block(HOST, CAR, cr.BlockIn(start=start, end=end, reason="Service")))
    assert len(blocked["blocks"]) == 1
    assert run(cr.search(SETTINGS, BUYER, start=start, end=end, location=None, category=None, driver=None))["items"] == []
    with pytest.raises(Conflict):
        run(cr.book(SETTINGS, BUYER, CAR, booking(start, end)))
    run(cr.remove_block(HOST, CAR, blocked["blocks"][0]["id"]))
    run(cr.book(SETTINGS, BUYER, CAR, booking(start, end)))
    assert run(cr.search(SETTINGS, OTHER_CTX, start=start, end=end, location=None, category=None, driver=None))["items"] == []
    with pytest.raises(Conflict) as clash:
        run(cr.add_block(HOST, CAR, cr.BlockIn(start=start, end=end)))
    assert clash.value.code == "block_overlaps_booking"


def test_current_country_follows_the_request(s) -> None:
    from vendii.modules.geo import router as geo_router

    here = run(geo_router.current_country(BUYER))
    assert here["code"] == BUYER.country and here["timezone"] and here["default_currency"]
    c = here["center"]  # the middle of the country's cities, where an empty map opens
    assert c is None or (here["code"] != "AL" or (39 < c["lat"] < 43 and 19 < c["lng"] < 21.5))


def _payout(rental_id) -> dict:
    from vendii.modules.payouts import service as payouts

    got = [p for p in run(payouts.mine(HOST))["items"] if str(p["source_id"]) == str(rental_id)]
    return got[0] if got else {}


def test_card_booking_in_the_payments_ledger(s) -> None:
    run(cr.put_terms(HOST, CAR, terms(instant_book=False, points=[])))
    start, end = when(6, 48)
    req = run(cr.book(SETTINGS, BUYER, CAR, booking(start, end, payment_method="card")))
    assert _payout(req["id"]) == {}                      # nothing paid yet: nothing in the ledger
    run(cr.accept(SETTINGS, HOST, req["id"]))
    assert _payout(req["id"]) == {}
    run(cr.pay_test(SETTINGS, BUYER, req["id"]))
    p = _payout(req["id"])
    # 2 days at 40.00: the gateway takes 2.90% + 0.30, VENDII 10%, the company gets the rest once it's over.
    assert (p["status"], p["method"], p["test"]) == ("held", "card", True)
    assert (p["gross"], p["gateway_fee"], p["platform_fee"], p["net"]) == (8000, 262, 800, 6938)
    assert p["due_on"] is None
    notes = s.run(f"SELECT kind FROM notify.notifications WHERE account_id = '{CO}' AND kind LIKE 'payout_%'")
    assert "payout_card_booked" in str(notes) and str(notes).count("payout_") == 1

    run(cr.cancel(BUYER, req["id"], "plans changed"))   # a full refund: nothing left for anyone
    p = _payout(req["id"])
    assert (p["status"], p["gross"], p["net"], p["refunded"]) == ("cancelled", 0, 0, 8000)


def test_cash_booking_fee_owed_then_settled_by_staff(s) -> None:
    from vendii.modules.payouts import rules
    from vendii.modules.payouts import service as payouts

    run(cr.put_terms(HOST, CAR, terms(points=[], driver_mode="none")))
    start, end = when(0.5, 24)
    r = run(cr.book(SETTINGS, BUYER, CAR, booking(start, end)))
    p = _payout(r["id"])
    assert (p["status"], p["method"], p["gross"], p["gateway_fee"], p["platform_fee"], p["net"]) == \
        ("pending", "cash", 4000, 0, 400, -400)
    run(cr.pickup(HOST, r["id"], cr.CheckIn(km=100, fuel=8)))
    run(cr.return_car(HOST, r["id"], cr.CheckIn(km=200, fuel=8), now=end))

    async def tick(at):
        async with db.transaction(HOST) as conn:
            return await cr.tick(conn, now=at)

    over = end + timedelta(days=3)
    run(tick(over))
    p = _payout(r["id"])
    assert p["status"] == "owed" and p["net"] == -400
    from zoneinfo import ZoneInfo
    assert str(p["due_on"])[:10] == rules.add_business_days(over.astimezone(ZoneInfo("Europe/Tirane")).date(), 10).isoformat()
    totals = {t["currency"]: t for t in run(payouts.mine(HOST))["totals"]}
    assert totals["EUR"]["owed"]["platform_fee"] >= 400

    staff = RequestContext(actor=Actor(kind="user", user_id=OWNER, account_id=CO, locale="en",
                                       staff_permissions=frozenset({"finance.*"})), trace_id="t", country="AL")
    with pytest.raises(Conflict):
        run(payouts.record(staff, p["id"], payouts.RecordIn(action="paid", reference="x")))   # cash: it's a fee owed
    done = run(payouts.record(staff, p["id"], payouts.RecordIn(action="settled", reference="CASH-123")))
    assert done["status"] == "settled" and done["reference"] == "CASH-123" and done["paid_at"] is not None
    run(tick(over + timedelta(days=1)))                 # the booking can't change a settled entry
    assert _payout(r["id"])["status"] == "settled"
    with pytest.raises(NotFound):
        run(payouts.get(BUYER, p["id"]))                # only the merchant (or staff) sees it
    with pytest.raises(Forbidden):                      # a company's money: its owner and admins only
        run(payouts.mine(ctx(DRIVER, CO)))
    with pytest.raises(ValidationFailed):
        run(payouts.record(staff, p["id"], payouts.RecordIn(action="settled", reference="  ")))
