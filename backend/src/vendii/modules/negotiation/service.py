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
from vendii.modules.billing import quota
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
    reply_delay_minutes: int = Field(default=0, ge=0, le=1440, description="wait this long before each answer")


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


async def _seller_handler(conn: AsyncConnection, ctx: RequestContext, n: dict[str, Any], side: str) -> None:
    """On a business's side, the colleague who handles the listing (or a manager) negotiates, not every agent."""
    if side == "seller":
        from vendii.modules.listing.service import require_handler

        await require_handler(conn, ctx, n["listing_id"])


async def _timeline(conn: AsyncConnection, nid: uuid.UUID, event: str, side: str | None, kind: str,
                    offer_id: uuid.UUID | None = None, data: dict[str, Any] | None = None) -> None:
    await db.execute(conn, "INSERT INTO negotiation.timeline (negotiation_id, event, actor_side, actor_kind, offer_id, data) "
                           "VALUES (:n, :e, :s, :k, :o, CAST(:d AS jsonb))",
                     {"n": nid, "e": event, "s": side, "k": kind, "o": offer_id, "d": db.jsonb(data or {})})


async def open_negotiation(ctx: RequestContext, body: OpenIn, *, hunt_id: uuid.UUID | None = None,
                           buyer_mandate: dict[str, Any] | None = None) -> dict[str, Any]:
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
        await _timeline(conn, nid, "opened", "buyer", "agent" if hunt_id else "human")
        if hunt_id:
            await db.execute(conn, "UPDATE negotiation.negotiations SET hunt_id = :h WHERE id = :n", {"h": hunt_id, "n": nid})
        from vendii.modules.negotiation import agents

        await agents.attach_listing_agent(conn, nid, body.listing_id, listing["price_amount"])
        if buyer_mandate is not None:
            await agents.store_mandate(conn, nid, buyer_mandate)
        offer = await _make_offer(conn, ctx, nid, "buyer", body.amount, body.terms,
                                  made_by="agent" if hunt_id else "human")
        await db.execute(conn, "UPDATE listing.stats SET offers = offers + 1 WHERE listing_id = :l", {"l": body.listing_id})
    return {"negotiation_id": nid, "conversation_id": conv["conversation_id"], "offer": offer}


async def _make_offer(conn: AsyncConnection, ctx: RequestContext, nid: uuid.UUID, side: str, amount: int,
                      terms: dict[str, Any], *, made_by: str, final: bool = False) -> dict[str, Any]:
    n = await db.fetch_one(conn, "SELECT * FROM negotiation.negotiations WHERE id = :id", {"id": nid})
    assert n is not None
    if n["status"] != "open":
        raise Conflict("this negotiation is closed", code="negotiation_closed")
    last = await db.fetch_one(conn, "SELECT * FROM negotiation.offers WHERE negotiation_id = :n ORDER BY created_at DESC, "
                                    "id DESC LIMIT 1", {"n": nid})
    if last and last["from_side"] == side and last["status"] in {"pending", "awaiting_approval"}:
        raise Conflict("wait for the other side to answer your offer", code="not_your_turn")
    own_round = await db.fetch_val(conn, "SELECT coalesce(max(round), 0) FROM negotiation.offers "
                                         "WHERE negotiation_id = :n AND from_side = :s", {"n": nid, "s": side})
    if own_round >= n["max_rounds"]:
        raise Conflict("no rounds left", code="max_rounds")
    if last and last["status"] in {"pending", "awaiting_approval"}:
        await db.execute(conn, "UPDATE negotiation.offers SET status = 'countered', decided_at = now() WHERE id = :id",
                         {"id": last["id"]})
    if n["pending_offer_id"] is not None:  # a new price replaces an agreement that was waiting for confirmation
        await db.execute(conn, "UPDATE negotiation.negotiations SET pending_offer_id = NULL, buyer_confirmed_at = NULL, "
                               "seller_confirmed_at = NULL WHERE id = :n", {"n": nid})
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
        await _seller_handler(conn, ctx, n, side)
        return await _make_offer(conn, ctx, nid, side, body.amount, body.terms, made_by="human", final=body.final)


async def respond(settings: Settings, ctx: RequestContext, offer_id: uuid.UUID,
                  decision: Literal["accept", "reject"]) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        nid = await db.fetch_val(conn, "SELECT negotiation_id FROM negotiation.offers WHERE id = :id", {"id": offer_id})
        if nid is None:
            raise NotFound("offer not found")
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        await _seller_handler(conn, ctx, n, side)
        offer = await db.fetch_one(conn, "SELECT * FROM negotiation.offers WHERE id = :id", {"id": offer_id})
        assert offer is not None
        if offer["from_side"] == side:
            raise Forbidden("you cannot answer your own offer")
        if offer["status"] not in {"pending", "awaiting_approval"}:
            raise Conflict(f"this offer is already {offer['status']}", code="offer_closed")
        if n["status"] != "open":
            raise Conflict("this negotiation is closed", code="negotiation_closed")
        if decision == "reject":
            await db.execute(conn, "UPDATE negotiation.offers SET status = 'rejected', decided_at = now(), "
                                   "decided_by_user_id = :u WHERE id = :id", {"u": ctx.actor.user_id, "id": offer_id})
            await db.execute(conn, "UPDATE negotiation.negotiations SET pending_offer_id = NULL, buyer_confirmed_at = NULL, "
                                   "seller_confirmed_at = NULL WHERE id = :n", {"n": nid})
            await _timeline(conn, nid, "rejected", side, "human", offer_id)
            await emit(conn, ctx, event_type="offer.rejected", aggregate_type="negotiation", aggregate_id=nid,
                       payload={"offer_id": str(offer_id)})
            return {"status": "rejected"}
        # Accepting an offer an agent made means its owner has not said yes yet: ask them before closing.
        return await _agree(conn, ctx, n, offer, confirmed_by=side)


async def _agree(conn: AsyncConnection, ctx: RequestContext, n: dict[str, Any], offer: dict[str, Any], *,
                 confirmed_by: Literal["buyer", "seller"] | None) -> dict[str, Any]:
    """Both sides must have said yes to `offer`. A human who made or accepted it has; an agent's yes needs its owner.

    Records who has confirmed. When both have, the deal is created; otherwise both are asked and the offer waits.
    """
    nid = n["id"]
    maker = offer["from_side"]
    confirmed = {"buyer": n.get("buyer_confirmed_at") is not None and n.get("pending_offer_id") == offer["id"],
                 "seller": n.get("seller_confirmed_at") is not None and n.get("pending_offer_id") == offer["id"]}
    if offer["made_by"] == "human":
        confirmed[maker] = True
    if confirmed_by:
        confirmed[confirmed_by] = True
    if all(confirmed.values()):
        return await _finalize(conn, ctx, n, offer)
    await db.execute(
        conn, "UPDATE negotiation.offers SET status = 'awaiting_approval' WHERE id = :id", {"id": offer["id"]})
    await db.execute(
        conn, "UPDATE negotiation.negotiations SET pending_offer_id = :o, "
              "buyer_confirmed_at = CASE WHEN :b THEN coalesce(buyer_confirmed_at, now()) END, "
              "seller_confirmed_at = CASE WHEN :s THEN coalesce(seller_confirmed_at, now()) END, "
              "buyer_mode = 'manual', seller_mode = 'manual' WHERE id = :n",
        {"o": offer["id"], "b": confirmed["buyer"], "s": confirmed["seller"], "n": nid})
    waiting = [k for k, v in confirmed.items() if not v]
    await _timeline(conn, nid, "approval_requested", confirmed_by or "system", "human" if confirmed_by else "agent",
                    offer["id"], {"waiting_for": waiting})
    await emit(conn, ctx, event_type="negotiation.confirmation_needed", aggregate_type="negotiation", aggregate_id=nid,
               payload={"offer_id": str(offer["id"]), "amount": offer["amount"], "currency": offer["currency"],
                        "waiting_for": waiting,
                        "to_account_ids": [str(n[f"{w}_account_id"]) for w in waiting]})
    return {"status": "awaiting_confirmation", "waiting_for": waiting}


async def _finalize(conn: AsyncConnection, ctx: RequestContext, n: dict[str, Any], offer: dict[str, Any]) -> dict[str, Any]:
    nid, offer_id = n["id"], offer["id"]
    await db.execute(conn, "UPDATE negotiation.offers SET status = 'accepted', decided_at = now(), decided_by_user_id = :u "
                           "WHERE id = :id", {"u": ctx.actor.user_id, "id": offer_id})
    await db.execute(conn, "UPDATE negotiation.negotiations SET status = 'agreed', agreed_amount = :a, agreed_offer_id = :o, "
                           "pending_offer_id = NULL, close_reason = 'agreement', closed_at = now(), "
                           "buyer_confirmed_at = coalesce(buyer_confirmed_at, now()), "
                           "seller_confirmed_at = coalesce(seller_confirmed_at, now()) WHERE id = :n",
                     {"a": offer["amount"], "o": offer_id, "n": nid})
    await db.execute(conn, "UPDATE negotiation.mandates SET status = 'completed' WHERE negotiation_id = :n", {"n": nid})
    await _timeline(conn, nid, "agreement", None, "system", offer_id)
    await audit(conn, ctx, action="offer.accept", target_type="offer", target_id=offer_id,
                after={"amount": offer["amount"], "currency": offer["currency"]})
    deal_id = await deals.create_from_negotiation(conn, ctx, nid)
    await _hand_back_to_people(conn, ctx, n, offer, deal_id)
    await emit(conn, ctx, event_type="negotiation.agreed", aggregate_type="negotiation", aggregate_id=nid,
               payload={"offer_id": str(offer_id), "amount": offer["amount"], "currency": offer["currency"],
                        "deal_id": str(deal_id)})
    return {"status": "accepted", "deal_id": deal_id}


async def _hand_back_to_people(conn: AsyncConnection, ctx: RequestContext, n: dict[str, Any], offer: dict[str, Any],
                               deal_id: uuid.UUID) -> None:
    """The price is agreed: from here the two people settle the rest themselves, in their own chat.

    Both sides' reply assistants pause in that conversation (each person can switch theirs back on there), and a
    system line in the chat says the price is agreed and the rest is theirs to arrange. The app translates the line
    from its payload, so it reads in each person's language.
    """
    conv = n.get("conversation_id")
    if conv is None:
        return
    await db.execute(conn, "UPDATE messaging.participants SET agent_paused = true WHERE conversation_id = :c AND left_at IS NULL",
                     {"c": conv})
    msg_id = uuid7()
    await db.execute(
        conn,
        "INSERT INTO messaging.messages (id, conversation_id, sender_account_id, sent_by, kind, payload) "
        "VALUES (:id, :c, NULL, 'system', 'agreement', CAST(:p AS jsonb))",
        {"id": msg_id, "c": conv,
         "p": db.jsonb({"event": "deal_agreed", "amount": offer["amount"], "currency": offer["currency"],
                        "negotiation_id": str(n["id"]), "deal_id": str(deal_id)})})
    await db.execute(conn, "UPDATE messaging.conversations SET last_message_at = now(), last_message_preview = :p WHERE id = :c",
                     {"p": AGREED_PREVIEW, "c": conv})
    await db.execute(conn, "UPDATE messaging.participants SET unread_count = unread_count + 1 "
                           "WHERE conversation_id = :c AND left_at IS NULL", {"c": conv})
    await emit(conn, ctx, event_type="message.created", aggregate_type="conversation", aggregate_id=conv,
               payload={"message_id": str(msg_id), "kind": "agreement", "risk_flags": []})


AGREED_PREVIEW = "🤝"  # the inbox shows "Price agreed" in the reader's language for this preview


async def confirm(ctx: RequestContext, nid: uuid.UUID, decision: Literal["confirm", "decline"]) -> dict[str, Any]:
    """Each side's human says yes (or no) to the price their agents reached."""
    async with db.transaction(ctx) as conn:
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        await _seller_handler(conn, ctx, n, side)
        if n["status"] != "open" or n["pending_offer_id"] is None:
            raise Conflict("there is nothing to confirm", code="nothing_to_confirm")
        offer = await db.fetch_one(conn, "SELECT * FROM negotiation.offers WHERE id = :id", {"id": n["pending_offer_id"]})
        assert offer is not None
        if decision == "decline":
            await db.execute(conn, "UPDATE negotiation.offers SET status = 'rejected', decided_at = now(), "
                                   "decided_by_user_id = :u WHERE id = :id", {"u": ctx.actor.user_id, "id": offer["id"]})
            await db.execute(conn, "UPDATE negotiation.negotiations SET pending_offer_id = NULL, buyer_confirmed_at = NULL, "
                                   "seller_confirmed_at = NULL WHERE id = :n", {"n": nid})
            await db.execute(conn, "UPDATE negotiation.mandates SET status = 'paused' WHERE negotiation_id = :n "
                                   "AND status = 'active'", {"n": nid})
            await _timeline(conn, nid, "declined", side, "human", offer["id"])
            await emit(conn, ctx, event_type="negotiation.declined", aggregate_type="negotiation", aggregate_id=nid,
                       payload={"side": side, "to_account_id": str(n["seller_account_id" if side == "buyer" else "buyer_account_id"])})
            return {"status": "declined"}
        return await _agree(conn, ctx, n, offer, confirmed_by=side)


async def set_mandate(settings: Settings, ctx: RequestContext, nid: uuid.UUID, body: MandateIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        await _seller_handler(conn, ctx, n, side)
        engine.Mandate(side=side, reservation=body.reservation_amount, opening=body.opening_amount,
                       beta=engine.beta_for(body.strategy))  # validates the shape before we store anything
        # One agent negotiation on the plan (setting it again on the same negotiation is not counted twice).
        await quota.consume(conn, ctx.actor.require_account(), "agent_negotiations", ref=f"negotiation:{nid}:{side}",
                            strict=True)
        mid = uuid7()
        sealed = security.seal_amount(settings.negotiation_enc_key.get_secret_value(), body.reservation_amount,
                                      context=str(mid))
        await db.execute(conn, "DELETE FROM negotiation.mandates WHERE negotiation_id = :n AND side = :s",
                         {"n": nid, "s": side})
        await db.execute(
            conn,
            "INSERT INTO negotiation.mandates (id, negotiation_id, account_id, side, granted_by_user_id, "
            "reservation_amount_enc, opening_amount, strategy, concession_beta, min_step_amount, auto_accept, "
            "reply_delay_minutes) VALUES (:id, :n, :a, :s, :u, :enc, :open, :strat, :beta, :step, false, :delay)",
            {"id": mid, "n": nid, "a": ctx.actor.account_id, "s": side, "u": ctx.actor.user_id, "enc": sealed,
             "open": body.opening_amount, "strat": body.strategy, "beta": engine.beta_for(body.strategy),
             "step": body.min_step_amount, "delay": body.reply_delay_minutes})
        await db.execute(conn, f"UPDATE negotiation.negotiations SET {side}_mode = 'agent' WHERE id = :n", {"n": nid})
        await _timeline(conn, nid, "agent_enabled", side, "human")
        await audit(conn, ctx, action="negotiation.mandate_set", target_type="negotiation", target_id=nid,
                    after={"side": side, "strategy": body.strategy, "reply_delay_minutes": body.reply_delay_minutes})
        await emit(conn, ctx, event_type="negotiation.agent_enabled", aggregate_type="negotiation", aggregate_id=nid,
                   payload={"side": side})
    return {"mandate_id": mid, "side": side, "strategy": body.strategy}


async def revoke_mandate(ctx: RequestContext, nid: uuid.UUID) -> dict[str, Any]:
    """Take back control: the agent stops, the person negotiates by hand."""
    async with db.transaction(ctx) as conn:
        n = await _lock(conn, nid)
        side = _side(n, ctx.actor.account_id)
        await _seller_handler(conn, ctx, n, side)
        await db.execute(conn, "UPDATE negotiation.mandates SET status = 'revoked' WHERE negotiation_id = :n AND side = :s "
                               "AND status IN ('active','paused')", {"n": nid, "s": side})
        await db.execute(conn, f"UPDATE negotiation.negotiations SET {side}_mode = 'manual' WHERE id = :n", {"n": nid})
        await _timeline(conn, nid, "agent_stopped", side, "human")
    return {"side": side, "mode": "manual"}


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
                                        "ORDER BY created_at DESC, id DESC LIMIT 1", {"n": nid})
        if last and last["from_side"] == side:
            return "not_our_turn"
        if m["reply_delay_minutes"]:
            # The owner asked the agent to take its time: the first call books the answer, the worker's
            # negotiation_agents job comes back when it is due (see tick).
            due = m["next_step_at"]
            if due is None:
                await db.execute(conn, "UPDATE negotiation.mandates SET next_step_at = now() + make_interval(mins => :d) "
                                       "WHERE id = :id", {"d": m["reply_delay_minutes"], "id": m["id"]})
                return "scheduled"
            if due > await db.fetch_val(conn, "SELECT now()"):
                return "scheduled"
        await db.execute(conn, "UPDATE negotiation.mandates SET next_step_at = NULL WHERE id = :id AND next_step_at IS NOT NULL",
                         {"id": m["id"]})
        own = await db.fetch_one(conn, "SELECT max(round) AS r, (array_agg(amount ORDER BY round DESC))[1] AS amt "
                                       "FROM negotiation.offers WHERE negotiation_id = :n AND from_side = :s",
                                 {"n": nid, "s": side})
        assert own is not None  # aggregate query always returns one row
        reservation = security.open_amount(settings.negotiation_enc_key.get_secret_value(),
                                           bytes(m["reservation_amount_enc"]), context=str(m["id"]))
        mandate = engine.Mandate(side=side, reservation=reservation, opening=m["opening_amount"],
                                 beta=float(m["concession_beta"]), min_step=m["min_step_amount"],
                                 jitter_bps=m["jitter_bps"],
                                 near_deal_gap_bps=m["near_deal_gap_bps"],
                                 rounding=engine.nice_step(n["list_amount"] or m["opening_amount"]))
        del reservation
        d = engine.decide(mandate, engine.State(
            round=own["r"] or 0, max_rounds=n["max_rounds"], last_own_offer=own["amt"],
            counterpart_offer=last["amount"] if last else None, deadline=n["deadline_at"],
            now=await db.fetch_val(conn, "SELECT now()"), seed=str(nid)))
        actor_ctx = RequestContext(actor=Actor(kind="agent", account_id=m["account_id"]), trace_id=ctx.trace_id)
        if d.action == "counter":
            assert d.amount is not None
            await _make_offer(conn, actor_ctx, nid, side, d.amount, {}, made_by="agent")
        elif d.action in {"request_approval", "accept"}:
            # The price is inside this side's mandate. Both humans still confirm: an agent never closes a deal.
            assert last is not None
            await _agree(conn, actor_ctx, n, last, confirmed_by=None)
        elif d.action == "escalate":
            # Gap is small: propose the midpoint as a final offer. If the other side takes it, both humans confirm.
            assert d.amount is not None
            await _timeline(conn, nid, "split_difference", side, "agent", data={"amount": d.amount})
            await _make_offer(conn, actor_ctx, nid, side, d.amount, {}, made_by="agent", final=True)
        elif d.action == "walk_away":
            await db.execute(conn, "UPDATE negotiation.negotiations SET status = 'no_agreement', close_reason = :r, "
                                   "closed_at = now() WHERE id = :n", {"r": d.reason, "n": nid})
            await db.execute(conn, "UPDATE negotiation.mandates SET status = 'exhausted' WHERE id = :id", {"id": m["id"]})
            await _timeline(conn, nid, "no_agreement", side, "agent", data={"reason": d.reason})
            await emit(conn, actor_ctx, event_type="negotiation.closed", aggregate_type="negotiation", aggregate_id=nid,
                       payload={"reason": d.reason})
        await audit(conn, actor_ctx, action=f"agent.negotiation.{d.action}", target_type="negotiation", target_id=nid,
                    after={"amount": d.amount, "reason": d.reason})
        return d.action


LIST_SQL = """
SELECT n.id, n.status, n.currency, n.list_amount, n.agreed_amount, n.round, n.max_rounds, n.deadline_at, n.opened_at,
       n.closed_at, n.updated_at, n.buyer_mode, n.seller_mode, n.pending_offer_id, n.buyer_confirmed_at,
       n.seller_confirmed_at, n.hunt_id IS NOT NULL AS from_hunt,
       CASE WHEN n.buyer_account_id = :me THEN 'buyer' ELSE 'seller' END AS my_side,
       l.id AS listing_id, l.public_code, l.title, l.price_amount, l.price_currency,
       (SELECT d.card->'cover' FROM search.listing_documents d WHERE d.listing_id = l.id) AS cover,
       other.display_name AS counterpart_name, other.handle AS counterpart_handle,
       lo.amount AS last_amount, lo.from_side AS last_side, lo.made_by AS last_made_by, lo.status AS last_status,
       (SELECT dl.id FROM deal.deals dl WHERE dl.negotiation_id = n.id) AS deal_id
  FROM negotiation.negotiations n
  JOIN listing.listings l ON l.id = n.listing_id
  JOIN identity.accounts other ON other.id = CASE WHEN n.buyer_account_id = :me THEN n.seller_account_id
                                                 ELSE n.buyer_account_id END
  LEFT JOIN LATERAL (SELECT amount, from_side, made_by, status FROM negotiation.offers o WHERE o.negotiation_id = n.id
                      ORDER BY o.created_at DESC, o.id DESC LIMIT 1) lo ON true
"""


def _needs_me(r: dict[str, Any]) -> bool:
    if r["status"] != "open":
        return False
    if r["pending_offer_id"] is not None:
        return r[f"{r['my_side']}_confirmed_at"] is None
    return r["last_side"] is not None and r["last_side"] != r["my_side"] and r["last_status"] == "pending" \
        and r[f"{r['my_side']}_mode"] != "agent"


async def my_negotiations(ctx: RequestContext, role: Literal["buying", "selling", "all"] = "all",
                          status: Literal["open", "closed", "all"] = "all") -> list[dict[str, Any]]:
    me = ctx.actor.require_account()
    where = {"buying": "n.buyer_account_id = :me", "selling": "n.seller_account_id = :me",
             "all": "(n.buyer_account_id = :me OR n.seller_account_id = :me)"}[role]
    if status == "open":
        where += " AND n.status = 'open'"
    elif status == "closed":
        where += " AND n.status <> 'open'"
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, LIST_SQL + f" WHERE {where} ORDER BY n.updated_at DESC LIMIT 200", {"me": me})
    return [{**r, "needs_me": _needs_me(r)} for r in rows]


async def view(ctx: RequestContext, nid: uuid.UUID) -> dict[str, Any]:
    me = ctx.actor.account_id
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, LIST_SQL + " WHERE n.id = :id", {"me": me, "id": nid})
        n = rows[0] if rows else None
        raw = await db.fetch_one(conn, "SELECT buyer_account_id, seller_account_id, conversation_id "
                                       "FROM negotiation.negotiations WHERE id = :id", {"id": nid})
        if n is None or raw is None:
            raise NotFound("negotiation not found")
        side = _side(raw, me)
        offers = await db.fetch_all(conn, "SELECT id, round, from_side, made_by, amount, currency, terms, kind, status, "
                                          "expires_at, created_at FROM negotiation.offers WHERE negotiation_id = :n "
                                          "ORDER BY created_at, id", {"n": nid})
        timeline = await db.fetch_all(conn, "SELECT event, actor_side, actor_kind, offer_id, data, created_at "
                                            "FROM negotiation.timeline WHERE negotiation_id = :n ORDER BY created_at",
                                      {"n": nid})
        mine = await db.fetch_one(conn, "SELECT strategy, status, opening_amount, reply_delay_minutes, next_step_at "
                                        "FROM negotiation.mandates "
                                        "WHERE negotiation_id = :n AND side = :s", {"n": nid, "s": side})
    return {**n, "needs_me": _needs_me(n), "conversation_id": raw["conversation_id"], "offers": offers,
            "timeline": timeline, "my_agent": mine}


async def tick(conn: AsyncConnection) -> None:
    """Worker job: agents whose owner set a reply delay answer once their time comes."""
    from vendii.config import get_settings

    due = await db.fetch_all(conn, "SELECT m.negotiation_id, m.side FROM negotiation.mandates m JOIN negotiation.negotiations n "
                                   "ON n.id = m.negotiation_id WHERE m.status = 'active' AND m.next_step_at <= now() "
                                   "AND n.status = 'open' ORDER BY m.next_step_at LIMIT 100")
    settings = get_settings()
    for r in due:
        await agent_step(settings, r["negotiation_id"], r["side"])
        # Whatever the step decided (answered, not its turn any more, owner took over), this booking is spent.
        await db.execute(conn, "UPDATE negotiation.mandates SET next_step_at = NULL WHERE negotiation_id = :n AND side = :s "
                               "AND next_step_at <= now()", {"n": r["negotiation_id"], "s": r["side"]})
