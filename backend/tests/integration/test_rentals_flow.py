"""Renting end to end: nightly stays (terms, request, accept, overlap, block, iCal, cancel), monthly stays, yearly
applications (viewing first, documents, approve with lease terms, agree, the rest closed) and the periodic job."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.listing import rentals  # noqa: E402
from vendii.modules.media import service as media_service  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

SETTINGS = Settings()
GUEST, HOST, OTHER = (uuid.UUID(f"00000000-0000-7000-8000-0000000e000{i}") for i in (1, 2, 3))
GUEST_ACC, HOST_ACC, OTHER_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000e001{i}") for i in (1, 2, 3))
NIGHTLY = uuid.UUID("00000000-0000-7000-8000-0000000e0021")
MONTHLY = uuid.UUID("00000000-0000-7000-8000-0000000e0022")
YEARLY = uuid.UUID("00000000-0000-7000-8000-0000000e0023")
SALE = uuid.UUID("00000000-0000-7000-8000-0000000e0024")
DOC_ID, DOC_INCOME, DOC_OTHER = (uuid.UUID(f"00000000-0000-7000-8000-0000000e003{i}") for i in (1, 2, 3))


CATEGORY = "(SELECT id FROM catalog.categories WHERE path = 'real_estate.residential.apartments')"
AREA = "(SELECT id FROM geo.locations WHERE path = 'al.tirana.tirana.blloku')"


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


GUEST_CTX, HOST_CTX, OTHER_CTX = ctx(GUEST, GUEST_ACC), ctx(HOST, HOST_ACC), ctx(OTHER, OTHER_ACC)
TODAY = datetime.now(UTC).astimezone(ZoneInfo("Europe/Tirane")).date()


def run(coro):
    return asyncio.run(coro)


def day(n: int) -> date:
    return TODAY + timedelta(days=n)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    mails: list[tuple[str, str]] = []

    async def mail(conn, settings, account_id, template, params, link_path=None):
        mails.append((str(account_id), template))
        return True

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    monkeypatch.setattr(notify_service, "email_account", mail)
    monkeypatch.setattr(media_service, "signed_url", lambda settings, key, ttl_s=0: f"https://files.test/{key}")
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.mails = mails  # type: ignore[attr-defined]
    sess.begin()
    listings = ",\n".join(
        f"""('{lid}', '{HOST_ACC}', '{HOST}', 'owner', 'real_estate', {CATEGORY}, '{tt}', 9999, 'AL', '{title}', 'Nice', 'en',
          {price}, 'EUR', {price}, '{period}', {AREA}, 'active', now(), '{{}}',
          '{{"street": "Rruga Pjeter Bogdani 12", "building": "B2"}}')"""
        for lid, tt, title, price, period in (
            (NIGHTLY, "rent_short", "Sea studio", 5000, "night"), (MONTHLY, "rent_short", "City room", 60000, "month"),
            (YEARLY, "rent_long", "Family flat", 80000, "month"), (SALE, "sale", "Flat for sale", 9000000, "once")))
    docs = ",\n".join(
        f"('{aid}', '{owner}', '{user}', 'document', 'deal_document', 'private/deal_document/{aid}/x/original', "
        f"'application/pdf', 10, repeat('a', 64), 'ready', true)"
        for aid, owner, user in ((DOC_ID, GUEST_ACC, GUEST), (DOC_INCOME, GUEST_ACC, GUEST), (DOC_OTHER, OTHER_ACC, OTHER)))
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{GUEST}', 'g@v.test'), ('{HOST}', 'h@v.test'), ('{OTHER}', 'o@v.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code, handle) VALUES
        ('{GUEST_ACC}', 'individual', '{GUEST}', 'Arta Hoxha', 'AL', 'arta_r'),
        ('{HOST_ACC}', 'individual', '{HOST}', 'Besnik Leka', 'AL', 'besnik_r'),
        ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other Guest', 'AL', NULL);
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path IN ('real_estate.residential.apartments')
        ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_period, location_id, status, published_at, attributes, address)
      VALUES {listings};
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256,
        status, is_private) VALUES {docs};""")
    yield sess
    sess.rollback()
    sess.close()


def _notes(s, account: uuid.UUID) -> list[str]:
    return [r["kind"] for r in s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{account}' "
                                       f"ORDER BY created_at, kind", None)]


def test_nightly_request_accept_overlap_block_ical_cancel(s) -> None:
    pub = run(rentals.rental(GUEST_CTX, SETTINGS, NIGHTLY))
    assert pub["available"] and pub["mode"] == "daily" and not pub["is_host"]
    assert pub["unit_price"] == {"amount": 5000, "currency": "EUR"} and pub["busy"] == [] and pub["mine"] is None
    assert run(rentals.rental(GUEST_CTX, SETTINGS, SALE))["available"] is False

    with pytest.raises(Forbidden):  # only the owner's side reads the terms
        run(rentals.get_terms(GUEST_CTX, NIGHTLY))
    with pytest.raises(ValidationFailed) as bad:
        run(rentals.put_terms(HOST_CTX, NIGHTLY, rentals.TermsIn(mode="yearly")))
    assert bad.value.code == "bad_mode"
    t = run(rentals.put_terms(HOST_CTX, NIGHTLY, rentals.TermsIn(mode="daily", min_stay=2, max_guests=3,
                                                                  cleaning_fee=2000, notice_days=1)))
    assert t["custom"] and t["modes"] == ["daily", "monthly"] and t["cleaning_fee"] == 2000

    for body, code in ((rentals.BookingIn(start=day(5), end=day(6)), "too_short"),
                       (rentals.BookingIn(start=TODAY, end=day(3)), "too_soon"),
                       (rentals.BookingIn(start=day(5), end=day(8), guests=4), "too_many_guests")):
        with pytest.raises(ValidationFailed) as e:
            run(rentals.request_booking(GUEST_CTX, NIGHTLY, body))
        assert e.value.code == code
    with pytest.raises(ValidationFailed) as own:
        run(rentals.request_booking(HOST_CTX, NIGHTLY, rentals.BookingIn(start=day(5), end=day(8))))
    assert own.value.code == "own_listing"

    b = run(rentals.request_booking(GUEST_CTX, NIGHTLY, rentals.BookingIn(start=day(5), end=day(8), guests=2,
                                                                          message="Arriving late")))
    assert b["status"] == "requested" and b["units"] == 3 and b["estimate"]["amount"] == 17000
    assert b["side"] == "guest" and b["can_cancel"] and not b["can_accept"] and b["address"] is None
    assert b["code"].startswith("B") and _notes(s, HOST_ACC) == ["booking_requested"]
    assert (str(HOST_ACC), "booking_requested") in s.mails
    with pytest.raises(Conflict) as dup:
        run(rentals.request_booking(GUEST_CTX, NIGHTLY, rentals.BookingIn(start=day(10), end=day(12))))
    assert dup.value.code == "booking_exists"
    o = run(rentals.request_booking(OTHER_CTX, NIGHTLY, rentals.BookingIn(start=day(7), end=day(9))))
    with pytest.raises(NotFound):  # a stranger does not see someone else's request
        run(rentals.get_booking(OTHER_CTX, b["id"]))

    host = run(rentals.mine(HOST_CTX, SETTINGS, role="host", scope="open"))
    assert {x["id"] for x in host["bookings"]} == {b["id"], o["id"]} and host["applications"] == []
    with pytest.raises(Forbidden):
        run(rentals.accept(GUEST_CTX, b["id"]))
    a = run(rentals.accept(HOST_CTX, b["id"]))
    assert a["status"] == "accepted" and a["can_cancel"] and not a["can_accept"]
    assert run(rentals.get_booking(GUEST_CTX, b["id"]))["address"] == "Rruga Pjeter Bogdani 12, B2"
    lost = run(rentals.get_booking(OTHER_CTX, o["id"]))
    assert lost["status"] == "declined" and lost["closed_reason"] == "dates_taken"
    assert "booking_declined" in _notes(s, OTHER_ACC) and "booking_accepted" in _notes(s, GUEST_ACC)

    pub = run(rentals.rental(OTHER_CTX, SETTINGS, NIGHTLY))
    assert pub["busy"] == [{"start": day(5), "end": day(8)}]
    with pytest.raises(Conflict) as taken:
        run(rentals.request_booking(OTHER_CTX, NIGHTLY, rentals.BookingIn(start=day(6), end=day(9))))
    assert taken.value.code == "dates_taken"
    ok = run(rentals.request_booking(OTHER_CTX, NIGHTLY, rentals.BookingIn(start=day(8), end=day(10))))  # back to back
    assert ok["status"] == "requested"

    with pytest.raises(Conflict) as booked:
        run(rentals.block(HOST_CTX, NIGHTLY, rentals.BlockIn(start=day(6), end=day(7))))
    assert booked.value.code == "dates_booked"
    t = run(rentals.block(HOST_CTX, NIGHTLY, rentals.BlockIn(start=day(20), end=day(23), note="Painting")))
    assert [(x["note"]) for x in t["blocked"]] == ["Painting"]
    with pytest.raises(Conflict) as blocked:
        run(rentals.block(HOST_CTX, NIGHTLY, rentals.BlockIn(start=day(21), end=day(22))))
    assert blocked.value.code == "dates_blocked"
    assert run(rentals.rental(OTHER_CTX, SETTINGS, NIGHTLY))["busy"][-1] == {"start": day(20), "end": day(23)}

    t = run(rentals.rotate_ical(HOST_CTX, NIGHTLY))
    feed = run(rentals.ical(t["ical_token"]))
    assert feed.count("BEGIN:VEVENT") == 2 and f"DTSTART;VALUE=DATE:{day(5).strftime('%Y%m%d')}" in feed
    assert "Arta" not in feed  # no guest names leave VENDII
    t2 = run(rentals.rotate_ical(HOST_CTX, NIGHTLY))
    with pytest.raises(NotFound):  # the old address stops working
        run(rentals.ical(t["ical_token"]))
    assert run(rentals.ical(t2["ical_token"]))
    t = run(rentals.unblock(HOST_CTX, NIGHTLY, t2["blocked"][0]["id"]))
    assert t["blocked"] == []

    with pytest.raises(ValidationFailed) as why:
        run(rentals.cancel(HOST_CTX, b["id"], None))
    assert why.value.code == "reason_needed"
    c = run(rentals.cancel(HOST_CTX, b["id"], "A pipe burst"))
    assert c["status"] == "cancelled" and not c["can_cancel"]
    assert "booking_cancelled" in _notes(s, GUEST_ACC) and (str(GUEST_ACC), "booking_cancelled") in s.mails
    with pytest.raises(Conflict):
        run(rentals.cancel(GUEST_CTX, b["id"], None))
    assert run(rentals.rental(OTHER_CTX, SETTINGS, NIGHTLY))["busy"] == []

    s.run(f"UPDATE listing.listings SET status = 'paused' WHERE id = '{NIGHTLY}'")
    with pytest.raises(NotAvailable) as closed:
        run(rentals.request_booking(GUEST_CTX, NIGHTLY, rentals.BookingIn(start=day(30), end=day(33))))
    assert closed.value.code == "bookings_closed"


def test_monthly_stay(s) -> None:
    pub = run(rentals.rental(GUEST_CTX, SETTINGS, MONTHLY))
    assert pub["mode"] == "monthly" and pub["unit_price"]["amount"] == 60000
    start = day(10)
    b = run(rentals.request_booking(GUEST_CTX, MONTHLY, rentals.BookingIn(start=start, months=3)))
    assert b["mode"] == "monthly" and b["units"] == 3 and b["estimate"]["amount"] == 180000
    assert b["end"] == rentals.add_months(start, 3)
    with pytest.raises(ValidationFailed) as e:
        run(rentals.request_booking(OTHER_CTX, MONTHLY, rentals.BookingIn(start=start)))
    assert e.value.code == "bad_months"
    with pytest.raises(ValidationFailed) as daily_only:
        run(rentals.put_terms(HOST_CTX, MONTHLY, rentals.TermsIn(mode="monthly", cleaning_fee=10)))
    assert daily_only.value.code == "daily_only"
    d = run(rentals.decline(HOST_CTX, b["id"], "Taken by family"))
    assert d["status"] == "declined" and d["decline_reason"] == "Taken by family"
    assert run(rentals.mine(GUEST_CTX, SETTINGS, role="guest", scope="past"))["bookings"][0]["id"] == b["id"]


def test_yearly_application(s) -> None:
    run(rentals.put_terms(HOST_CTX, YEARLY, rentals.TermsIn(mode="yearly", documents=["id", "income"],
                                                             deposit_amount=160000)))
    pub = run(rentals.rental(GUEST_CTX, SETTINGS, YEARLY))
    assert pub["mode"] == "yearly" and not pub["can_apply"] and not pub["viewed"]
    with pytest.raises(ValidationFailed) as book:
        run(rentals.request_booking(GUEST_CTX, YEARLY, rentals.BookingIn(start=day(5), months=1)))
    assert book.value.code == "apply_instead"

    body = rentals.ApplicationIn(move_in=day(30), term_months=12, occupants=2, employment="Teacher",
                                 monthly_income=150000, income_currency="EUR", message="Quiet family",
                                 documents=[rentals.DocumentIn(asset_id=DOC_ID, kind="id")])
    with pytest.raises(Conflict) as first:
        run(rentals.apply(GUEST_CTX, YEARLY, body))
    assert first.value.code == "viewing_first"
    s.run(f"""INSERT INTO scheduling.appointments (kind, listing_id, organizer_account_id, host_account_id, time_range,
               timezone, status) VALUES ('viewing', '{YEARLY}', '{GUEST_ACC}', '{HOST_ACC}',
               tstzrange(now() - interval '2 days', now() - interval '2 days' + interval '30 minutes'),
               'Europe/Tirane', 'completed')""")
    assert run(rentals.rental(GUEST_CTX, SETTINGS, YEARLY))["can_apply"]
    with pytest.raises(ValidationFailed) as missing:
        run(rentals.apply(GUEST_CTX, YEARLY, body))
    assert missing.value.code == "documents_missing" and missing.value.details == {"missing": ["income"]}
    stolen = body.model_copy(update={"documents": [rentals.DocumentIn(asset_id=DOC_ID, kind="id"),
                                                   rentals.DocumentIn(asset_id=DOC_OTHER, kind="income")]})
    with pytest.raises(ValidationFailed) as theirs:  # someone else's file never rides along
        run(rentals.apply(GUEST_CTX, YEARLY, stolen))
    assert theirs.value.code == "bad_documents"
    body = body.model_copy(update={"documents": [rentals.DocumentIn(asset_id=DOC_ID, kind="id"),
                                                 rentals.DocumentIn(asset_id=DOC_INCOME, kind="income")]})
    a = run(rentals.apply(GUEST_CTX, YEARLY, body))
    assert a["status"] == "submitted" and a["code"].startswith("R") and a["viewing"]["status"] == "completed"
    assert len(a["documents"]) == 2 and a["can_withdraw"] and _notes(s, HOST_ACC) == ["application_received"]
    with pytest.raises(Conflict) as dup:
        run(rentals.apply(GUEST_CTX, YEARLY, body))
    assert dup.value.code == "application_exists"

    run(rentals.put_terms(HOST_CTX, YEARLY, rentals.TermsIn(mode="yearly", require_viewing=False)))
    o = run(rentals.apply(OTHER_CTX, YEARLY, rentals.ApplicationIn(move_in=day(20), term_months=24)))
    assert o["status"] == "submitted" and o["viewing"] is None

    seen = run(rentals.get_application(HOST_CTX, SETTINGS, a["id"]))
    assert seen["side"] == "host" and seen["income"] == {"amount": 150000, "currency": "EUR"}
    assert {d["doc_kind"] for d in seen["documents"]} == {"id", "income"}
    assert seen["documents"][0]["url"].startswith("https://files.test/private/")
    with pytest.raises(NotFound):
        run(rentals.get_application(OTHER_CTX, SETTINGS, a["id"]))

    assert run(rentals.shortlist(HOST_CTX, a["id"]))["status"] == "shortlisted"
    with pytest.raises(Forbidden):
        run(rentals.approve(GUEST_CTX, a["id"], rentals.LeaseIn(rent_amount=80000, currency="EUR", start_on=day(30),
                                                                term_months=12)))
    with pytest.raises(Conflict):
        run(rentals.agree(GUEST_CTX, a["id"]))  # no lease to agree to yet
    ap = run(rentals.approve(HOST_CTX, a["id"], rentals.LeaseIn(rent_amount=80000, currency="EUR", deposit_amount=160000,
                                                                start_on=day(30), term_months=12, notes="Two keys")))
    assert ap["status"] == "approved" and ap["lease"]["rent_amount"] == 80000
    assert "application_approved" in _notes(s, GUEST_ACC)
    mine = run(rentals.get_application(GUEST_CTX, SETTINGS, a["id"]))
    assert mine["can_agree"] and mine["address"] is None
    done = run(rentals.agree(GUEST_CTX, a["id"]))
    assert done["status"] == "agreed" and done["address"] == "Rruga Pjeter Bogdani 12, B2"
    assert "lease_agreed" in _notes(s, HOST_ACC)
    rest = run(rentals.get_application(OTHER_CTX, SETTINGS, o["id"]))
    assert rest["status"] == "declined" and rest["closed_reason"] == "let_to_other"
    assert "application_declined" in _notes(s, OTHER_ACC)

    # the documents go once the application has been closed long enough
    deleted: list[str] = []

    async def gone(keys):
        deleted.extend(keys)
        return True

    rentals_delete = rentals._delete_files
    try:
        rentals._delete_files = gone  # type: ignore[assignment]
        s.run(f"UPDATE listing.rental_applications SET closed_at = now() - interval '40 days' WHERE id = '{a['id']}'")
        run(rentals.tick(None))
    finally:
        rentals._delete_files = rentals_delete  # type: ignore[assignment]
    assert len(deleted) == 2
    after = run(rentals.get_application(HOST_CTX, SETTINGS, a["id"]))
    assert after["documents_purged"] and after["documents"] == []
    assert s.query(f"SELECT status FROM media.assets WHERE id = '{DOC_ID}'", None)[0]["status"] == "deleted"


def test_tick_lapses_reminds_and_finishes(s) -> None:
    late = run(rentals.request_booking(GUEST_CTX, NIGHTLY, rentals.BookingIn(start=day(10), end=day(12))))
    soon = run(rentals.request_booking(OTHER_CTX, NIGHTLY, rentals.BookingIn(start=day(1), end=day(3))))
    run(rentals.accept(HOST_CTX, soon["id"]))
    s.run(f"UPDATE listing.stay_bookings SET respond_by = now() - interval '1 minute' WHERE id = '{late['id']}'")
    assert run(rentals.tick(None)) >= 2
    gone = run(rentals.get_booking(GUEST_CTX, late["id"]))
    assert gone["status"] == "expired" and gone["closed_reason"] == "no_answer"
    assert "booking_expired" in _notes(s, GUEST_ACC)
    assert "booking_reminder" in _notes(s, OTHER_ACC) and "booking_reminder" in _notes(s, HOST_ACC)
    run(rentals.tick(None))
    assert _notes(s, OTHER_ACC).count("booking_reminder") == 1  # once
    s.run(f"""UPDATE listing.stay_bookings SET stay = daterange(current_date - 5, current_date - 2, '[)')
               WHERE id = '{soon['id']}'""")
    run(rentals.tick(None))
    assert run(rentals.get_booking(OTHER_CTX, soon["id"]))["status"] == "completed"

    open_ = run(rentals.request_booking(GUEST_CTX, NIGHTLY, rentals.BookingIn(start=day(15), end=day(18))))
    s.run(f"UPDATE listing.listings SET status = 'rented' WHERE id = '{NIGHTLY}'")
    run(rentals.tick(None))
    closed = run(rentals.get_booking(GUEST_CTX, open_["id"]))
    assert closed["status"] == "expired" and closed["closed_reason"] == "listing_closed"
