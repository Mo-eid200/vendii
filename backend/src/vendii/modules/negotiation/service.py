"""Negotiations: humans and/or agents exchange offers on a listing; agreement opens a deal.

Concurrency: every write locks the negotiation row (FOR UPDATE), so two offers or an offer and
an accept can never interleave. Rounds are per side and enforced by UNIQUE(negotiation, round, side).
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db, security
from vendii.core.context import Actor, RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.ids import uuid7
from vendii.core.outbox import audit, emit
from vendii.core.platform_settings import setting_int
from vendii.modules.deal import service as deals
from vendii.modules.negotiation import engine


class OpenIn(BaseModel):
    listing_id: uuid.UUID
    amount: int = Field(gt=0)
    terms: dict[str, Any] = Field(default_factory=dict)
    message: str | None = Field(default=None, max_length=1000)


class OfferIn(BaseModel):
    amount: int = Field(gt=0)
    terms: dict[str, Any] = Field(default_factory=dict)
    final: bool = False


class MandateIn(BaseModel):
    reservation_amount: int = Field(gt=0, description="never shown to anyone, never leaves the engine")
    opening_amount: int = Field(gt=0)
    strategy: Literal["firm", "balanced", "flexible"] = "balanced"
    min_step_amount: int = Field(default=0, ge=0)
    auto_accept: bool = False


async def _lock(conn: AsyncConnection, negotiation_id: uuid.UUID) -> dict[str, Any]:
    n = await db.fetch_one(conn, "SELECT * FROM negotiation.negotiations WHERE id = :id FOR UPDATE", {"id": negotiation_id})
    if n is None:
        raise NotFound("negotiation not found")
    return n


def _side(n: dict[str, Any], account: uuid.UUID | None) -> Literal["buyer", "seller"]:
    if account == n["buyer_account_id"]:
        return "buyer"
    if account == n["seller_account_id"]:
        return "seller"
    raise Forbidden("you are not part of this negotiation")


async def _timeline(conn: AsyncConnection, nid: uuid.UUID, event: str, side: str | None, kind: str,
                    offer_id: uuid.UUID | None = None, data: dict[str, Any] | None = None) -> None:
    await db.execute(conn, "INSERT INTO negotiation.timeline (negotiation_id, event, actor_side, actor_kind, offer_id, data) "
                           "VALUES (:n, :e, :s, :k, :o, CAST(:d AS jsonb))",
                     {"n": nid, "e": event, "s": side, "k": kind, "o": offer_id, "d": db.jsonb(data or {})})


async def open_negotiation(ctx: RequestContext, body: OpenIn) -> dict[str, Any]:
    from vendii.modules.messaging.service import StartIn, start_listing_conversation

    buyer = ctx.actor.require_account()
    conv = await start_listing_conversation(ctx, StartIn(
        listing_id=body.listing_id, body=body.message or "I'd like to make an offer.",
        client_message_id=f"neg-open-{uuid7()}"))
    async with db.transaction(ctx) as conn:
        listing = await db.fetch_one(conn, "SELECT account_id, price_amount, price_currency, price_negotiable, status "
                                           "FROM listing.listings WHERE id = :id FOR SHARE", {"id": body.listing_id})
        if listing is None or listing["status"] not in {"active", "under_offer"}:
            raise NotFound("listing not available")
        if not listing["price_negotiable"] and listing["price_amount"] and body.amount < listing["price_amount"]:
            raise ValidationFailed("the price of this listing is fixed", code="price_fixed")
        if await db.fetch_val(conn, "SELECT 1 FROM negotiation.negotiations WHERE listing_id = :l AND buyer_account_id = :b "
                                    "AND status = 'open'", {"l": body.listing_id, "b": buyer}):
            raise Conflict("you already have an open negotiation for this listing", code="negotiation_open")
        nid = uuid7()
        await db.execute(
            conn,
            "INSERT INTO negotiation.negotiations (id, listing_id, conversation_id, buyer_account_id, seller_account_id, "
            "currency, list_amount, max_rounds, deadline_at) VALUES (:id, :l, :c, :b, :s, :cur, :list, :rounds, "
            "now() + interval '7 days')",
            {"id": nid, "l": body.listing_id, "c": conv["conversation_id"], "b": buyer, "s": listing["account_id"],
             "cur": listing["price_currency"] or "EUR", "list": listing["price_amount"],
             "rounds": await setting_int(conn, "negotiation.default_max_rounds", 12, lo=1, hi=50)})
        await _timeline(conn, nid, "opened", "buyer", "human")
        offer = await _make_offer(conn, ctx, nid, "buyer", body.amount, body.terms, made_by="human")
        await db.execute(conn, "UPDATE listing.stats SET offers = offers + 1 WHERE listing_id = :l", {"l": body.listing_id})
    return {"negotiation_id": nid, "conversation_id": conv["conversation_id"], "offer": offer}


async def _make_offer(conn: AsyncConnection, ctx: RequestContext, nid: uuid.UUID, side: str, amount: int,
                      terms: dict[str, Any], *, made_by: str, final: bool = False) -> dict[str, Any]:
    n = await db.fetch_one(conn, "SELECT * FROM negotiation.negotiations WHERE id = :id", {"id": nid})
    assert n is not None
    if n["status"] != "open":
        raise Conflict("this negotiation is closed", code="negotiation_closed")
    last = await db.fetch_one(conn, "SELECT * FROM negotiation.offers WHERE negotiation_id = :n ORDER BY created_at DESC "
                                    "LIMIT 1", {"n": nid})
    if last and last["from_side"] == side and last["status"] in {"pending", "awaiting_approval"}:
        raise Conflict("wait for the other side to answer your offer", code="not_your_turn")
    own_round = await db.fetch_val(conn, "SELECT coalesce(max(round), 0) FROM negotiation.offers "
                                         "WHERE negotiation_id = :n AND from_side = :s", {"n": nid, "s": side})
    if own_round >= n["max_rounds"]:
        raise Conflict("no rounds left", code="max_rounds")
    if last and last["status"] == "pending":
        await db.execute(conn, "UPDATE negotiation.offers SET status = 'countered', decided_at = now() WHERE id = :id",
                         {"id": last["id"]})
    oid = uuid7()
    account = n["buyer_account_id"] if side == "buyer" else n["seller_account_id"]
    await db.execute(
        conn,
        "INSERT INTO negotiation.offers (id, negotiation_id, round, from_side, from_account_id, made_by, amount, currency, "
        "terms, kind, responds_to_offer_id, expires_at) VALUES (:id, :n, :r, :s, :a, :by, :amt, :cur, CAST(:t AS jsonb), "
        ":k, :resp, now() + interval '48 hours')",
        {"id": oid, "n": nid, "r": own_round + 1, "s": side, "a": account, "by": made_by, "amt": amount,
         "cur": n["currency"], "t": db.jsonb(terms), "k": "final_offer" if final else ("offer" if not last else "counter_offer"),
         "resp": last["id"] if last else None})
    await db.execute(conn, "UPDATE negotiation.negotiations SET round = greatest(round, :r) WHERE id = :n",
                     {"r": own_round + 1, "n": nid})
    await _timeline(conn, nid, "offer" if not last else "counter_offer", side, made_by, oid, {"amount": amount})
    await emit(conn, ctx, event_type="offer.created", aggregate_type="negotiation", aggregate_id=nid,
               payload={"offer_id": str(oid), "side": side, "amount": amount, "currency": n["currency"],
                        "made_by": made_by, "to_account_id": str(n["seller_account_id"] if side == "buyer" else n["buyer_account_id"])})
    return {"id": oid, "round": own_round + 1, "side": side, "amount": amount, "currency": n["currency"], "status": "pending"}


async def counter(ctx: RequestContext, nid: uuid.UUID, body: OfferIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        return await _make_offer(conn, ctx, nid, side, body.amount, body.terms, made_by="human", final=body.final)


async def respond(settings: Settings, ctx: RequestContext, offer_id: uuid.UUID,
                  decision: Literal["accept", "reject"]) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        nid = await db.fetch_val(conn, "SELECT negotiation_id FROM negotiation.offers WHERE id = :id", {"id": offer_id})
        if nid is None:
            raise NotFound("offer not found")
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        offer = await db.fetch_one(conn, "SELECT * FROM negotiation.offers WHERE id = :id", {"id": offer_id})
        assert offer is not None
        if offer["from_side"] == side:
            raise Forbidden("you cannot answer your own offer")
        if offer["status"] not in {"pending", "awaiting_approval"}:
            raise Conflict(f"this offer is already {offer['status']}", code="offer_closed")
        if n["status"] != "open":
            raise Conflict("this negotiation is closed", code="negotiation_closed")
        new_status = "accepted" if decision == "accept" else "rejected"
        await db.execute(conn, "UPDATE negotiation.offers SET status = :s, decided_at = now(), decided_by_user_id = :u "
                               "WHERE id = :id", {"s": new_status, "u": ctx.actor.user_id, "id": offer_id})
        await _timeline(conn, nid, "agreement" if decision == "accept" else "rejected", side, "human", offer_id)
        if decision == "reject":
            await emit(conn, ctx, event_type="offer.rejected", aggregate_type="negotiation", aggregate_id=nid,
                       payload={"offer_id": str(offer_id)})
            return {"status": "rejected"}
        await db.execute(conn, "UPDATE negotiation.negotiations SET status = 'agreed', agreed_amount = :a, agreed_offer_id = :o, "
                               "close_reason = 'agreement', closed_at = now() WHERE id = :n",
                         {"a": offer["amount"], "o": offer_id, "n": nid})
        await db.execute(conn, "UPDATE negotiation.mandates SET status = 'completed' WHERE negotiation_id = :n", {"n": nid})
        await audit(conn, ctx, action="offer.accept", target_type="offer", target_id=offer_id,
                    after={"amount": offer["amount"], "currency": offer["currency"]})
        deal_id = await deals.create_from_negotiation(conn, ctx, nid)
        await emit(conn, ctx, event_type="negotiation.agreed", aggregate_type="negotiation", aggregate_id=nid,
                   payload={"offer_id": str(offer_id), "amount": offer["amount"], "deal_id": str(deal_id)})
        return {"status": "accepted", "deal_id": deal_id}


async def set_mandate(settings: Settings, ctx: RequestContext, nid: uuid.UUID, body: MandateIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        engine.Mandate(side=side, reservation=body.reservation_amount, opening=body.opening_amount,
                       beta=engine.beta_for(body.strategy))  # validates the shape before we store anything
        mid = uuid7()
        sealed = security.seal_amount(settings.negotiation_enc_key.get_secret_value(), body.reservation_amount,
                                      context=str(mid))
        await db.execute(conn, "DELETE FROM negotiation.mandates WHERE negotiation_id = :n AND side = :s",
                         {"n": nid, "s": side})
        await db.execute(
            conn,
            "INSERT INTO negotiation.mandates (id, negotiation_id, account_id, side, granted_by_user_id, "
            "reservation_amount_enc, opening_amount, strategy, concession_beta, min_step_amount, auto_accept) "
            "VALUES (:id, :n, :a, :s, :u, :enc, :open, :strat, :beta, :step, :auto)",
            {"id": mid, "n": nid, "a": ctx.actor.account_id, "s": side, "u": ctx.actor.user_id, "enc": sealed,
             "open": body.opening_amount, "strat": body.strategy, "beta": engine.beta_for(body.strategy),
             "step": body.min_step_amount, "auto": body.auto_accept})
        await db.execute(conn, f"UPDATE negotiation.negotiations SET {side}_mode = 'agent' WHERE id = :n", {"n": nid})
        await _timeline(conn, nid, "agent_enabled", side, "human")
        await audit(conn, ctx, action="negotiation.mandate_set", target_type="negotiation", target_id=nid,
                    after={"side": side, "strategy": body.strategy, "auto_accept": body.auto_accept})
        await emit(conn, ctx, event_type="negotiation.agent_enabled", aggregate_type="negotiation", aggregate_id=nid,
                   payload={"side": side})
    return {"mandate_id": mid, "side": side, "strategy": body.strategy}


async def agent_step(settings: Settings, nid: uuid.UUID, side: Literal["buyer", "seller"]) -> str:
    """Run by the worker when it is `side`'s turn and that side has an active mandate."""
    ctx = RequestContext(actor=Actor(kind="agent"), trace_id=f"agent-{nid}")
    async with db.transaction(ctx) as conn:
        n = await _lock(conn, nid)
        if n["status"] != "open" or n[f"{side}_mode"] != "agent":
            return "skip"
        m = await db.fetch_one(conn, "SELECT * FROM negotiation.mandates WHERE negotiation_id = :n AND side = :s "
                                     "AND status = 'active'", {"n": nid, "s": side})
        if m is None:
            return "skip"
        last = await db.fetch_one(conn, "SELECT * FROM negotiation.offers WHERE negotiation_id = :n "
                                        "ORDER BY created_at DESC LIMIT 1", {"n": nid})
        if last and last["from_side"] == side:
            return "not_our_turn"
        own = await db.fetch_one(conn, "SELECT max(round) AS r, (array_agg(amount ORDER BY round DESC))[1] AS amt "
                                       "FROM negotiation.offers WHERE negotiation_id = :n AND from_side = :s",
                                 {"n": nid, "s": side})
        assert own is not None  # aggregate query always returns one row
        reservation = security.open_amount(settings.negotiation_enc_key.get_secret_value(),
                                           bytes(m["reservation_amount_enc"]), context=str(m["id"]))
        mandate = engine.Mandate(side=side, reservation=reservation, opening=m["opening_amount"],
                                 beta=float(m["concession_beta"]), min_step=m["min_step_amount"],
                                 jitter_bps=m["jitter_bps"], auto_accept=m["auto_accept"],
                                 near_deal_gap_bps=m["near_deal_gap_bps"])
        del reservation
        d = engine.decide(mandate, engine.State(
            round=own["r"] or 0, max_rounds=n["max_rounds"], last_own_offer=own["amt"],
            counterpart_offer=last["amount"] if last else None, deadline=n["deadline_at"],
            now=await db.fetch_val(conn, "SELECT now()"), seed=str(nid)))
        actor_ctx = RequestContext(actor=Actor(kind="agent", account_id=m["account_id"]), trace_id=ctx.trace_id)
        if d.action == "counter":
            assert d.amount is not None
            await _make_offer(conn, actor_ctx, nid, side, d.amount, {}, made_by="agent")
        elif d.action == "request_approval":
            assert last is not None
            await db.execute(conn, "UPDATE negotiation.offers SET status = 'awaiting_approval' WHERE id = :id", {"id": last["id"]})
            await _timeline(conn, nid, "approval_requested", side, "agent", last["id"])
            await emit(conn, actor_ctx, event_type="negotiation.approval_requested", aggregate_type="negotiation",
                       aggregate_id=nid, payload={"offer_id": str(last["id"]), "side": side})
        elif d.action == "escalate":
            # Gap is small: hand the last mile back to both humans; the negotiation stays open.
            await db.execute(conn, "UPDATE negotiation.negotiations SET buyer_mode = 'manual', seller_mode = 'manual' "
                                   "WHERE id = :n", {"n": nid})
            await _timeline(conn, nid, "escalated", side, "agent", data={"reason": d.reason})
            await emit(conn, actor_ctx, event_type="negotiation.escalated", aggregate_type="negotiation", aggregate_id=nid)
        elif d.action == "walk_away":
            await db.execute(conn, "UPDATE negotiation.negotiations SET status = 'no_agreement', close_reason = :r, "
                                   "closed_at = now() WHERE id = :n", {"r": d.reason, "n": nid})
            await db.execute(conn, "UPDATE negotiation.mandates SET status = 'exhausted' WHERE id = :id", {"id": m["id"]})
            await _timeline(conn, nid, "no_agreement", side, "agent", data={"reason": d.reason})
            await emit(conn, actor_ctx, event_type="negotiation.closed", aggregate_type="negotiation", aggregate_id=nid,
                       payload={"reason": d.reason})
        elif d.action == "accept":
            assert last is not None
            await db.execute(conn, "UPDATE negotiation.offers SET status = 'awaiting_approval' WHERE id = :id", {"id": last["id"]})
        await audit(conn, actor_ctx, action=f"agent.negotiation.{d.action}", target_type="negotiation", target_id=nid,
                    after={"amount": d.amount, "reason": d.reason})
        return d.action


async def view(ctx: RequestContext, nid: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        n = await db.fetch_one(conn, "SELECT id, listing_id, conversation_id, buyer_account_id, seller_account_id, currency, "
                                     "list_amount, status, buyer_mode, seller_mode, round, max_rounds, deadline_at, "
                                     "agreed_amount, close_reason, opened_at, closed_at "
                                     "FROM negotiation.negotiations WHERE id = :id", {"id": nid})
        if n is None:
            raise NotFound("negotiation not found")
        _side(n, ctx.actor.account_id)
        offers = await db.fetch_all(conn, "SELECT id, round, from_side, made_by, amount, currency, terms, kind, status, "
                                          "expires_at, created_at FROM negotiation.offers WHERE negotiation_id = :n "
                                          "ORDER BY created_at", {"n": nid})
        timeline = await db.fetch_all(conn, "SELECT event, actor_side, actor_kind, offer_id, data, created_at "
                                            "FROM negotiation.timeline WHERE negotiation_id = :n ORDER BY created_at",
                                      {"n": nid})
    return {**n, "offers": offers, "timeline": timeline}
