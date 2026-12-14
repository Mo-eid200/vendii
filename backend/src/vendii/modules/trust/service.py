"""Gather trust facts with SQL, compute with the engine, store; public reports; duplicate detection."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, NotFound
from vendii.core.outbox import emit
from vendii.core.platform_settings import setting_int
from vendii.modules.trust.engine import Facts, compute

MODEL_VERSION = "trust-v1"

FACTS_SQL = """
SELECT a.id, a.kind, a.created_at,
  coalesce(u.phone_verified_at IS NOT NULL, false) AS phone_verified,
  coalesce(u.email_verified_at IS NOT NULL, false) AS email_verified,
  EXISTS (SELECT 1 FROM identity.verifications v WHERE v.account_id = a.id AND v.kind = 'identity' AND v.status = 'verified') AS identity_verified,
  (o.verified_at IS NOT NULL OR EXISTS (SELECT 1 FROM identity.verifications v WHERE v.account_id = a.id
     AND v.kind = 'business' AND v.status = 'verified')) AS business_verified,
  coalesce(bp.license_status IN ('verified_manual','verified_registry'), false) AS licensed_agent,
  extract(day FROM now() - a.created_at)::int AS age_days,
  (SELECT count(*) FROM deal.deals d WHERE (d.seller_account_id = a.id OR d.buyer_account_id = a.id) AND d.outcome = 'completed') AS completed,
  (SELECT count(*) FROM deal.deals d WHERE (d.seller_account_id = a.id OR d.buyer_account_id = a.id) AND d.outcome = 'cancelled'
     AND d.cancelled_by_side IN ('seller','buyer')) AS cancelled,
  (SELECT count(*) FROM reputation.reviews r WHERE r.subject_account_id = a.id AND r.status = 'published') AS review_count,
  (SELECT avg(overall)::float FROM reputation.reviews r WHERE r.subject_account_id = a.id AND r.status = 'published') AS review_avg,
  (SELECT count(*) FROM trust.reports r WHERE r.subject_type = 'account' AND r.subject_id = a.id AND r.status = 'actioned')
   + (SELECT count(*) FROM trust.reports r JOIN listing.listings l ON l.id = r.subject_id
       WHERE r.subject_type = 'listing' AND l.account_id = a.id AND r.status = 'actioned') AS actioned_reports,
  (SELECT count(*) FROM trust.reports r JOIN listing.listings l ON l.id = r.subject_id
     WHERE r.subject_type = 'listing' AND l.account_id = a.id AND r.status IN ('open','in_review')) AS open_reports,
  (SELECT count(*) FROM trust.signals s WHERE s.subject_type = 'account' AND s.subject_id = a.id AND s.polarity = 'negative'
     AND (s.expires_at IS NULL OR s.expires_at > now()) AND s.occurred_at > now() - interval '180 days') AS negative_signals,
  (SELECT count(*) FROM trust.signals s WHERE s.subject_type = 'account' AND s.subject_id = a.id
     AND s.signal_key = 'image_reused_from_other_account') AS reused_photos
FROM identity.accounts a
LEFT JOIN identity.users u ON u.id = a.user_id
LEFT JOIN identity.organizations o ON o.id = a.organization_id
LEFT JOIN identity.broker_profiles bp ON bp.account_id = a.id
WHERE a.id = ANY(:ids)
"""

# For each conversation where the account is the seller side: was it answered, and how fast?
RESPONSE_SQL = """
WITH conv AS (
  SELECT p.conversation_id,
         (SELECT min(m.created_at) FROM messaging.messages m WHERE m.conversation_id = p.conversation_id
            AND m.sender_account_id IS DISTINCT FROM p.account_id) AS first_in,
         (SELECT min(m.created_at) FROM messaging.messages m WHERE m.conversation_id = p.conversation_id
            AND m.sender_account_id = p.account_id) AS first_out
    FROM messaging.participants p
   WHERE p.account_id = :a AND p.role IN ('seller','broker')
     AND p.joined_at > now() - interval '120 days'
)
SELECT count(*) FILTER (WHERE first_in IS NOT NULL) AS received,
       count(*) FILTER (WHERE first_out > first_in) AS answered,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM first_out - first_in) / 60)
         FILTER (WHERE first_out > first_in) AS median_minutes
  FROM conv
"""


async def recompute(conn: AsyncConnection, account_ids: list[uuid.UUID]) -> int:
    if not account_ids:
        return 0
    rows = await db.fetch_all(conn, FACTS_SQL, {"ids": account_ids})
    for r in rows:
        resp = await db.fetch_one(conn, RESPONSE_SQL, {"a": r["id"]}) or {}
        f = Facts(
            phone_verified=r["phone_verified"], email_verified=r["email_verified"], identity_verified=r["identity_verified"],
            business_verified=bool(r["business_verified"]), licensed_agent=r["licensed_agent"],
            account_age_days=r["age_days"] or 0, completed_deals=r["completed"], cancelled_deals=r["cancelled"],
            review_count=r["review_count"], review_avg=r["review_avg"],
            conversations_received=int(resp.get("received") or 0), conversations_answered=int(resp.get("answered") or 0),
            median_response_minutes=resp.get("median_minutes"), actioned_reports=r["actioned_reports"],
            open_reports=r["open_reports"], negative_signals=r["negative_signals"],
            reused_photo_signals=r["reused_photos"], is_organization=r["kind"] == "organization")
        t = compute(f)
        await db.execute(conn, """
            INSERT INTO trust.scores (account_id, score, components, model_version, response_rate, median_response_minutes,
                                      completed_deals, badges, computed_at)
            VALUES (:a, :s, CAST(:c AS jsonb), :m, :rr, :mr, :cd, :b, now())
            ON CONFLICT (account_id) DO UPDATE SET score = EXCLUDED.score, components = EXCLUDED.components,
              model_version = EXCLUDED.model_version, response_rate = EXCLUDED.response_rate,
              median_response_minutes = EXCLUDED.median_response_minutes, completed_deals = EXCLUDED.completed_deals,
              badges = EXCLUDED.badges, computed_at = now()""",
            {"a": r["id"], "s": t.score, "c": db.jsonb(t.components), "m": MODEL_VERSION,
             "rr": round(t.response_rate * 100, 2) if t.response_rate is not None else None,
             "mr": int(f.median_response_minutes) if f.median_response_minutes is not None else None,
             "cd": f.completed_deals, "b": t.badges})
    return len(rows)


async def recompute_recent(conn: AsyncConnection) -> int:
    """Accounts with anything new in the last 30 minutes, plus accounts never scored (bounded batch)."""
    ids = [r["id"] for r in await db.fetch_all(conn, """
        SELECT DISTINCT id FROM (
          SELECT a.id FROM identity.accounts a LEFT JOIN trust.scores s ON s.account_id = a.id
           WHERE s.account_id IS NULL OR s.computed_at < now() - interval '7 days'
          UNION SELECT subject_id FROM trust.signals WHERE subject_type = 'account' AND occurred_at > now() - interval '30 minutes'
          UNION SELECT sender_account_id FROM messaging.messages WHERE created_at > now() - interval '30 minutes'
          UNION SELECT account_id FROM identity.verifications WHERE updated_at > now() - interval '30 minutes'
        ) x WHERE id IS NOT NULL LIMIT 2000""")]
    return await recompute(conn, ids)


async def badges_for(conn: AsyncConnection, account_id: uuid.UUID) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT score, badges, components, response_rate, median_response_minutes, completed_deals "
                                   "FROM trust.scores WHERE account_id = :a", {"a": account_id})
    return row or {"score": None, "badges": [], "components": {}}


# --- reports -------------------------------------------------------------------------------------------

REPORT_REASONS = ("scam", "duplicate", "wrong_info", "already_sold", "offensive", "fake_photos", "wrong_price", "other")


async def report(ctx: RequestContext, subject_type: str, subject_id: uuid.UUID, reason: str, details: str | None) -> dict[str, Any]:
    reporter = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        table = {"listing": "listing.listings", "account": "identity.accounts", "message": "messaging.messages",
                 "review": "reputation.reviews"}[subject_type]
        if not await db.fetch_val(conn, f"SELECT 1 FROM {table} WHERE id = :id", {"id": subject_id}):
            raise NotFound("not found")
        if subject_type == "listing" and await db.fetch_val(
                conn, "SELECT 1 FROM listing.listings WHERE id = :id AND account_id = :a", {"id": subject_id, "a": reporter}):
            raise Conflict("you cannot report your own listing", code="own_subject")
        if subject_type == "account" and str(subject_id) == str(reporter):
            raise Conflict("you cannot report yourself", code="own_subject")
        if subject_type == "message":
            # Only a message someone else sent into a conversation you are (or were) part of. A report puts the
            # message in front of moderators, so a stranger holding an id must not be able to surface it.
            seen = await db.fetch_one(
                conn, "SELECT m.sender_account_id = :a AS mine FROM messaging.messages m JOIN messaging.participants p "
                      "ON p.conversation_id = m.conversation_id AND p.account_id = :a WHERE m.id = :id",
                {"id": subject_id, "a": reporter})
            if seen is None:
                raise NotFound("not found")
            if seen["mine"]:
                raise Conflict("you cannot report your own message", code="own_subject")
        inserted = await db.fetch_val(
            conn, "INSERT INTO trust.reports (reporter_account_id, subject_type, subject_id, reason, details) "
                  "VALUES (:r, :t, :s, :reason, :d) ON CONFLICT DO NOTHING RETURNING id",
            {"r": reporter, "t": subject_type, "s": subject_id, "reason": reason, "d": (details or "")[:2000] or None})
        if inserted is None:
            return {"status": "already_reported"}
        open_count = await db.fetch_val(conn, "SELECT count(DISTINCT reporter_account_id) FROM trust.reports "
                                              "WHERE subject_type = :t AND subject_id = :s AND status IN ('open','in_review')",
                                        {"t": subject_type, "s": subject_id})
        threshold = await setting_int(conn, "trust.reports_to_open_case", 3, lo=1, hi=100)
        if open_count >= threshold or reason == "scam":
            case = await db.fetch_val(conn, "SELECT id FROM trust.moderation_cases WHERE subject_type = :t AND subject_id = :s "
                                            "AND status <> 'resolved'", {"t": subject_type, "s": subject_id})
            if case is None:
                case = await db.fetch_val(conn, "INSERT INTO trust.moderation_cases (queue, subject_type, subject_id, priority) "
                                                "VALUES ('reports', :t, :s, :p) RETURNING id",
                                          {"t": subject_type, "s": subject_id, "p": 1 if reason == "scam" else 2})
            await db.execute(conn, "UPDATE trust.reports SET case_id = :c WHERE subject_type = :t AND subject_id = :s "
                                   "AND case_id IS NULL", {"c": case, "t": subject_type, "s": subject_id})
        await emit(conn, ctx, event_type="trust.report_received", aggregate_type=subject_type, aggregate_id=subject_id,
                   payload={"reason": reason, "open_reports": open_count})
    return {"status": "received"}


# --- duplicate detection --------------------------------------------------------------------------------

def duplicate_probability(a: dict[str, Any], b: dict[str, Any], *, image_matches: int, distance_m: float | None) -> tuple[int, dict[str, Any]]:
    """0–100 likelihood that two listings are the same item. Pure, explainable components."""
    comp: dict[str, Any] = {"image_matches": image_matches}
    score = 0.0
    if image_matches:
        score += min(55, 30 + 10 * image_matches)
    if distance_m is not None:
        comp["geo_m"] = round(distance_m)
        score += 20 if distance_m <= 50 else 12 if distance_m <= 200 else 0
    elif a.get("location_id") and a.get("location_id") == b.get("location_id"):
        comp["same_area"] = True
        score += 8
    pa, pb = a.get("price_eur_minor"), b.get("price_eur_minor")
    if pa and pb:
        diff = abs(pa - pb) / max(pa, pb)
        comp["price_diff"] = round(diff, 3)
        score += 10 if diff <= 0.02 else 6 if diff <= 0.1 else 0
    aa, ba = a.get("attributes") or {}, b.get("attributes") or {}
    keys = [k for k in ("bedrooms", "bathrooms", "floor", "make", "model", "year", "fuel_type") if k in aa and k in ba]
    same = sum(1 for k in keys if aa[k] == ba[k])
    for k in ("area_m2", "mileage_km", "land_area_m2"):
        if aa.get(k) and ba.get(k):
            keys.append(k)
            if abs(float(aa[k]) - float(ba[k])) / max(float(aa[k]), float(ba[k])) <= 0.05:
                same += 1
    if keys:
        comp["attrs"] = round(same / len(keys), 2)
        score += 15 * same / len(keys)
    words_a = set(str(a.get("title", "")).lower().split())
    words_b = set(str(b.get("title", "")).lower().split())
    if words_a and words_b:
        jac = len(words_a & words_b) / len(words_a | words_b)
        comp["text"] = round(jac, 2)
        score += 10 * jac
    return min(100, round(score)), comp
