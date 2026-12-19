"""Mediation end to end: the fee shown on a listing, a request, the seller's side accepting, the three-way
conversation and papers, the mediator's desk (assign, steps, fee, agreed price, complete), closing and the job."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.listing import mediation as md  # noqa: E402
from vendii.modules.listing import rentals  # noqa: E402
from vendii.modules.media import service as media_service  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

SETTINGS = Settings()
BUYER, OWNER, BROKER, OTHER, STAFF, STAFF_IT = (uuid.UUID(f"00000000-0000-7000-8000-0000000f000{i}") for i in range(1, 7))
BUYER_ACC, OWNER_ACC, BROKER_ACC, OTHER_ACC, STAFF_ACC, STAFF_IT_ACC = (
    uuid.UUID(f"00000000-0000-7000-8000-0000000f001{i}") for i in range(1, 7))
SALE = uuid.UUID("00000000-0000-7000-8000-0000000f0021")
YEARLY = uuid.UUID("00000000-0000-7000-8000-0000000f0022")
NIGHTLY = uuid.UUID("00000000-0000-7000-8000-0000000f0023")
DOC_BUYER, DOC_OWNER, DOC_OTHER, DOC_STAFF = (uuid.UUID(f"00000000-0000-7000-8000-0000000f003{i}") for i in range(1, 5))

CATEGORY = "(SELECT id FROM catalog.categories WHERE path = 'real_estate.residential.apartments')"
AREA = "(SELECT id FROM geo.locations WHERE path = 'al.tirana.tirana.blloku')"


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


def staff(user: uuid.UUID, account: uuid.UUID, perms: set[str], countries: set[str] | None = None) -> RequestContext:
    return RequestContext(actor=Actor(kind="staff", user_id=user, account_id=account, locale="en",
                                      staff_permissions=frozenset(perms),
                                      staff_countries=frozenset(countries) if countries is not None else None),
                          trace_id="t")


BUYER_CTX, OWNER_CTX, BROKER_CTX, OTHER_CTX = (ctx(BUYER, BUYER_ACC), ctx(OWNER, OWNER_ACC), ctx(BROKER, BROKER_ACC),
                                               ctx(OTHER, OTHER_ACC))
DESK = staff(STAFF, STAFF_ACC, {"mediation.read", "mediation.write"})
READER = staff(STAFF, STAFF_ACC, {"mediation.read"})
ITALY_DESK = staff(STAFF_IT, STAFF_IT_ACC, {"mediation.read", "mediation.write"}, {"IT"})


def run(coro):
    return asyncio.run(coro)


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
        f"""('{lid}', '{OWNER_ACC}', {broker}, '{OWNER}', 'owner', 'real_estate', {CATEGORY}, '{tt}', 9999, 'AL',
          '{title}', 'Nice', 'en', {price}, 'EUR', {price}, '{period}', {AREA}, 'active', now(), '{{}}')"""
        for lid, broker, tt, title, price, period in (
            (SALE, f"'{BROKER_ACC}'", "sale", "Flat for sale", 15_000_000, "once"),
            (YEARLY, "NULL", "rent_long", "Family flat", 80_000, "month"),
            (NIGHTLY, "NULL", "rent_short", "Sea studio", 5_000, "night")))
    docs = ",\n".join(
        f"('{aid}', '{owner}', '{user}', 'document', 'deal_document', 'private/deal_document/{aid}/x/original', "
        f"'application/pdf', 10, repeat('a', 64), 'ready', true)"
        for aid, owner, user in ((DOC_BUYER, BUYER_ACC, BUYER), (DOC_OWNER, OWNER_ACC, OWNER),
                                 (DOC_OTHER, OTHER_ACC, OTHER), (DOC_STAFF, STAFF_ACC, STAFF)))
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{BUYER}', 'b@v.test'), ('{OWNER}', 'o@v.test'),
        ('{BROKER}', 'k@v.test'), ('{OTHER}', 'x@v.test'), ('{STAFF}', 's@v.test'), ('{STAFF_IT}', 'i@v.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code, handle) VALUES
        ('{BUYER_ACC}', 'individual', '{BUYER}', 'Arta Hoxha', 'AL', 'arta_m'),
        ('{OWNER_ACC}', 'individual', '{OWNER}', 'Besnik Leka', 'AL', 'besnik_m'),
        ('{BROKER_ACC}', 'individual', '{BROKER}', 'Drita Broker', 'AL', 'drita_m'),
        ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other Person', 'AL', NULL),
        ('{STAFF_ACC}', 'individual', '{STAFF}', 'Mira Mediator', 'AL', NULL),
        ('{STAFF_IT_ACC}', 'individual', '{STAFF_IT}', 'Luca Italia', 'AL', NULL);
      INSERT INTO admin.staff_members (user_id, role_key, country_scope) VALUES
        ('{STAFF}', 'mediator', NULL), ('{STAFF_IT}', 'mediator', '{{IT}}');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path IN ('real_estate.residential.apartments')
        ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, managed_by_account_id, created_by_user_id, seller_type, sector_key,
        category_id, transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_period, location_id, status, published_at, attributes)
      VALUES {listings};
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256,
        status, is_private) VALUES {docs};
      INSERT INTO listing.mediation_fees (country_code, transaction, currency, min_price, max_price, fee_amount, paid_by, note)
      VALUES ('AL', 'sale', 'EUR', NULL, 10000000, 50000, 'buyer', NULL),
             ('AL', 'sale', 'EUR', 10000000, NULL, 120000, 'split', 'Half each, paid at signing'),
             ('AL', 'rent', 'EUR', NULL, NULL, 20000, 'buyer', NULL);""")
    yield sess
    sess.rollback()
    sess.close()


def _notes(s, account: uuid.UUID) -> list[str]:
    return [r["kind"] for r in s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{account}' "
                                       f"ORDER BY created_at, kind", None)]


def test_quote_shows_the_band_fee_and_only_where_it_applies(s) -> None:
    q = run(md.quote(BUYER_CTX, SALE))
    assert q["available"] and q["kind"] == "sale" and not q["is_listing_side"] and q["mine"] is None
    assert q["fee"] == {"amount": 120000, "currency": "EUR", "paid_by": "split", "percent": None, "min": None,
                        "max": None, "note": "Half each, paid at signing"}
    assert run(md.quote(BUYER_CTX, YEARLY))["fee"]["amount"] == 20000
    assert run(md.quote(BUYER_CTX, NIGHTLY))["available"] is False  # short stays book on their own
    assert run(md.quote(BROKER_CTX, SALE))["is_listing_side"]
    s.run(f"UPDATE listing.listings SET price_amount = 9000000 WHERE id = '{SALE}'")
    assert run(md.quote(BUYER_CTX, SALE))["fee"]["amount"] == 50000
    s.run("UPDATE admin.settings SET value = 'false' WHERE key = 'mediation.enabled'")
    assert run(md.quote(BUYER_CTX, SALE))["available"] is False
    with pytest.raises(NotAvailable):
        run(md.request(BUYER_CTX, SALE, md.RequestIn()))


def test_request_rules(s) -> None:
    with pytest.raises(Forbidden):
        run(md.request(OWNER_CTX, SALE, md.RequestIn()))
    with pytest.raises(Forbidden):  # the broker who manages it is on the seller's side too
        run(md.request(BROKER_CTX, SALE, md.RequestIn()))
    with pytest.raises(NotAvailable) as e:
        run(md.request(BUYER_CTX, NIGHTLY, md.RequestIn()))
    assert e.value.code == "not_mediated"
    c = run(md.request(BUYER_CTX, SALE, md.RequestIn(message="  I'd like help with the papers  ")))
    assert c["code"].startswith("M") and c["status"] == "requested" and c["side"] == "client"
    assert c["fee"]["amount"] == 120000 and c["fee"]["paid_by"] == "split" and c["can"]["cancel"]
    with pytest.raises(Conflict) as dup:
        run(md.request(BUYER_CTX, SALE, md.RequestIn()))
    assert dup.value.code == "case_exists"
    assert "mediation_requested" in _notes(s, OWNER_ACC) and "mediation_requested" in _notes(s, BROKER_ACC)
    assert (str(OWNER_ACC), "mediation_requested") in s.mails
    q = run(md.quote(BUYER_CTX, SALE))
    assert q["mine"]["id"] == c["id"]
    s.run("UPDATE admin.settings SET value = '1' WHERE key = 'mediation.max_open_cases'")
    with pytest.raises(Conflict) as cap:
        run(md.request(BUYER_CTX, YEARLY, md.RequestIn()))
    assert cap.value.code == "too_many_cases"
    with pytest.raises(NotFound):  # strangers can't open a case
        run(md.get(SETTINGS, OTHER_CTX, c["id"]))


def test_full_case_from_request_to_completion(s) -> None:
    c = run(md.request(BUYER_CTX, SALE, md.RequestIn(message="Is the title deed clean?")))
    with pytest.raises(Forbidden):
        run(md.accept(SETTINGS, BUYER_CTX, c["id"]))
    with pytest.raises(Conflict) as early:  # papers wait until the case is under way
        run(md.add_document(SETTINGS, BUYER_CTX, c["id"], md.DocumentIn(asset_id=DOC_BUYER, label="ID card")))
    assert early.value.code == "not_active"

    seen = run(md.get(SETTINGS, BROKER_CTX, c["id"]))
    assert seen["side"] == "listing" and seen["can"]["accept"] and seen["messages"][-1]["body"] == "Is the title deed clean?"
    a = run(md.accept(SETTINGS, BROKER_CTX, c["id"]))
    assert a["status"] == "active" and a["stage"] == "documents" and not a["can"]["accept"]
    assert "mediation_accepted" in _notes(s, BUYER_ACC) and (str(BUYER_ACC), "mediation_accepted") in s.mails

    d = run(md.add_document(SETTINGS, BUYER_CTX, c["id"], md.DocumentIn(asset_id=DOC_BUYER, label=" ID card ")))
    assert d["documents"][0]["label"] == "ID card" and d["documents"][0]["mine"] and d["documents"][0]["side"] == "client"
    with pytest.raises(ValidationFailed):  # someone else's file
        run(md.add_document(SETTINGS, BUYER_CTX, c["id"], md.DocumentIn(asset_id=DOC_OTHER, label="x")))
    with pytest.raises(Conflict):
        run(md.add_document(SETTINGS, BUYER_CTX, c["id"], md.DocumentIn(asset_id=DOC_BUYER, label="again")))
    run(md.add_document(SETTINGS, OWNER_CTX, c["id"], md.DocumentIn(asset_id=DOC_OWNER, label="Title deed")))
    owner_doc = next(x for x in run(md.get(SETTINGS, OWNER_CTX, c["id"]))["documents"] if x["label"] == "Title deed")
    with pytest.raises(NotFound):  # only the one who shared a file takes it back
        run(md.remove_document(SETTINGS, BUYER_CTX, c["id"], owner_doc["id"]))

    m = run(md.message(SETTINGS, OWNER_CTX, c["id"], md.MessageIn(body="Deed attached")))
    assert m["messages"][-1]["mine"] and m["messages"][-1]["side"] == "listing"
    run(md.message(SETTINGS, OWNER_CTX, c["id"], md.MessageIn(body="And the cadastre extract tomorrow")))
    assert _notes(s, BUYER_ACC).count("mediation_message") == 1  # one note per half hour, not per line

    # the mediator's desk
    with pytest.raises(Forbidden):
        run(md.desk(BUYER_CTX, status="active", who="all", q=None))
    desk = run(md.desk(DESK, status="active", who="unassigned", q=None))
    assert [x["id"] for x in desk["cases"]] == [c["id"]] and desk["counts"]["fee_due"] == 1
    assert desk["cases"][0]["unread"]
    assert run(md.desk(ITALY_DESK, status="all", who="all", q=None))["cases"] == []  # outside their countries
    with pytest.raises(Forbidden):
        run(md.desk_get(SETTINGS, ITALY_DESK, c["id"]))
    with pytest.raises(Forbidden):
        run(md.assign(SETTINGS, READER, c["id"], md.AssignIn()))
    one = run(md.desk_get(SETTINGS, DESK, c["id"]))
    assert one["side"] == "staff" and len(one["documents"]) == 2 and any(x["me"] for x in one["staff"])
    assert s.query(f"SELECT count(*) AS n FROM core.audit_log WHERE action = 'mediation.view_documents' "
                   f"AND target_id = '{c['id']}'", None)[0]["n"] == 1
    with pytest.raises(ValidationFailed) as scope:  # the Italy mediator doesn't cover Albania
        run(md.assign(SETTINGS, DESK, c["id"], md.AssignIn(user_id=STAFF_IT)))
    assert scope.value.code == "out_of_scope"
    run(md.assign(SETTINGS, DESK, c["id"], md.AssignIn()))
    assert run(md.desk(DESK, status="active", who="mine", q=c["code"].lower()))["cases"][0]["mediator"]["name"] == \
        "Mira Mediator"
    run(md.message(SETTINGS, BUYER_CTX, c["id"], md.MessageIn(body="Thanks")))
    assert "mediation_message" in _notes(s, STAFF_ACC)

    st = run(md.set_stage(SETTINGS, DESK, c["id"], md.StageIn(stage="terms")))
    assert st["stage"] == "terms" and st["messages"][-1]["event"] == "stage"
    assert "mediation_stage" in _notes(s, BUYER_ACC) and "mediation_stage" in _notes(s, OWNER_ACC)
    run(md.desk_message(SETTINGS, DESK, c["id"], md.MessageIn(body="Draft contract coming")))
    assert run(md.get(SETTINGS, BUYER_CTX, c["id"]))["messages"][-1]["side"] == "staff"
    run(md.set_agreed(SETTINGS, DESK, c["id"], md.AgreedIn(amount=14_500_000)))
    run(md.desk_add_document(SETTINGS, DESK, c["id"], md.DocumentIn(asset_id=DOC_STAFF, label="Contract draft")))
    run(md.set_stage(SETTINGS, DESK, c["id"], md.StageIn(stage="handover")))

    with pytest.raises(Conflict) as due:
        run(md.complete(SETTINGS, DESK, c["id"]))
    assert due.value.code == "fee_due"
    with pytest.raises(ValidationFailed):
        run(md.set_fee(SETTINGS, DESK, c["id"], md.FeeIn(status="paid")))
    run(md.set_fee(SETTINGS, DESK, c["id"], md.FeeIn(status="paid", reference="RCPT-1042")))
    done = run(md.complete(SETTINGS, DESK, c["id"]))
    assert done["status"] == "completed" and done["stage"] == "done" and done["agreed_amount"] == 14_500_000
    assert done["fee"]["status"] == "paid" and done["fee"]["reference"] == "RCPT-1042"
    client_view = run(md.get(SETTINGS, BUYER_CTX, c["id"]))
    assert client_view["fee"]["reference"] is None and not client_view["can"]["message"]
    assert (str(BUYER_ACC), "mediation_completed") in s.mails and (str(BROKER_ACC), "mediation_completed") in s.mails
    with pytest.raises(Conflict):
        run(md.message(SETTINGS, BUYER_CTX, c["id"], md.MessageIn(body="late")))
    past = run(md.mine(BUYER_CTX, "past"))
    assert [x["id"] for x in past] == [c["id"]]
    assert [x["id"] for x in run(md.mine(OWNER_CTX, "past"))] == [c["id"]]


def _percent_fees(s, *, floor: str = "NULL", cap: str = "NULL") -> None:
    s.run(f"""
      UPDATE listing.mediation_fees SET is_active = false WHERE transaction = 'sale';
      INSERT INTO listing.mediation_fees (country_code, transaction, currency, fee_kind, fee_percent, min_fee, max_fee,
        paid_by) VALUES ('AL', 'sale', 'EUR', 'percent', 2.5, {floor}, {cap}, 'seller');""")


def test_percentage_fee_on_the_asking_price_then_the_agreed_one(s) -> None:
    _percent_fees(s, floor="100000")
    q = run(md.quote(BUYER_CTX, SALE))  # 2.5% of 150,000.00
    assert q["available"] and q["fee"] == {"amount": 375000, "currency": "EUR", "paid_by": "seller", "percent": 2.5,
                                           "min": 100000, "max": None, "note": None}
    c = run(md.request(BUYER_CTX, SALE, md.RequestIn()))
    assert c["fee"]["amount"] == 375000 and c["fee"]["percent"] == 2.5 and c["fee"]["min"] == 100000
    run(md.accept(SETTINGS, OWNER_CTX, c["id"]))
    agreed = run(md.set_agreed(SETTINGS, DESK, c["id"], md.AgreedIn(amount=14_000_000)))
    assert agreed["fee"]["amount"] == 350000 and agreed["messages"][-1]["event"] == "fee_changed"
    assert agreed["messages"][-1]["params"]["amount"] == 350000
    low = run(md.set_agreed(SETTINGS, DESK, c["id"], md.AgreedIn(amount=2_000_000)))
    assert low["fee"]["amount"] == 100000  # never under the floor
    back = run(md.set_agreed(SETTINGS, DESK, c["id"], md.AgreedIn()))
    assert back["fee"]["amount"] == 375000 and back["agreed_amount"] is None  # the asking price again
    run(md.set_agreed(SETTINGS, DESK, c["id"], md.AgreedIn(amount=14_000_000)))
    run(md.set_fee(SETTINGS, DESK, c["id"], md.FeeIn(status="paid", reference="RCPT-7")))
    paid = run(md.set_agreed(SETTINGS, DESK, c["id"], md.AgreedIn(amount=16_000_000)))
    assert paid["fee"]["amount"] == 350000 and paid["messages"][-1]["event"] == "agreed"  # a paid fee stays as paid


def test_percentage_fee_keeps_its_cap_and_needs_a_price(s) -> None:
    _percent_fees(s, cap="300000")
    assert run(md.quote(BUYER_CTX, SALE))["fee"]["amount"] == 300000
    s.run(f"UPDATE listing.listings SET price_amount = NULL, price_currency = NULL WHERE id = '{SALE}'")
    assert run(md.quote(BUYER_CTX, SALE))["available"] is False
    with pytest.raises(NotAvailable) as e:
        run(md.request(BUYER_CTX, SALE, md.RequestIn()))
    assert e.value.code == "no_fee"


def test_fee_rule_kinds_are_checked_by_the_database(s) -> None:
    with pytest.raises(Exception):  # a percentage rule carries no fixed amount
        s.run("INSERT INTO listing.mediation_fees (country_code, transaction, currency, fee_kind, fee_amount, "
              "fee_percent, paid_by) VALUES ('AL', 'rent', 'EUR', 'percent', 100, 5, 'buyer')")


def test_decline_cancel_close(s) -> None:
    c = run(md.request(BUYER_CTX, YEARLY, md.RequestIn()))
    no = run(md.decline(SETTINGS, OWNER_CTX, c["id"], "Already let"))
    assert no["status"] == "declined" and no["closed_by"] == "listing" and no["close_reason"] == "Already let"
    assert (str(BUYER_ACC), "mediation_declined") in s.mails

    c2 = run(md.request(BUYER_CTX, SALE, md.RequestIn()))
    run(md.accept(SETTINGS, OWNER_CTX, c2["id"]))
    with pytest.raises(ValidationFailed):  # once under way, say why
        run(md.cancel(SETTINGS, BUYER_CTX, c2["id"], None))
    gone = run(md.cancel(SETTINGS, BUYER_CTX, c2["id"], "Found another flat"))
    assert gone["status"] == "cancelled" and gone["closed_by"] == "client"
    assert "mediation_cancelled" in _notes(s, OWNER_ACC) and "mediation_cancelled" in _notes(s, BROKER_ACC)

    c3 = run(md.request(BUYER_CTX, SALE, md.RequestIn()))
    with pytest.raises(ValidationFailed):
        run(md.close(SETTINGS, DESK, c3["id"], "  "))
    shut = run(md.close(SETTINGS, DESK, c3["id"], "Duplicate"))
    assert shut["status"] == "cancelled" and shut["closed_by"] == "staff"


def test_tick_lapses_and_deletes_old_papers(s) -> None:
    late = run(md.request(BUYER_CTX, YEARLY, md.RequestIn()))
    s.run(f"UPDATE listing.mediation_cases SET respond_by = now() - interval '1 minute' WHERE id = '{late['id']}'")
    with pytest.raises(Conflict):
        run(md.accept(SETTINGS, OWNER_CTX, late["id"]))
    assert run(md.tick(None)) >= 1
    gone = run(md.get(SETTINGS, BUYER_CTX, late["id"]))
    assert gone["status"] == "expired" and gone["closed_by"] == "system"
    assert "mediation_expired" in _notes(s, BUYER_ACC)

    c = run(md.request(BUYER_CTX, SALE, md.RequestIn()))
    run(md.accept(SETTINGS, OWNER_CTX, c["id"]))
    run(md.add_document(SETTINGS, BUYER_CTX, c["id"], md.DocumentIn(asset_id=DOC_BUYER, label="ID")))
    run(md.cancel(SETTINGS, BUYER_CTX, c["id"], "Changed my mind"))
    deleted: list[str] = []

    async def gone_files(keys):
        deleted.extend(keys)
        return True

    keep = rentals._delete_files
    try:
        rentals._delete_files = gone_files  # type: ignore[assignment]
        run(md.tick(None))
        assert deleted == []  # not yet: papers stay for the retention period
        s.run(f"UPDATE listing.mediation_cases SET closed_at = now() - interval '400 days' WHERE id = '{c['id']}'")
        run(md.tick(None))
    finally:
        rentals._delete_files = keep  # type: ignore[assignment]
    assert len(deleted) == 1
    assert run(md.get(SETTINGS, BUYER_CTX, c["id"]))["documents"] == []
    assert s.query(f"SELECT status FROM media.assets WHERE id = '{DOC_BUYER}'", None)[0]["status"] == "deleted"


def test_the_starting_worldwide_rates_are_in_place(s) -> None:
    rows = s.query("SELECT transaction, fee_percent::text AS p, min_fee, max_fee, paid_by FROM listing.mediation_fees "
                   "WHERE country_code IS NULL AND is_active ORDER BY transaction", None)
    assert [(r["transaction"], float(r["p"]), r["min_fee"], r["max_fee"], r["paid_by"]) for r in rows] == [
        ("rent", 50.0, 10000, None, "buyer"), ("sale", 1.5, 30000, 500000, "buyer")]


def test_a_worldwide_rule_covers_countries_without_their_own(s) -> None:
    s.run("""
      UPDATE listing.mediation_fees SET is_active = false WHERE country_code = 'AL' OR country_code IS NULL;
      INSERT INTO listing.mediation_fees (country_code, transaction, currency, fee_kind, fee_percent, min_fee, max_fee,
        paid_by) VALUES (NULL, 'sale', 'EUR', 'percent', 2, 100000, 500000, 'buyer');""")
    q = run(md.quote(BUYER_CTX, SALE))  # 2% of 150,000.00, between the floor and the cap
    assert q["available"] and q["fee"]["amount"] == 300000 and q["fee"]["percent"] == 2.0 and q["fee"]["min"] == 100000
    assert run(md.quote(BUYER_CTX, YEARLY))["available"] is False  # no worldwide rule for rent
    # a listing priced in another currency gets the plain percentage, without the euro floor and cap
    s.run(f"UPDATE listing.listings SET price_currency = 'ALL', price_amount = 1000000 WHERE id = '{SALE}'")
    q = run(md.quote(BUYER_CTX, SALE))
    assert q["fee"]["amount"] == 20000 and q["fee"]["currency"] == "ALL" and q["fee"]["min"] is None
    # a country's own rule wins over the worldwide one
    s.run(f"""
      UPDATE listing.listings SET price_currency = 'EUR', price_amount = 15000000 WHERE id = '{SALE}';
      INSERT INTO listing.mediation_fees (country_code, transaction, currency, fee_amount, paid_by)
      VALUES ('AL', 'sale', 'EUR', 70000, 'seller');""")
    assert run(md.quote(BUYER_CTX, SALE))["fee"]["amount"] == 70000
    with pytest.raises(Exception):  # two overlapping worldwide rules for the same deal and currency
        s.run("INSERT INTO listing.mediation_fees (country_code, transaction, currency, fee_kind, fee_percent, paid_by) "
              "VALUES (NULL, 'sale', 'EUR', 'percent', 3, 'buyer')")
