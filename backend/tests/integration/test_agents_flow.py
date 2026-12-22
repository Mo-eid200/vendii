"""Seller agent + buyer hunt negotiate on their own; nothing closes until both people confirm."""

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
from vendii.core.errors import Conflict, Forbidden, ValidationFailed  # noqa: E402
from vendii.modules.negotiation import agents, service  # noqa: E402

SELLER, BUYER = uuid.UUID("00000000-0000-7000-8000-0000000e0001"), uuid.UUID("00000000-0000-7000-8000-0000000e0002")
SELLER_ACC, BUYER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0011"), uuid.UUID("00000000-0000-7000-8000-0000000e0012")
LID = uuid.UUID("00000000-0000-7000-8000-0000000e0021")
SSID = uuid.UUID("00000000-0000-7000-8000-0000000e0031")
SETTINGS = Settings.model_construct(env="dev")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def no_limit(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", no_limit)
    monkeypatch.setattr(agents, "_key", lambda settings=None: Settings().negotiation_enc_key.get_secret_value())
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{SELLER}', 'seller@a.test'), ('{BUYER}', 'buyer@a.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{SELLER_ACC}', 'individual', '{SELLER}', 'Seller', 'AL'), ('{BUYER_ACC}', 'individual', '{BUYER}', 'Buyer', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9998, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_negotiable, location_id, status, published_at, attributes)
      SELECT '{LID}', '{SELLER_ACC}', '{SELLER}', 'owner', 'real_estate', c.id, 'sale', 9998, 'AL', 'Flat in Blloku',
        'Nice flat', 'en', 12000000, 'EUR', 12000000, true, l.id, 'active', now(), '{{}}'
        FROM catalog.categories c, geo.locations l WHERE c.path = 'real_estate.residential.apartments'
         AND l.country_code = 'AL' LIMIT 1;
      INSERT INTO listing.stats (listing_id) VALUES ('{LID}') ON CONFLICT DO NOTHING;
      INSERT INTO search.saved_searches (id, account_id, name, structured_query) VALUES
        ('{SSID}', '{BUYER_ACC}', 'Flats in Tirana', '{{"sector": "real_estate"}}');
    """)
    yield sess
    sess.rollback()
    sess.close()


def play(nid, limit=60):
    """What the worker does: whenever an offer lands, the other side's agent moves."""
    for _ in range(limit):
        n = run(service.view(ctx(SELLER, SELLER_ACC), nid))
        if n["status"] != "open" or n["pending_offer_id"]:
            return n
        to_move = "seller" if n["last_side"] == "buyer" else "buyer"
        if run(service.agent_step(SETTINGS, nid, to_move)) in {"skip", "not_our_turn"}:
            return n
    return run(service.view(ctx(SELLER, SELLER_ACC), nid))


def test_agents_meet_inside_both_limits_and_both_people_confirm(s) -> None:
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                                 agents.ListingAgentIn(floor_amount=10_500_000, strategy="balanced")))
    hunt = run(agents.create_hunt(SETTINGS, ctx(BUYER, BUYER_ACC),
                                  agents.HuntIn(saved_search_id=SSID, max_amount=11_000_000, opening_discount_pct=12)))
    assert run(agents.hunt_matched(SETTINGS, hunt["id"], LID)) == "opened"
    nid = s.run(f"SELECT id FROM negotiation.negotiations WHERE listing_id = '{LID}'")
    first = s.run(f"SELECT amount FROM negotiation.offers WHERE negotiation_id = '{nid}' ORDER BY created_at LIMIT 1")
    assert first == "10560000"  # 12% under the asking price
    n = play(uuid.UUID(nid))
    assert n["status"] == "open" and n["pending_offer_id"], n["timeline"]
    price = next(o["amount"] for o in n["offers"] if o["id"] == n["pending_offer_id"])
    assert 10_500_000 <= price <= 11_000_000  # inside the seller's floor and the buyer's budget
    assert all(o["amount"] <= 12_000_000 for o in n["offers"])
    assert s.run(f"SELECT count(*) FROM deal.deals WHERE negotiation_id = '{nid}'") == "0"
    # each person sees it as waiting for them; the deal opens only after both confirm
    assert run(service.my_negotiations(ctx(BUYER, BUYER_ACC)))[0]["needs_me"] is True
    assert run(service.confirm(ctx(BUYER, BUYER_ACC), uuid.UUID(nid), "confirm"))["status"] == "awaiting_confirmation"
    assert run(service.my_negotiations(ctx(BUYER, BUYER_ACC)))[0]["needs_me"] is False
    out = run(service.confirm(ctx(SELLER, SELLER_ACC), uuid.UUID(nid), "confirm"))
    assert out["status"] == "accepted" and out["deal_id"]
    # the two people take it from here: their reply assistants pause in the chat and a "price agreed" line appears
    conv = s.run(f"SELECT conversation_id FROM negotiation.negotiations WHERE id = '{nid}'")
    assert s.run(f"SELECT bool_and(agent_paused) FROM messaging.participants WHERE conversation_id = '{conv}'") == "t"
    line = s.run(f"SELECT payload->>'amount' FROM messaging.messages WHERE conversation_id = '{conv}' AND kind = 'agreement' "
                 "AND sent_by = 'system'")
    assert line == str(price)
    assert s.run(f"SELECT agreed_amount FROM negotiation.negotiations WHERE id = '{nid}'") == str(price)
    events = s.run(f"SELECT string_agg(DISTINCT event_type, ',') FROM core.outbox_events WHERE aggregate_id = '{nid}'")
    assert "negotiation.confirmation_needed" in events and "negotiation.agreed" in events


def test_no_overlap_means_no_deal(s) -> None:
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                                 agents.ListingAgentIn(floor_amount=11_800_000, strategy="firm")))
    hunt = run(agents.create_hunt(SETTINGS, ctx(BUYER, BUYER_ACC),
                                  agents.HuntIn(saved_search_id=SSID, max_amount=10_000_000, opening_discount_pct=20)))
    assert run(agents.hunt_matched(SETTINGS, hunt["id"], LID)) == "opened"
    nid = s.run(f"SELECT id FROM negotiation.negotiations WHERE listing_id = '{LID}'")
    n = play(uuid.UUID(nid))
    assert n["pending_offer_id"] is None
    assert all(o["amount"] <= 10_000_000 for o in n["offers"] if o["from_side"] == "buyer")
    assert all(o["amount"] >= 11_800_000 for o in n["offers"] if o["from_side"] == "seller")


def test_declining_stops_the_agents_and_reopens_talks(s) -> None:
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID, agents.ListingAgentIn(floor_amount=10_000_000)))
    hunt = run(agents.create_hunt(SETTINGS, ctx(BUYER, BUYER_ACC),
                                  agents.HuntIn(saved_search_id=SSID, max_amount=11_500_000, strategy="flexible")))
    run(agents.hunt_matched(SETTINGS, hunt["id"], LID))
    nid = uuid.UUID(s.run(f"SELECT id FROM negotiation.negotiations WHERE listing_id = '{LID}'"))
    assert play(nid)["pending_offer_id"]
    assert run(service.confirm(ctx(SELLER, SELLER_ACC), nid, "decline"))["status"] == "declined"
    n = run(service.view(ctx(BUYER, BUYER_ACC), nid))
    assert n["status"] == "open" and n["pending_offer_id"] is None and n["seller_mode"] == "manual"
    with pytest.raises(Conflict):
        run(service.confirm(ctx(BUYER, BUYER_ACC), nid, "confirm"))


def test_hunts_respect_budget_reach_and_ownership(s) -> None:
    assert agents.plan_opening(12_000_000, 11_000_000, 1200) == (10_560_000, 11_000_000)
    assert agents.plan_opening(12_000_000, 20_000_000, 0) == (12_000_000, 12_000_000)  # never above the asking price
    assert agents.plan_opening(20_000_000, 10_000_000, 1200) is None  # far out of reach: don't bother the seller
    with pytest.raises(Forbidden):
        run(agents.set_listing_agent(SETTINGS, ctx(BUYER, BUYER_ACC), LID, agents.ListingAgentIn(floor_amount=1)))
    with pytest.raises(ValidationFailed):
        run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID, agents.ListingAgentIn(floor_amount=13_000_000)))
    out = run(agents.listing_agent(ctx(SELLER, SELLER_ACC), LID))
    assert out["active"] is False and "reservation_amount_enc" not in out


def test_owner_report_lists_every_offer_with_the_best_and_lowest(s) -> None:
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID, agents.ListingAgentIn(floor_amount=10_500_000)))
    hunt = run(agents.create_hunt(SETTINGS, ctx(BUYER, BUYER_ACC),
                                  agents.HuntIn(saved_search_id=SSID, max_amount=11_000_000, opening_discount_pct=12)))
    run(agents.hunt_matched(SETTINGS, hunt["id"], LID))
    nid = uuid.UUID(s.run(f"SELECT id FROM negotiation.negotiations WHERE listing_id = '{LID}'"))
    n = play(nid)
    buyer_offers = [o["amount"] for o in n["offers"] if o["from_side"] == "buyer"]
    seller_offers = [o["amount"] for o in n["offers"] if o["from_side"] == "seller"]
    report = run(agents.listing_agent(ctx(SELLER, SELLER_ACC), LID))["report"]
    assert report["highest_offer"] == max(buyer_offers) and report["lowest_offer"] == min(buyer_offers)
    row = report["negotiations"][0]
    assert row["counterpart_name"] == "Buyer" and row["offers"] == len(n["offers"]) and row["my_last_offer"] == seller_offers[-1]
    mine = run(agents.my_hunts(ctx(BUYER, BUYER_ACC)))[0]
    assert mine["negotiations_total"] == 1 and mine["best_price"] == seller_offers[-1]
    with pytest.raises(Forbidden):  # only the listing's owner reads it
        run(agents.listing_agent(ctx(BUYER, BUYER_ACC), LID))


def test_agent_waits_the_reply_delay_and_never_accepts_alone(s) -> None:
    assert "auto_accept" not in service.MandateIn.model_fields  # no way to let an agent close a deal
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                                 agents.ListingAgentIn(floor_amount=10_500_000, reply_delay_minutes=30)))
    hunt = run(agents.create_hunt(SETTINGS, ctx(BUYER, BUYER_ACC),
                                  agents.HuntIn(saved_search_id=SSID, max_amount=11_000_000)))
    run(agents.hunt_matched(SETTINGS, hunt["id"], LID))
    nid = uuid.UUID(s.run(f"SELECT id FROM negotiation.negotiations WHERE listing_id = '{LID}'"))
    assert run(service.agent_step(SETTINGS, nid, "seller")) == "scheduled"
    assert s.run(f"SELECT reply_delay_minutes FROM negotiation.mandates WHERE negotiation_id = '{nid}' AND side = 'seller'") == "30"
    assert s.run(f"SELECT next_step_at > now() + interval '29 minutes' FROM negotiation.mandates WHERE negotiation_id = '{nid}' "
                 "AND side = 'seller'") == "t"
    assert run(service.agent_step(SETTINGS, nid, "seller")) == "scheduled"  # still waiting, nothing sent
    assert s.run(f"SELECT count(*) FROM negotiation.offers WHERE negotiation_id = '{nid}'") == "1"
    s.run(f"UPDATE negotiation.mandates SET next_step_at = now() - interval '1 minute' WHERE negotiation_id = '{nid}'")
    assert run(service.agent_step(SETTINGS, nid, "seller")) in {"counter", "escalate", "request_approval"}
    assert s.run(f"SELECT next_step_at IS NULL FROM negotiation.mandates WHERE negotiation_id = '{nid}' AND side = 'seller'") == "t"
    assert s.run("SELECT count(*) FROM negotiation.mandates WHERE auto_accept") == "0"


def test_the_bar_lists_my_listings_with_their_agents_and_never_the_lowest_price(s) -> None:
    rows = run(agents.my_listing_agents(ctx(SELLER, SELLER_ACC)))
    assert [str(r["id"]) for r in rows] == [str(LID)] and rows[0]["agent_status"] is None and rows[0]["floor_set"] is False
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                                 agents.ListingAgentIn(floor_amount=10_000_000, first_step_amount=100_000,
                                                       min_step_amount=50_000, reply_delay_minutes=15)))
    r = run(agents.my_listing_agents(ctx(SELLER, SELLER_ACC)))[0]
    assert (r["agent_status"], r["first_step_amount"], r["min_step_amount"], r["reply_delay_minutes"], r["floor_set"]) == \
        ("active", 100_000, 50_000, 15, True)
    with pytest.raises(ValidationFailed):  # the first drop is the biggest one
        run(agents.set_listing_agent(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                                     agents.ListingAgentIn(floor_amount=10_000_000, first_step_amount=10_000, min_step_amount=50_000)))
    assert not any("reservation" in k or "floor_amount" in k for k in r), "the lowest price stays sealed"
    assert run(agents.my_listing_agents(ctx(BUYER, BUYER_ACC))) == [], "only the account's own listings"
