"""Reviews after a completed deal.

Only the people of a deal that really completed can review each other (buyer ↔ seller, and either of them ↔ the
broker), once each, within `reviews.window_days` of completion. Reviews are double-blind: nobody sees what the other
side wrote until both have written, or the window closes — so nobody adjusts their review to the one they received.
A published review can get one public reply from the person it is about. Staff can hide a review (moderation queue).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int

# Who may review whom on a deal (reviewer's side → roles they can review).
CAN_REVIEW: dict[str, tuple[str, ...]] = {"buyer": ("seller", "broker"), "seller": ("buyer", "broker"),
                                          "broker": ("buyer", "seller")}
SIDE_COL = {"buyer": "buyer_account_id", "seller": "seller_account_id", "broker": "broker_account_id"}
MAX_BODY = 2000


def _side(deal: dict[str, Any], account_id: uuid.UUID | None) -> str:
    for side, col in SIDE_COL.items():
        if account_id is not None and deal[col] == account_id:
            return side
    raise Forbidden("you are not part of this deal")


async def _window(conn: AsyncConnection) -> int:
    return await setting_int(conn, "reviews.window_days", 30, lo=1, hi=365)


async def _load_deal(conn: AsyncConnection, deal_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT id, code, state, outcome, completed_at, buyer_account_id, seller_account_id, "
                                   "broker_account_id, listing_snapshot, terms FROM deal.deals WHERE id = :id"
                                   + (" FOR UPDATE" if lock else ""), {"id": deal_id})
    if row is None:
        raise NotFound("deal not found")
    return dict(row)


async def _dimensions(conn: AsyncConnection, role: str) -> list[dict[str, Any]]:
    rows = await db.fetch_all(conn, "SELECT key, label_i18n FROM reputation.dimensions WHERE role = :r ORDER BY sort_order",
                              {"r": role})
    return [dict(r) for r in rows]


async def deal_reviews(ctx: RequestContext, deal_id: uuid.UUID) -> dict[str, Any]:
    """What the acting account can review on this deal, what it already wrote, and (once published) what it got."""
    me = ctx.actor.require_account()
    async with db.read_only() as conn:
        deal = await _load_deal(conn, deal_id)
        side = _side(deal, me)
        window = await _window(conn)
        open_ = bool(deal["outcome"] == "completed" and deal["completed_at"] is not None and await db.fetch_val(
            conn, "SELECT CAST(:c AS timestamptz) + make_interval(days => :w) > now()", {"c": deal["completed_at"], "w": window}))
        rows = await db.fetch_all(conn, """
            SELECT id, reviewer_account_id, subject_account_id, subject_role, overall, dimensions, body, status,
                   publish_after, reply_body, replied_at, created_at
              FROM reputation.reviews WHERE deal_id = :d AND status <> 'removed'""", {"d": deal_id})
        names = {r["id"]: r["display_name"] for r in await db.fetch_all(
            conn, "SELECT id, display_name FROM identity.accounts WHERE id = ANY(:ids)",
            {"ids": [deal[c] for c in SIDE_COL.values() if deal[c] is not None]})}
        targets = []
        for role in CAN_REVIEW[side]:
            subject = deal[SIDE_COL[role]]
            if subject is None or subject == me:
                continue
            mine = next((dict(r) for r in rows if r["reviewer_account_id"] == me and r["subject_role"] == role), None)
            theirs_exists = any(r["reviewer_account_id"] == subject and r["subject_account_id"] == me for r in rows)
            targets.append({"subject_role": role, "subject_account_id": subject, "subject_name": names.get(subject),
                            "dimensions": await _dimensions(conn, role), "mine": mine,
                            "they_reviewed_you": theirs_exists})
        received = [dict(r) for r in rows if r["subject_account_id"] == me and r["status"] == "published"]
    return {"deal_id": deal_id, "code": deal["code"], "side": side, "open": open_, "window_days": window,
            "outcome": deal["outcome"], "done_by": (deal["terms"] or {}).get("done_by") or [],
            "completed_at": deal["completed_at"], "targets": targets, "received": received}


async def submit(ctx: RequestContext, deal_id: uuid.UUID, *, subject_role: str, overall: int,
                 dimensions: dict[str, int], body: str | None, locale: str | None) -> dict[str, Any]:
    me = ctx.actor.require_account()
    if not 1 <= overall <= 5:
        raise ValidationFailed("overall must be 1..5", code="bad_rating")
    text = (body or "").strip() or None
    if text and len(text) > MAX_BODY:
        raise ValidationFailed("review too long", code="review_too_long")
    async with db.transaction(ctx) as conn:
        deal = await _load_deal(conn, deal_id, lock=True)
        side = _side(deal, me)
        if deal["outcome"] != "completed" or deal["completed_at"] is None:
            raise NotAvailable("you can review once the deal is completed", code="deal_not_completed")
        window = await _window(conn)
        publish_after = await db.fetch_val(conn, "SELECT CAST(:c AS timestamptz) + make_interval(days => :w)",
                                           {"c": deal["completed_at"], "w": window})
        if await db.fetch_val(conn, "SELECT now() > CAST(:p AS timestamptz)", {"p": publish_after}):
            raise NotAvailable("the time to review this deal has passed", code="review_window_closed")
        if subject_role not in CAN_REVIEW[side]:
            raise ValidationFailed("you cannot review that side of the deal", code="bad_subject")
        subject = deal[SIDE_COL[subject_role]]
        if subject is None or subject == me:
            raise ValidationFailed("nobody to review on that side", code="bad_subject")
        allowed = {d["key"] for d in await _dimensions(conn, subject_role)}
        dims = {k: int(v) for k, v in (dimensions or {}).items() if k in allowed}
        if any(not 1 <= v <= 5 for v in dims.values()):
            raise ValidationFailed("ratings must be 1..5", code="bad_rating")
        rid = await db.fetch_val(conn, """
            INSERT INTO reputation.reviews (deal_id, reviewer_account_id, subject_account_id, subject_role, overall,
                                            dimensions, body, body_locale, status, publish_after)
            VALUES (:d, :me, :s, :role, :o, CAST(:dims AS jsonb), :b,
                    (SELECT code FROM i18n.languages WHERE code = :loc), 'pending', :pa)
            ON CONFLICT DO NOTHING RETURNING id""",
            {"d": deal_id, "me": me, "s": subject, "role": subject_role, "o": overall, "dims": db.jsonb(dims),
             "b": text, "loc": locale, "pa": publish_after})
        if rid is None:
            raise Conflict("you already reviewed this", code="already_reviewed")
        await audit(conn, ctx, action="review.create", target_type="review", target_id=rid,
                    after={"deal": str(deal_id), "role": subject_role, "overall": overall})
        # Double-blind: when the other person already reviewed us on this deal, both go public now.
        theirs = await db.fetch_val(conn, """
            SELECT id FROM reputation.reviews WHERE deal_id = :d AND reviewer_account_id = :s
               AND subject_account_id = :me AND status = 'pending'""", {"d": deal_id, "s": subject, "me": me})
        from vendii.modules.notify.service import notify

        if theirs is not None:
            await _publish(conn, [rid, theirs])
        else:
            await notify(conn, account_id=subject, kind="review_received", title_key="notify.review_received",
                         params={"code": deal["code"]}, link=f"/account/deals/{deal_id}", dedupe_window_s=3600)
    return {"id": rid, "status": "published" if theirs is not None else "pending", "publish_after": publish_after}


async def _publish(conn: AsyncConnection, ids: list[uuid.UUID]) -> int:
    from vendii.modules.notify.service import notify

    rows = await db.fetch_all(conn, """
        UPDATE reputation.reviews r SET status = 'published' FROM deal.deals d
         WHERE r.id = ANY(:ids) AND r.status = 'pending' AND d.id = r.deal_id
        RETURNING r.subject_account_id, r.subject_role, r.deal_id, d.code""", {"ids": ids})
    for r in rows:
        await recompute(conn, r["subject_account_id"], r["subject_role"])
        await notify(conn, account_id=r["subject_account_id"], kind="review_published", title_key="notify.review_published",
                     params={"code": r["code"]}, link=f"/account/deals/{r['deal_id']}")
    return len(rows)


async def recompute(conn: AsyncConnection, account_id: uuid.UUID, role: str) -> None:
    """Refresh the account's rating for one role from its published reviews."""
    await db.execute(conn, """
        INSERT INTO reputation.summaries (account_id, role, review_count, avg_overall, dimensions, updated_at)
        SELECT :a, :r, count(*), round(avg(overall)::numeric, 2),
               coalesce((SELECT jsonb_object_agg(k, v) FROM (
                   SELECT d.key AS k, round(avg(d.value::numeric), 2) AS v
                     FROM reputation.reviews rr, jsonb_each_text(rr.dimensions) d
                    WHERE rr.subject_account_id = :a AND rr.subject_role = :r AND rr.status = 'published'
                    GROUP BY d.key) x), '{}'::jsonb), now()
          FROM reputation.reviews WHERE subject_account_id = :a AND subject_role = :r AND status = 'published'
        ON CONFLICT (account_id, role) DO UPDATE SET review_count = EXCLUDED.review_count,
               avg_overall = EXCLUDED.avg_overall, dimensions = EXCLUDED.dimensions, updated_at = now()""",
                     {"a": account_id, "r": role})


async def tick(conn: AsyncConnection) -> int:
    """Publish reviews whose double-blind window has closed; keep summaries right after staff hide one."""
    ids = [r["id"] for r in await db.fetch_all(conn, "SELECT id FROM reputation.reviews WHERE status = 'pending' "
                                                     "AND publish_after <= now() LIMIT 500")]
    n = await _publish(conn, ids) if ids else 0
    stale = await db.fetch_all(conn, """
        SELECT s.account_id, s.role FROM reputation.summaries s
         WHERE s.review_count <> (SELECT count(*) FROM reputation.reviews r WHERE r.subject_account_id = s.account_id
                                     AND r.subject_role = s.role AND r.status = 'published') LIMIT 200""")
    for s in stale:
        await recompute(conn, s["account_id"], s["role"])
    return n


async def reply(ctx: RequestContext, review_id: uuid.UUID, text: str) -> dict[str, Any]:
    me = ctx.actor.require_account()
    body = (text or "").strip()
    if not body or len(body) > MAX_BODY:
        raise ValidationFailed("write a reply (up to 2000 characters)", code="bad_reply")
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(conn, "SELECT subject_account_id, status, reply_body FROM reputation.reviews "
                                       "WHERE id = :id FOR UPDATE", {"id": review_id})
        if row is None or row["status"] != "published":
            raise NotFound("review not found")
        if row["subject_account_id"] != me:
            raise Forbidden("only the person reviewed can reply")
        if row["reply_body"]:
            raise Conflict("you already replied", code="already_replied")
        await db.execute(conn, "UPDATE reputation.reviews SET reply_body = :b, replied_at = now() WHERE id = :id",
                         {"b": body, "id": review_id})
        await audit(conn, ctx, action="review.reply", target_type="review", target_id=review_id)
    return {"id": review_id, "reply_body": body}


async def to_write(ctx: RequestContext) -> list[dict[str, Any]]:
    """Completed deals of the acting account still waiting for its review (inside the window)."""
    me = ctx.actor.require_account()
    async with db.read_only() as conn:
        window = await _window(conn)
        rows = await db.fetch_all(conn, """
            SELECT d.id, d.code, d.negotiation_id, d.completed_at, d.listing_snapshot->>'title' AS title,
                   d.completed_at + make_interval(days => :w) AS closes_at
              FROM deal.deals d
             WHERE d.outcome = 'completed' AND d.completed_at > now() - make_interval(days => :w)
               AND :me IN (d.buyer_account_id, d.seller_account_id, d.broker_account_id)
               AND NOT EXISTS (SELECT 1 FROM reputation.reviews r WHERE r.deal_id = d.id AND r.reviewer_account_id = :me)
             ORDER BY d.completed_at DESC LIMIT 50""", {"me": me, "w": window})
    return [dict(r) for r in rows]


async def public(handle_or_id: str, *, offset: int = 0, limit: int = 20) -> dict[str, Any]:
    """An account's published reviews, newest first, with its ratings per role."""
    async with db.read_only() as conn:
        acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE (handle = :h OR id::text = :h) "
                                       "AND status <> 'closed'", {"h": handle_or_id.lower()})
        if acc is None:
            raise NotFound("profile not found")
        rows = await db.fetch_all(conn, """
            SELECT r.id, r.subject_role, r.overall, r.dimensions, r.body, r.body_locale, r.reply_body, r.replied_at,
                   r.created_at, a.display_name AS reviewer_name, a.kind AS reviewer_kind,
                   d.listing_snapshot->>'title' AS listing_title
              FROM reputation.reviews r
              JOIN identity.accounts a ON a.id = r.reviewer_account_id
              LEFT JOIN deal.deals d ON d.id = r.deal_id
             WHERE r.subject_account_id = :a AND r.status = 'published'
             ORDER BY r.created_at DESC OFFSET :o LIMIT :l""", {"a": acc, "o": max(offset, 0), "l": min(max(limit, 1), 50)})
        summary = await db.fetch_all(conn, "SELECT role, review_count, avg_overall, dimensions FROM reputation.summaries "
                                           "WHERE account_id = :a AND review_count > 0 ORDER BY review_count DESC",
                                     {"a": acc})
        labels = {(d["role"], d["key"]): d["label_i18n"] for d in await db.fetch_all(
            conn, "SELECT role, key, label_i18n FROM reputation.dimensions")}
    items = []
    for r in rows:
        item = dict(r)
        # People show by first name only (enough to be real, not enough to be looked up); businesses by name.
        if r["reviewer_kind"] == "individual":
            item["reviewer_name"] = (r["reviewer_name"] or "").split(" ")[0] or None
        items.append(item)
    return {"items": items, "summary": [
        {**dict(s), "dimension_labels": {k: labels.get((s["role"], k)) for k in (s["dimensions"] or {})}} for s in summary],
        "next_offset": offset + len(items) if len(items) == limit else None}
