"""Deal Room: a deal follows the workflow its category + transaction type maps to."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound
from vendii.core.outbox import audit, emit
from vendii.modules.deal.workflow import Workflow

Role = Literal["buyer", "seller", "broker", "platform", "system"]


async def _workflow(conn: AsyncConnection, key: str, version: int | None = None) -> tuple[Workflow, int]:
    row = await db.fetch_one(
        conn,
        "SELECT key, version, definition FROM catalog.workflow_definitions WHERE key = :k "
        "AND (CAST(:v AS int) IS NULL AND is_active OR version = :v)", {"k": key, "v": version})
    if row is None:
        raise NotFound(f"workflow {key} not found")
    return Workflow.from_definition(row["key"], row["version"], row["definition"]), row["version"]


async def create_from_negotiation(conn: AsyncConnection, ctx: RequestContext, negotiation_id: uuid.UUID) -> uuid.UUID:
    n = await db.fetch_one(
        conn,
        "SELECT n.*, l.category_id, l.transaction_type, l.managed_by_account_id, l.title, l.attributes, l.price_amount, "
        "l.price_currency, l.public_code FROM negotiation.negotiations n JOIN listing.listings l ON l.id = n.listing_id "
        "WHERE n.id = :id", {"id": negotiation_id})
    assert n is not None
    wf_key = await db.fetch_val(conn, "SELECT workflow_key FROM catalog.category_transaction_types "
                                      "WHERE category_id = :c AND transaction_type = :t",
                                {"c": n["category_id"], "t": n["transaction_type"]})
    wf, version = await _workflow(conn, wf_key)
    snapshot = {"title": n["title"], "attributes": n["attributes"], "public_code": n["public_code"],
                "list_price": {"amount": n["price_amount"], "currency": n["price_currency"]}}
    deal_id = await db.fetch_val(
        conn,
        "INSERT INTO deal.deals (listing_id, listing_snapshot, buyer_account_id, seller_account_id, broker_account_id, "
        "negotiation_id, conversation_id, transaction_type, workflow_key, workflow_version, state, agreed_amount, currency) "
        "VALUES (:l, CAST(:snap AS jsonb), :b, :s, :br, :n, :c, :tx, :wk, :wv, :st, :amt, :cur) RETURNING id",
        {"l": n["listing_id"], "snap": db.jsonb(snapshot), "b": n["buyer_account_id"], "s": n["seller_account_id"],
         "br": n["managed_by_account_id"], "n": negotiation_id, "c": n["conversation_id"], "tx": n["transaction_type"],
         "wk": wf.key, "wv": version, "st": wf.initial, "amt": n["agreed_amount"], "cur": n["currency"]})
    await db.execute(conn, "INSERT INTO deal.state_history (deal_id, to_state, event, actor_kind) "
                           "VALUES (:d, :s, 'created', 'system')", {"d": deal_id, "s": wf.initial})
    await db.execute(conn, "UPDATE listing.listings SET status = 'under_offer' WHERE id = :l AND status = 'active'",
                     {"l": n["listing_id"]})
    await emit(conn, ctx, event_type="deal.created", aggregate_type="deal", aggregate_id=deal_id,
               payload={"listing_id": str(n["listing_id"]), "workflow": wf.key})
    return uuid.UUID(str(deal_id))


def _role(deal: dict[str, Any], ctx: RequestContext) -> Role:
    acc = ctx.actor.account_id
    if acc == deal["buyer_account_id"]:
        return "buyer"
    if acc == deal["seller_account_id"]:
        return "seller"
    if acc is not None and acc == deal["broker_account_id"]:
        return "broker"
    if ctx.actor.has_staff("deals.write"):
        return "platform"
    raise Forbidden("you are not part of this deal")


async def _seller_handler(conn: AsyncConnection, ctx: RequestContext, deal: dict[str, Any], role: str) -> None:
    """On a business's side, the colleague who handles the listing (or a manager) moves the deal, not every agent."""
    if role in ("seller", "broker"):
        from vendii.modules.listing.service import require_handler

        await require_handler(conn, ctx, deal["listing_id"])


async def fire(ctx: RequestContext, deal_id: uuid.UUID, event: str) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        deal = await db.fetch_one(conn, "SELECT * FROM deal.deals WHERE id = :id FOR UPDATE", {"id": deal_id})
        if deal is None:
            raise NotFound("deal not found")
        role = _role(deal, ctx)
        await _seller_handler(conn, ctx, deal, role)
        wf, _ = await _workflow(conn, deal["workflow_key"], deal["workflow_version"])

        async def _docs(kind: str) -> bool:
            return bool(await db.fetch_val(conn, "SELECT 1 FROM deal.documents WHERE deal_id = :d AND doc_type = :k",
                                           {"d": deal_id, "k": kind}))
        signed = await db.fetch_val(
            conn, "SELECT count(DISTINCT s.account_id) >= 2 FROM deal.agreements a "
                  "JOIN deal.agreement_signatures s ON s.agreement_id = a.id AND s.content_hash = a.content_hash "
                  "WHERE a.deal_id = :d AND a.status IN ('partially_signed','signed')", {"d": deal_id})
        has_registration = await _docs("registration")
        has_title = await _docs("title_deed")
        step = wf.fire(state=deal["state"], event=event, role=role, guards={
            "agreement_fully_signed": lambda: bool(signed),
            "registration_document_uploaded": lambda: has_registration,
            "required_documents_uploaded": lambda: has_title,
        })
        outcome = None
        if step.terminal:
            outcome = "completed" if step.to_state == "completed" else "cancelled"
        await db.execute(
            conn,
            "UPDATE deal.deals SET state = :s, outcome = coalesce(:o, outcome), "
            "completed_at = CASE WHEN :o = 'completed' THEN now() ELSE completed_at END, "
            "cancelled_at = CASE WHEN :o = 'cancelled' THEN now() ELSE cancelled_at END, "
            "cancelled_by_side = CASE WHEN :o = 'cancelled' THEN :role ELSE cancelled_by_side END WHERE id = :id",
            {"s": step.to_state, "o": outcome, "role": role, "id": deal_id})
        await db.execute(conn, "INSERT INTO deal.state_history (deal_id, from_state, to_state, event, actor_account_id, actor_kind) "
                               "VALUES (:d, :f, :t, :e, :a, :k)",
                         {"d": deal_id, "f": step.from_state, "t": step.to_state, "e": event,
                          "a": ctx.actor.account_id, "k": "staff" if role == "platform" else ctx.actor.kind})
        if outcome:
            listing_status = {"completed": "sold" if deal["transaction_type"] == "sale" else "rented",
                              "cancelled": "active"}[outcome]
            await db.execute(conn, "UPDATE listing.listings SET status = :s WHERE id = :l AND status IN "
                                   "('under_offer','reserved')", {"s": listing_status, "l": deal["listing_id"]})
        await audit(conn, ctx, action=f"deal.{event}", target_type="deal", target_id=deal_id,
                    before={"state": step.from_state}, after={"state": step.to_state})
        await emit(conn, ctx, event_type="deal.state_changed", aggregate_type="deal", aggregate_id=deal_id,
                   payload={"from": step.from_state, "to": step.to_state, "event": event})
        return {"deal_id": deal_id, "state": step.to_state, "terminal": step.terminal,
                "available_events": wf.available(step.to_state, role)}


async def view(ctx: RequestContext, deal_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        deal = await db.fetch_one(conn, "SELECT * FROM deal.deals WHERE id = :id", {"id": deal_id})
        if deal is None:
            raise NotFound("deal not found")
        role = _role(deal, ctx)
        wf, _ = await _workflow(conn, deal["workflow_key"], deal["workflow_version"])
        history = await db.fetch_all(conn, "SELECT from_state, to_state, event, actor_kind, created_at FROM deal.state_history "
                                           "WHERE deal_id = :d ORDER BY created_at", {"d": deal_id})
    return {**deal, "role": role, "available_events": wf.available(deal["state"], role), "history": history,
            "states": sorted(wf.states)}


async def confirm_outcome(ctx: RequestContext, deal_id: uuid.UUID, *, done: bool) -> dict[str, Any]:
    """The marketplace way to close a deal: each side says whether it happened.

    Most deals finish offline (keys handed over, car paid in cash), so the formal workflow is not the only way to
    complete one. When both the buyer and the seller say "done", the deal completes, the listing is marked sold or
    rented and reviews open. Either side saying "it fell through" cancels it and puts the listing back up.
    """
    from vendii.core.errors import Conflict
    from vendii.modules.notify.service import notify

    async with db.transaction(ctx) as conn:
        deal = await db.fetch_one(conn, "SELECT * FROM deal.deals WHERE id = :id FOR UPDATE", {"id": deal_id})
        if deal is None:
            raise NotFound("deal not found")
        role = _role(deal, ctx)
        await _seller_handler(conn, ctx, deal, role)
        if role not in ("buyer", "seller"):
            raise Forbidden("only the buyer or the seller can confirm the outcome")
        if deal["outcome"] is not None:
            raise Conflict("this deal is already closed", code="deal_closed")
        other = deal["seller_account_id"] if role == "buyer" else deal["buyer_account_id"]
        link = f"/account/deals/{deal['negotiation_id']}" if deal["negotiation_id"] else "/account/deals"
        if not done:
            await db.execute(conn, "UPDATE deal.deals SET state = 'cancelled', outcome = 'cancelled', cancelled_at = now(), "
                                   "cancelled_by_side = :r, cancel_reason = 'fell_through' WHERE id = :id",
                             {"r": role, "id": deal_id})
            await db.execute(conn, "UPDATE listing.listings SET status = 'active' WHERE id = :l "
                                   "AND status IN ('under_offer','reserved')", {"l": deal["listing_id"]})
            await _history(conn, ctx, deal, "cancelled", "fell_through")
            await notify(conn, account_id=other, kind="deal_fell_through", title_key="notify.deal_fell_through",
                         params={"code": deal["code"]}, link=link)
            return {"deal_id": deal_id, "outcome": "cancelled", "done_by": []}
        done_by = sorted({*((deal["terms"] or {}).get("done_by") or []), role})
        both = {"buyer", "seller"} <= set(done_by)
        await db.execute(conn, "UPDATE deal.deals SET terms = jsonb_set(terms, '{done_by}', CAST(:d AS jsonb)) WHERE id = :id",
                         {"d": db.jsonb(done_by), "id": deal_id})
        if both:
            await db.execute(conn, "UPDATE deal.deals SET state = 'completed', outcome = 'completed', completed_at = now() "
                                   "WHERE id = :id", {"id": deal_id})
            status = "sold" if deal["transaction_type"] == "sale" else "rented"
            await db.execute(conn, "UPDATE listing.listings SET status = :s WHERE id = :l "
                                   "AND status IN ('active','under_offer','reserved')", {"s": status, "l": deal["listing_id"]})
            await _history(conn, ctx, deal, "completed", "both_confirmed_done")
            for acc in (deal["buyer_account_id"], deal["seller_account_id"]):
                await notify(conn, account_id=acc, kind="review_invite", title_key="notify.review_invite",
                             params={"code": deal["code"]}, link=link)
        else:
            await audit(conn, ctx, action="deal.confirm_done", target_type="deal", target_id=deal_id, after={"side": role})
            await notify(conn, account_id=other, kind="deal_confirm_done", title_key="notify.deal_confirm_done",
                         params={"code": deal["code"]}, link=link, dedupe_window_s=86400)
    return {"deal_id": deal_id, "outcome": "completed" if both else None, "done_by": done_by}


async def _history(conn: AsyncConnection, ctx: RequestContext, deal: dict[str, Any], to_state: str, event: str) -> None:
    await db.execute(conn, "INSERT INTO deal.state_history (deal_id, from_state, to_state, event, actor_account_id, actor_kind) "
                           "VALUES (:d, :f, :t, :e, :a, :k)",
                     {"d": deal["id"], "f": deal["state"], "t": to_state, "e": event, "a": ctx.actor.account_id,
                      "k": ctx.actor.kind})
    await audit(conn, ctx, action=f"deal.{event}", target_type="deal", target_id=deal["id"],
                before={"state": deal["state"]}, after={"state": to_state})
    await emit(conn, ctx, event_type="deal.state_changed", aggregate_type="deal", aggregate_id=deal["id"],
               payload={"from": deal["state"], "to": to_state, "event": event})
