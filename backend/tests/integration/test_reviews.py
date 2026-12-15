"""Reviews after a completed deal: who may write, double-blind publishing, summaries, replies, the window."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import db  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotAvailable, ValidationFailed  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402
from vendii.modules.reputation import service  # noqa: E402

BUYER = uuid.UUID("00000000-0000-7000-8000-0000000e0001")
SELLER = uuid.UUID("00000000-0000-7000-8000-0000000e0002")
STRANGER = uuid.UUID("00000000-0000-7000-8000-0000000e0003")
BUYER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0011")
SELLER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0012")
STRANGER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0013")
LID = uuid.UUID("00000000-0000-7000-8000-0000000e0021")
DEAL = uuid.UUID("00000000-0000-7000-8000-0000000e0031")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{BUYER}', 'b@r.test'), ('{SELLER}', 's@r.test'), ('{STRANGER}', 'x@r.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code, handle) VALUES
        ('{BUYER_ACC}', 'individual', '{BUYER}', 'Arta Hoxha', 'AL', 'arta'),
        ('{SELLER_ACC}', 'individual', '{SELLER}', 'Besnik Leka', 'AL', 'besnik'),
        ('{STRANGER_ACC}', 'individual', '{STRANGER}', 'Stranger', 'AL', NULL);
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, attributes)
      SELECT '{LID}', '{SELLER_ACC}', '{SELLER}', 'owner', 'real_estate', c.id, 'sale', 9999, 'AL', 'Flat', 'Nice flat',
        'en', 12000000, 'EUR', 12000000, l.id, 'sold', now(), '{{}}'
      FROM catalog.categories c, geo.locations l
      WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
      INSERT INTO deal.deals (id, listing_id, listing_snapshot, buyer_account_id, seller_account_id, transaction_type,
        workflow_key, workflow_version, state, outcome, completed_at)
      VALUES ('{DEAL}', '{LID}', '{{"title": "Flat"}}', '{BUYER_ACC}', '{SELLER_ACC}', 'sale', 'real_estate_sale', 1,
        'completed', 'completed', now() - interval '2 days');""")
    yield sess
    sess.rollback()
    sess.close()


def _status(s, reviewer: uuid.UUID) -> str:
    return s.query(f"SELECT status FROM reputation.reviews WHERE reviewer_account_id = '{reviewer}'", None)[0]["status"]


def test_double_blind_publishes_both_when_the_second_side_writes(s) -> None:
    b, sel = ctx(BUYER, BUYER_ACC), ctx(SELLER, SELLER_ACC)
    first = run(service.submit(b, DEAL, subject_role="seller", overall=5, dimensions={"communication": 5, "nope": 1},
                               body="Great seller", locale="en"))
    assert first["status"] == "pending"
    view = run(service.deal_reviews(sel, DEAL))
    assert view["targets"][0]["they_reviewed_you"] and view["received"] == []       # can't read it yet
    second = run(service.submit(sel, DEAL, subject_role="buyer", overall=4, dimensions={}, body=None, locale="en"))
    assert second["status"] == "published" and _status(s, BUYER_ACC) == "published"
    summ = s.query(f"SELECT review_count, avg_overall, dimensions FROM reputation.summaries WHERE account_id = '{SELLER_ACC}'", None)[0]
    assert summ["review_count"] == 1 and float(summ["avg_overall"]) == 5
    stored = s.query(f"SELECT dimensions FROM reputation.reviews WHERE reviewer_account_id = '{BUYER_ACC}'", None)[0]
    assert "nope" not in str(stored["dimensions"])                                   # unknown dimensions dropped
    pub = run(service.public("besnik"))
    assert pub["items"][0]["reviewer_name"] == "Arta" and pub["summary"][0]["review_count"] == 1


def test_only_the_people_of_a_completed_deal_once_inside_the_window(s) -> None:
    with pytest.raises(Forbidden):
        run(service.submit(ctx(STRANGER, STRANGER_ACC), DEAL, subject_role="seller", overall=1, dimensions={}, body=None, locale="en"))
    with pytest.raises(ValidationFailed):
        run(service.submit(ctx(BUYER, BUYER_ACC), DEAL, subject_role="buyer", overall=5, dimensions={}, body=None, locale="en"))
    run(service.submit(ctx(BUYER, BUYER_ACC), DEAL, subject_role="seller", overall=3, dimensions={}, body=None, locale="en"))
    with pytest.raises(Conflict):
        run(service.submit(ctx(BUYER, BUYER_ACC), DEAL, subject_role="seller", overall=3, dimensions={}, body=None, locale="en"))
    s.run(f"UPDATE deal.deals SET completed_at = now() - interval '40 days' WHERE id = '{DEAL}'")
    with pytest.raises(NotAvailable):
        run(service.submit(ctx(SELLER, SELLER_ACC), DEAL, subject_role="buyer", overall=3, dimensions={}, body=None, locale="en"))
    s.run(f"UPDATE deal.deals SET outcome = 'cancelled', completed_at = NULL WHERE id = '{DEAL}'")
    with pytest.raises(NotAvailable):
        run(service.submit(ctx(SELLER, SELLER_ACC), DEAL, subject_role="buyer", overall=3, dimensions={}, body=None, locale="en"))


def test_the_window_closing_publishes_and_the_subject_can_reply_once(s) -> None:
    r = run(service.submit(ctx(BUYER, BUYER_ACC), DEAL, subject_role="seller", overall=2, dimensions={}, body="Late", locale="en"))
    s.run("UPDATE reputation.reviews SET publish_after = now() - interval '1 minute'")

    async def tick():
        async with db.engine().begin() as conn:
            return await service.tick(conn)

    assert run(tick()) == 1 and _status(s, BUYER_ACC) == "published"
    with pytest.raises(Forbidden):
        run(service.reply(ctx(BUYER, BUYER_ACC), r["id"], "me too"))
    run(service.reply(ctx(SELLER, SELLER_ACC), r["id"], "Sorry about the delay"))
    with pytest.raises(Conflict):
        run(service.reply(ctx(SELLER, SELLER_ACC), r["id"], "again"))
    assert run(service.to_write(ctx(SELLER, SELLER_ACC)))[0]["code"]       # the seller still owes a review


def test_both_sides_saying_done_completes_the_deal_and_opens_reviews(s) -> None:
    from vendii.modules.deal import service as deals

    s.run(f"UPDATE deal.deals SET state = 'agreed', outcome = NULL, completed_at = NULL WHERE id = '{DEAL}'")
    s.run(f"UPDATE listing.listings SET status = 'under_offer' WHERE id = '{LID}'")
    with pytest.raises(NotAvailable):
        run(service.submit(ctx(BUYER, BUYER_ACC), DEAL, subject_role="seller", overall=5, dimensions={}, body=None, locale="en"))
    one = run(deals.confirm_outcome(ctx(BUYER, BUYER_ACC), DEAL, done=True))
    assert one["outcome"] is None and one["done_by"] == ["buyer"]
    two = run(deals.confirm_outcome(ctx(SELLER, SELLER_ACC), DEAL, done=True))
    assert two["outcome"] == "completed"
    assert s.query(f"SELECT status FROM listing.listings WHERE id = '{LID}'", None)[0]["status"] == "sold"
    assert run(service.deal_reviews(ctx(BUYER, BUYER_ACC), DEAL))["open"]
    with pytest.raises(Forbidden):
        run(deals.confirm_outcome(ctx(STRANGER, STRANGER_ACC), DEAL, done=False))


def test_either_side_saying_it_fell_through_puts_the_listing_back(s) -> None:
    from vendii.modules.deal import service as deals

    s.run(f"UPDATE deal.deals SET state = 'agreed', outcome = NULL, completed_at = NULL WHERE id = '{DEAL}'")
    s.run(f"UPDATE listing.listings SET status = 'under_offer' WHERE id = '{LID}'")
    assert run(deals.confirm_outcome(ctx(SELLER, SELLER_ACC), DEAL, done=False))["outcome"] == "cancelled"
    assert s.query(f"SELECT status FROM listing.listings WHERE id = '{LID}'", None)[0]["status"] == "active"
    with pytest.raises(Conflict):
        run(deals.confirm_outcome(ctx(BUYER, BUYER_ACC), DEAL, done=True))
