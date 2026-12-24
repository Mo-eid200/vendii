"""Agents that negotiate for people who are not online.

* Seller agent (per listing): every offer on the listing is answered inside the seller's sealed floor.
* Buyer hunt (per saved search): when a matching listing appears, an agent opens a negotiation below the asking
  price and works up to the buyer's sealed budget, never above the asking price.
* Neither agent closes a deal alone: when the agents meet on a price, both people are asked to confirm
  (see service._agree). Floors and budgets are sealed (AES-GCM) and only opened inside the engine.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings, get_settings
from vendii.core import db, security
from vendii.core.context import Actor, RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.ids import uuid7
from vendii.core.logging import log
from vendii.core.outbox import audit, emit
from vendii.core.platform_settings import setting_int
from vendii.modules.billing import quota
from vendii.modules.negotiation import engine

Strategy = Literal["firm", "balanced", "flexible"]


def _key(settings: Settings | None = None) -> str:
    return (settings or get_settings()).negotiation_enc_key.get_secret_value()


async def store_mandate(conn: AsyncConnection, nid: uuid.UUID, m: dict[str, Any]) -> uuid.UUID | None:
    """m: side, account_id, user_id, reservation, opening, strategy, min_step. Seals the reservation.
    Counts one agent negotiation on the account's plan; None (nothing stored) when the allowance is used up."""
    engine.Mandate(side=m["side"], reservation=m["reservation"], opening=m["opening"], beta=engine.beta_for(m["strategy"]))
    if not await quota.consume(conn, m["account_id"], "agent_negotiations", ref=f"negotiation:{nid}:{m['side']}"):
        log.info(f"agent_quota_used_up negotiation_id={nid} side={m['side']}")
        return None
    mid = uuid7()
    await db.execute(
        conn,
        "INSERT INTO negotiation.mandates (id, negotiation_id, account_id, side, granted_by_user_id, reservation_amount_enc, "
        "opening_amount, strategy, concession_beta, min_step_amount, auto_accept, reply_delay_minutes) VALUES (:id, :n, :a, "
        ":s, :u, :enc, :open, :strat, :beta, :step, false, :delay) ON CONFLICT (negotiation_id, side) DO NOTHING",
        {"id": mid, "n": nid, "a": m["account_id"], "s": m["side"], "u": m["user_id"],
         "enc": security.seal_amount(_key(), m["reservation"], context=str(mid)), "open": m["opening"],
         "strat": m["strategy"], "beta": engine.beta_for(m["strategy"]), "step": m.get("min_step", 0),
         "delay": m.get("reply_delay", 0)})
    await db.execute(conn, f"UPDATE negotiation.negotiations SET {m['side']}_mode = 'agent' WHERE id = :n", {"n": nid})
    return mid


# --- seller agent on a listing ----------------------------------------------------------------------------------

# The seller's report: every negotiation on the listing, with the buyer's best and lowest offers and the seller side's
# latest answer, best offer first. Only the listing's owner reads it (listing_agent checks that).
LISTING_REPORT_SQL = """
SELECT n.id, n.status, n.round, n.max_rounds, n.agreed_amount, n.currency, n.seller_mode, n.opened_at,
       b.display_name AS counterpart_name, n.buyer_account_id,
       (SELECT max(o.amount) FROM negotiation.offers o WHERE o.negotiation_id = n.id AND o.from_side = 'buyer') AS best_offer,
       (SELECT min(o.amount) FROM negotiation.offers o WHERE o.negotiation_id = n.id AND o.from_side = 'buyer') AS lowest_offer,
       (SELECT o.amount FROM negotiation.offers o WHERE o.negotiation_id = n.id AND o.from_side = 'seller'
         ORDER BY o.created_at DESC, o.id DESC LIMIT 1) AS my_last_offer,
       (SELECT count(*) FROM negotiation.offers o WHERE o.negotiation_id = n.id) AS offers
  FROM negotiation.negotiations n
  JOIN identity.accounts b ON b.id = n.buyer_account_id
 WHERE n.listing_id = :l
 ORDER BY best_offer DESC NULLS LAST, n.opened_at DESC
 LIMIT 50
"""

class ListingAgentIn(BaseModel):
    floor_amount: int = Field(gt=0, description="lowest price you accept; sealed, never shown to anyone")
    strategy: Strategy = "balanced"
    min_step_amount: int = Field(default=0, ge=0, description="the smallest drop at a time")
    first_step_amount: int = Field(default=0, ge=0, description="the first drop; later drops shrink to the smallest")
    reply_delay_minutes: int = Field(default=0, ge=0, le=1440)


async def _own_listing(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    row = await db.fetch_one(conn, "SELECT id, account_id, managed_by_account_id, price_amount, price_currency, status "
                                   "FROM listing.listings WHERE id = :id AND deleted_at IS NULL", {"id": listing_id})
    if row is None:
        raise NotFound("listing not found")
    if acc not in {row["account_id"], row["managed_by_account_id"]}:
        raise Forbidden("this is not your listing")
    from vendii.modules.listing.service import require_handler

    await require_handler(conn, ctx, listing_id)
    return row


async def set_listing_agent(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: ListingAgentIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        row = await _own_listing(conn, ctx, listing_id)
        if not row["price_amount"]:
            raise ValidationFailed("set a price on the listing first", code="needs_price")
        if body.floor_amount > row["price_amount"]:
            raise ValidationFailed("the lowest price cannot be above the asking price", code="floor_above_price")
        if body.first_step_amount and body.min_step_amount and body.first_step_amount < body.min_step_amount:
            raise ValidationFailed("the first drop cannot be smaller than the smallest drop", code="first_step_below_min")
        await quota.require(conn, row["account_id"], "agent_negotiations")
        await db.execute(
            conn,
            "INSERT INTO negotiation.listing_agents (listing_id, account_id, granted_by_user_id, reservation_amount_enc, "
            "strategy, min_step_amount, first_step_amount, reply_delay_minutes, status) "
            "VALUES (:l, :a, :u, :enc, :s, :step, :first, :delay, 'active') "
            "ON CONFLICT (listing_id) DO UPDATE SET reservation_amount_enc = EXCLUDED.reservation_amount_enc, "
            "strategy = EXCLUDED.strategy, min_step_amount = EXCLUDED.min_step_amount, "
            "first_step_amount = EXCLUDED.first_step_amount, status = 'active', "
            "reply_delay_minutes = EXCLUDED.reply_delay_minutes, granted_by_user_id = EXCLUDED.granted_by_user_id",
            {"l": listing_id, "a": row["account_id"], "u": ctx.actor.require_user(),
             "enc": security.seal_amount(_key(settings), body.floor_amount, context=f"listing-agent:{listing_id}"),
             "s": body.strategy, "step": body.min_step_amount, "first": body.first_step_amount,
             "delay": body.reply_delay_minutes})
        # Negotiations already running on this listing get the agent too.
        running = await db.fetch_all(conn, "SELECT id FROM negotiation.negotiations WHERE listing_id = :l AND status = 'open' "
                                           "AND seller_mode <> 'agent' AND pending_offer_id IS NULL", {"l": listing_id})
        for r in running:
            if await attach_listing_agent(conn, r["id"], listing_id, row["price_amount"]):
                await emit(conn, ctx, event_type="negotiation.agent_enabled", aggregate_type="negotiation",
                           aggregate_id=r["id"], payload={"side": "seller"})
        await audit(conn, ctx, action="listing.agent_set", target_type="listing", target_id=listing_id,
                    after={"strategy": body.strategy})
    return await listing_agent(ctx, listing_id)


async def listing_agent(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        await _own_listing(conn, ctx, listing_id)
        a = await db.fetch_one(conn, "SELECT strategy, min_step_amount, reply_delay_minutes, status, negotiations_started, "
                                     "updated_at FROM negotiation.listing_agents WHERE listing_id = :l", {"l": listing_id})
        offers = await db.fetch_all(conn, LISTING_REPORT_SQL, {"l": listing_id})
        size = await setting_int(conn, "negotiation.report_size", 5, lo=3, hi=10)
        chats = {str(r["buyer_account_id"]): r for r in await db.fetch_all(
            conn, "SELECT d.buyer_account_id, d.conversation_id, (a.paused_at IS NOT NULL) AS taken_over "
                  "FROM integrations.qpip_deals d LEFT JOIN integrations.qpip_deal_agent a ON a.deal_key = d.deal_key "
                  "WHERE d.listing_id = :l", {"l": listing_id})}
    seen = [r for r in offers if r["best_offer"] is not None]
    # The best offers first, one per buyer, with whether the seller already continues with that buyer personally.
    best = [{**r, "chat": chats.get(str(r["buyer_account_id"]))} for r in seen[:size]]
    report = {"negotiations": offers, "best": best, "size": size,
              "highest_offer": max((r["best_offer"] for r in seen), default=None),
              "lowest_offer": min((r["lowest_offer"] for r in seen), default=None)}
    return {"active": bool(a and a["status"] == "active"), **(a or {}), "report": report}


async def my_listing_agents(ctx: RequestContext) -> list[dict[str, Any]]:
    """The account's open listings (as the owner or the managing broker) with how each one's agent is set: for the
    messages bar's gear. The lowest price is sealed and never comes back; `floor_set` only says there is one."""
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        return await db.fetch_all(
            conn, "SELECT l.id, l.title, l.public_code, l.price_amount, l.price_currency, l.price_negotiable AS negotiable, "
                  "a.status AS agent_status, a.strategy, a.min_step_amount, a.first_step_amount, a.reply_delay_minutes, "
                  "COALESCE(a.negotiations_started, 0) AS negotiations_started, a.listing_id IS NOT NULL AS floor_set "
                  "FROM listing.listings l LEFT JOIN negotiation.listing_agents a ON a.listing_id = l.id "
                  "WHERE (l.account_id = :a OR l.managed_by_account_id = :a) AND l.deleted_at IS NULL "
                  "AND l.status IN ('active', 'reserved', 'under_offer') AND l.sector_key <> 'jobs' "
                  "ORDER BY (a.status = 'active') DESC NULLS LAST, l.created_at DESC LIMIT 100", {"a": acc})


async def stop_listing_agent(ctx: RequestContext, listing_id: uuid.UUID) -> None:
    async with db.transaction(ctx) as conn:
        await _own_listing(conn, ctx, listing_id)
        await db.execute(conn, "UPDATE negotiation.listing_agents SET status = 'paused' WHERE listing_id = :l", {"l": listing_id})


async def attach_listing_agent(conn: AsyncConnection, nid: uuid.UUID, listing_id: uuid.UUID, list_price: int | None) -> bool:
    a = await db.fetch_one(conn, "SELECT * FROM negotiation.listing_agents WHERE listing_id = :l AND status = 'active'",
                           {"l": listing_id})
    if a is None or not list_price:
        return False
    floor = security.open_amount(_key(), bytes(a["reservation_amount_enc"]), context=f"listing-agent:{listing_id}")
    mid = await store_mandate(conn, nid, {"side": "seller", "account_id": a["account_id"], "user_id": a["granted_by_user_id"],
                                    "reservation": floor, "opening": max(list_price, floor), "strategy": a["strategy"],
                                    "min_step": a["min_step_amount"], "reply_delay": a["reply_delay_minutes"]})
    del floor
    if mid is None:  # allowance used up: the seller negotiates this one by hand (they were notified)
        return False
    await db.execute(conn, "UPDATE negotiation.listing_agents SET negotiations_started = negotiations_started + 1 "
                           "WHERE listing_id = :l", {"l": listing_id})
    return True


# --- buyer hunts ------------------------------------------------------------------------------------------------

class HuntIn(BaseModel):
    saved_search_id: uuid.UUID
    max_amount: int = Field(gt=0, description="most you pay; sealed, never shown to anyone")
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    opening_discount_pct: float = Field(default=12, ge=0, le=50)
    strategy: Strategy = "balanced"
    max_open: int = Field(default=3, ge=1, le=10)
    reply_delay_minutes: int = Field(default=0, ge=0, le=1440)


class HuntPatch(BaseModel):
    status: Literal["active", "paused", "ended"] | None = None
    strategy: Strategy | None = None
    max_amount: int | None = Field(default=None, gt=0)
    reply_delay_minutes: int | None = Field(default=None, ge=0, le=1440)


HUNT_COLS = ("h.id, h.saved_search_id, s.name AS search_name, s.natural_query, h.currency, h.opening_discount_bps, "
             "h.strategy, h.max_open, h.status, h.negotiations_started, h.created_at, h.reply_delay_minutes, "
             "(SELECT count(*) FROM negotiation.negotiations n WHERE n.hunt_id = h.id AND n.status = 'open') AS open_now, "
             "(SELECT count(*) FROM negotiation.negotiations n WHERE n.hunt_id = h.id AND n.status = 'agreed') AS agreed, "
             # The report for the buyer: the sellers' latest prices across this hunt's negotiations, best first.
             "(SELECT min(x.amount) FROM (SELECT (SELECT o.amount FROM negotiation.offers o WHERE o.negotiation_id = n.id "
             "AND o.from_side = 'seller' ORDER BY o.created_at DESC, o.id DESC LIMIT 1) AS amount "
             "FROM negotiation.negotiations n WHERE n.hunt_id = h.id) x) AS best_price, "
             "(SELECT max(x.amount) FROM (SELECT (SELECT o.amount FROM negotiation.offers o WHERE o.negotiation_id = n.id "
             "AND o.from_side = 'seller' ORDER BY o.created_at DESC, o.id DESC LIMIT 1) AS amount "
             "FROM negotiation.negotiations n WHERE n.hunt_id = h.id) x) AS highest_price, "
             "(SELECT count(*) FROM negotiation.negotiations n WHERE n.hunt_id = h.id) AS negotiations_total")


async def create_hunt(settings: Settings, ctx: RequestContext, body: HuntIn) -> dict[str, Any]:
    acc, user = ctx.actor.require_account(), ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        if not await db.fetch_val(conn, "SELECT 1 FROM search.saved_searches WHERE id = :s AND account_id = :a AND is_active",
                                  {"s": body.saved_search_id, "a": acc}):
            raise NotFound("saved search not found")
        if await db.fetch_val(conn, "SELECT 1 FROM negotiation.hunts WHERE saved_search_id = :s AND status <> 'ended'",
                              {"s": body.saved_search_id}):
            raise Conflict("this search already has an agent", code="hunt_exists")
        await quota.require(conn, acc, "agent_negotiations")
        hid = uuid7()
        cap = await setting_int(conn, "negotiation.hunt_max_open", 3, lo=1, hi=10)
        await db.execute(
            conn,
            "INSERT INTO negotiation.hunts (id, account_id, user_id, saved_search_id, currency, max_amount_enc, "
            "opening_discount_bps, strategy, max_open, reply_delay_minutes) VALUES (:id, :a, :u, :s, :c, :enc, :d, :st, :mo, "
            ":delay) "
            "ON CONFLICT (saved_search_id) DO UPDATE SET status = 'active', max_amount_enc = EXCLUDED.max_amount_enc, "
            "opening_discount_bps = EXCLUDED.opening_discount_bps, strategy = EXCLUDED.strategy, max_open = EXCLUDED.max_open, "
            "currency = EXCLUDED.currency, reply_delay_minutes = EXCLUDED.reply_delay_minutes",
            {"id": hid, "a": acc, "u": user, "s": body.saved_search_id, "c": body.currency.upper(),
             "enc": security.seal_amount(_key(settings), body.max_amount, context=f"hunt:{body.saved_search_id}"),
             "d": round(body.opening_discount_pct * 100), "st": body.strategy, "mo": min(body.max_open, cap),
             "delay": body.reply_delay_minutes})
        hid = await db.fetch_val(conn, "SELECT id FROM negotiation.hunts WHERE saved_search_id = :s", {"s": body.saved_search_id})
        await emit(conn, ctx, event_type="hunt.started", aggregate_type="hunt", aggregate_id=hid,
                   payload={"saved_search_id": str(body.saved_search_id)})
        await audit(conn, ctx, action="hunt.create", target_type="hunt", target_id=hid, after={"strategy": body.strategy})
        return await db.fetch_one(conn, f"SELECT {HUNT_COLS} FROM negotiation.hunts h JOIN search.saved_searches s "  # type: ignore[return-value]
                                        "ON s.id = h.saved_search_id WHERE h.id = :id", {"id": hid})


async def my_hunts(ctx: RequestContext) -> list[dict[str, Any]]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        return await db.fetch_all(conn, f"SELECT {HUNT_COLS} FROM negotiation.hunts h JOIN search.saved_searches s "
                                        "ON s.id = h.saved_search_id WHERE h.account_id = :a AND h.status <> 'ended' "
                                        "ORDER BY h.created_at DESC", {"a": acc})


async def update_hunt(settings: Settings, ctx: RequestContext, hunt_id: uuid.UUID, patch: HuntPatch) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        h = await db.fetch_one(conn, "SELECT * FROM negotiation.hunts WHERE id = :id AND account_id = :a FOR UPDATE",
                               {"id": hunt_id, "a": acc})
        if h is None:
            raise NotFound("hunt not found")
        sets: dict[str, Any] = {}
        if patch.status:
            sets["status"] = patch.status
        if patch.strategy:
            sets["strategy"] = patch.strategy
        if patch.reply_delay_minutes is not None:
            sets["reply_delay_minutes"] = patch.reply_delay_minutes
        if patch.max_amount:
            sets["max_amount_enc"] = security.seal_amount(_key(settings), patch.max_amount,
                                                          context=f"hunt:{h['saved_search_id']}")
        if sets:
            await db.execute(conn, "UPDATE negotiation.hunts SET " + ", ".join(f"{k} = :{k}" for k in sets) + " WHERE id = :id",
                             {**sets, "id": hunt_id})
        if patch.status == "active" and h["status"] != "active":
            await emit(conn, ctx, event_type="hunt.started", aggregate_type="hunt", aggregate_id=hunt_id, payload={})
        return await db.fetch_one(conn, f"SELECT {HUNT_COLS} FROM negotiation.hunts h JOIN search.saved_searches s "  # type: ignore[return-value]
                                        "ON s.id = h.saved_search_id WHERE h.id = :id", {"id": hunt_id})


def plan_opening(list_price: int, budget: int, discount_bps: int) -> tuple[int, int] | None:
    """(opening, reservation) for a buyer agent, or None when the listing is out of reach.

    Never above the asking price; open `discount` below it; skip listings more than 30% above the budget,
    where an offer would only annoy the seller.
    """
    reservation = min(budget, list_price)
    if budget * 10 < list_price * 7:
        return None
    opening = min(round(list_price * (10_000 - discount_bps) / 10_000 / 100) * 100, reservation)
    return max(opening, 100), reservation


async def hunt_matched(settings: Settings, hunt_id: uuid.UUID, listing_id: uuid.UUID) -> str:
    """Open a negotiation for this hunt on this listing, if the hunt has room and the listing is in reach."""
    from vendii.modules.negotiation.service import OpenIn, open_negotiation

    async with db.engine().begin() as conn:
        h = await db.fetch_one(conn, "SELECT * FROM negotiation.hunts WHERE id = :id AND status = 'active'", {"id": hunt_id})
        if h is None:
            return "inactive"
        open_now = await db.fetch_val(conn, "SELECT count(*) FROM negotiation.negotiations WHERE hunt_id = :h AND status = 'open'",
                                      {"h": hunt_id})
        if open_now >= h["max_open"]:
            return "full"
        if await quota.remaining(conn, h["account_id"], "agent_negotiations") == 0:
            await quota.alert(conn, h["account_id"], "agent_negotiations",
                              await db.fetch_val(conn, "SELECT date_trunc('month', now() AT TIME ZONE 'UTC')::date"))
            return "quota"
        lst = await db.fetch_one(conn, "SELECT account_id, price_amount, price_currency, price_negotiable, status "
                                       "FROM listing.listings WHERE id = :id", {"id": listing_id})
        if lst is None or lst["status"] != "active" or not lst["price_amount"] or not lst["price_negotiable"] \
                or lst["price_currency"] != h["currency"] or lst["account_id"] == h["account_id"]:
            return "not_eligible"
        if await db.fetch_val(conn, "SELECT 1 FROM negotiation.negotiations WHERE listing_id = :l AND buyer_account_id = :b",
                              {"l": listing_id, "b": h["account_id"]}):
            return "already_talking"
        budget = security.open_amount(_key(settings), bytes(h["max_amount_enc"]), context=f"hunt:{h['saved_search_id']}")
        plan = plan_opening(lst["price_amount"], budget, h["opening_discount_bps"])
        del budget
    if plan is None:
        return "out_of_reach"
    opening, reservation = plan
    ctx = RequestContext(actor=Actor(kind="agent", user_id=h["user_id"], account_id=h["account_id"]),
                         trace_id=f"hunt-{hunt_id}", country="AL")
    try:
        await open_negotiation(ctx, OpenIn(listing_id=listing_id, amount=opening,
                                           message="Hello! This offer comes from my VENDII AI assistant. It negotiates "
                                                   "for me, and I confirm any final price myself."),
                               hunt_id=hunt_id,
                               buyer_mandate={"side": "buyer", "account_id": h["account_id"], "user_id": h["user_id"],
                                              "reservation": reservation, "opening": opening, "strategy": h["strategy"],
                                              "reply_delay": h["reply_delay_minutes"]})
    except (Conflict, NotFound, ValidationFailed, Forbidden) as exc:
        log.info(f"hunt_skip hunt_id={hunt_id} listing_id={listing_id} reason={exc}")
        return "skipped"
    async with db.engine().begin() as conn:
        await db.execute(conn, "UPDATE negotiation.hunts SET negotiations_started = negotiations_started + 1 WHERE id = :id",
                         {"id": hunt_id})
    return "opened"


async def hunt_scan(settings: Settings, hunt_id: uuid.UUID) -> list[str]:
    """When a hunt starts, look at what is already listed (best matches first) and open up to its limit."""
    from vendii.modules.catalog.service import filterable_attributes
    from vendii.modules.search.query import SearchQuery, build, parse_attr_params, seller_param

    async with db.engine().begin() as conn:
        row = await db.fetch_one(conn, "SELECT h.max_open, h.account_id, s.structured_query AS p FROM negotiation.hunts h "
                                       "JOIN search.saved_searches s ON s.id = h.saved_search_id "
                                       "WHERE h.id = :id AND h.status = 'active'", {"id": hunt_id})
        if row is None:
            return []
        p = row["p"]
        ranges, options, flags = parse_attr_params(p)
        q = SearchQuery(country=p.get("country", "AL"), q=p.get("q"), sector=p.get("sector"), category_path=p.get("category"),
                        transaction_type=p.get("tx"), location_path=p.get("location"), ranges=ranges, options=options,
                        flags=flags, seller=seller_param(p.get("seller")), limit=row["max_open"] * 4)
        built = build(q, await filterable_attributes(conn))
        found = await db.fetch_all(conn, built.sql, built.params)
    out = []
    for r in found:
        lid = r.get("listing_id") or r.get("id")
        if lid is None:
            continue
        res = await hunt_matched(settings, hunt_id, uuid.UUID(str(lid)))
        out.append(res)
        if res in {"full", "quota"}:
            break
    return out
