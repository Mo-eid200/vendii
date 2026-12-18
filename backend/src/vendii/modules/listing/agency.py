"""Agency tools around listings: who in the agency may do what, the leads board, the team on the agency's page,
and the agent who handles each listing.

Leads are not a second copy of anything. Every buyer who wrote about one of the agency's listings, or asked to
view one, is already a conversation or an appointment; listing.leads only keeps what the agency adds on top: a
stage, the colleague who owns it and a private note. Managers see and assign every lead; an agent sees the leads
that are theirs (assigned to them, or on a listing they handle). Contact details never leave the conversation: the
board shows the buyer's public name and links to the chat or the viewing.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Any, Literal

import pydantic
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound, ValidationFailed
from vendii.core.outbox import audit

MANAGERS = ("owner", "admin", "manager")
SELLERS = ("owner", "admin", "manager", "agent")
STAGES = ("new", "contacted", "viewing", "offer", "won", "lost")
LEAD_DAYS = 180
Stage = Literal["new", "contacted", "viewing", "offer", "won", "lost"]


async def org_role(conn: AsyncConnection, account_id: uuid.UUID | None, user_id: uuid.UUID | None) -> dict[str, Any] | None:
    if account_id is None or user_id is None:
        return None
    return await db.fetch_one(conn, """
        SELECT a.id, a.organization_id, a.display_name, a.handle, m.role FROM identity.accounts a
          JOIN identity.organization_members m ON m.organization_id = a.organization_id
         WHERE a.id = :a AND a.kind = 'organization' AND a.status = 'active' AND m.user_id = :u
           AND m.removed_at IS NULL""", {"a": account_id, "u": user_id})


async def require_role(conn: AsyncConnection, ctx: RequestContext, roles: tuple[str, ...]) -> dict[str, Any]:
    row = await org_role(conn, ctx.actor.account_id, ctx.actor.user_id)
    if row is None:
        raise NotFound("switch to your agency's account first", code="not_a_business")
    if row["role"] not in roles:
        raise Forbidden("only the agency's managers can do this", code="agency_manager_only")
    return row


async def require_manager(conn: AsyncConnection, ctx: RequestContext) -> dict[str, Any]:
    return await require_role(conn, ctx, MANAGERS)


# --- leads ----------------------------------------------------------------------------------------------------

LEADS_SQL = f"""
WITH mine AS (
  SELECT l.id, l.public_code, l.title, l.agent_user_id, l.created_by_user_id, l.account_id,
         coalesce(l.managed_by_account_id, l.account_id) AS manager_id
    FROM listing.listings l
   WHERE (l.account_id = :a OR l.managed_by_account_id = :a) AND l.deleted_at IS NULL
), raw AS (
  SELECT 'conversation'::text AS source, c.id AS source_id, c.listing_id, p.account_id AS contact_account_id,
         c.created_at, coalesce(c.last_message_at, c.created_at) AS activity_at, NULL::timestamptz AS viewing_at,
         NULL::text AS viewing_status
    FROM messaging.conversations c
    JOIN mine m ON m.id = c.listing_id
    JOIN LATERAL (SELECT p.account_id FROM messaging.participants p
                   WHERE p.conversation_id = c.id AND p.account_id NOT IN (:a, m.account_id, m.manager_id)
                     AND p.account_id NOT IN (SELECT ma.id FROM identity.accounts ma
                                               JOIN identity.organization_members om ON om.user_id = ma.user_id
                                              WHERE om.organization_id = :o AND om.removed_at IS NULL)
                   ORDER BY p.joined_at LIMIT 1) p ON true
   WHERE c.kind = 'listing' AND c.created_at > now() - make_interval(days => {LEAD_DAYS})
  UNION ALL
  SELECT 'viewing', ap.id, ap.listing_id, ap.organizer_account_id, ap.created_at,
         greatest(ap.updated_at, ap.created_at), lower(ap.time_range), ap.status
    FROM scheduling.appointments ap
    JOIN mine m ON m.id = ap.listing_id
   WHERE ap.kind IN ('viewing', 'virtual_viewing') AND ap.organizer_account_id <> :a
     AND ap.created_at > now() - make_interval(days => {LEAD_DAYS})
)
SELECT r.source, r.source_id, r.listing_id, m.public_code, m.title AS listing_title, r.created_at, r.activity_at,
       r.viewing_at, r.viewing_status,
       coalesce(ld.stage, CASE WHEN r.source = 'viewing' THEN 'viewing' ELSE 'new' END) AS stage,
       coalesce(ld.assignee_user_id, m.agent_user_id) AS assignee_user_id, ld.note, ld.updated_at AS stage_updated_at,
       ca.display_name AS contact_name, ca.handle AS contact_handle,
       aa.display_name AS assignee_name
  FROM raw r
  JOIN mine m ON m.id = r.listing_id
  JOIN identity.accounts ca ON ca.id = r.contact_account_id
  LEFT JOIN listing.leads ld ON ld.account_id = :a AND ld.source = r.source AND ld.source_id = r.source_id
  LEFT JOIN identity.accounts aa ON aa.user_id = coalesce(ld.assignee_user_id, m.agent_user_id) AND aa.kind = 'individual'
"""


async def _leads(conn: AsyncConnection, agency: dict[str, Any], ctx: RequestContext, *, stage: str | None,
                 assignee: str | None, listing_id: uuid.UUID | None, source: str | None,
                 limit: int) -> list[dict[str, Any]]:
    where = ["true"]
    p: dict[str, Any] = {"a": agency["id"], "o": agency["organization_id"], "n": limit}
    if agency["role"] not in MANAGERS:
        where.append("x.assignee_user_id = :me")
        p["me"] = ctx.actor.user_id
    if stage:
        if stage not in STAGES:
            raise ValidationFailed("unknown stage", code="bad_stage")
        where.append("x.stage = :stage")
        p["stage"] = stage
    if assignee == "none":
        where.append("x.assignee_user_id IS NULL")
    elif assignee == "me":
        where.append("x.assignee_user_id = :as")
        p["as"] = ctx.actor.user_id
    elif assignee:
        try:
            p["as"] = uuid.UUID(assignee)
        except ValueError as exc:
            raise ValidationFailed("bad assignee", code="bad_assignee") from exc
        where.append("x.assignee_user_id = :as")
    if listing_id:
        where.append("x.listing_id = :l")
        p["l"] = listing_id
    if source:
        if source not in ("conversation", "viewing"):
            raise ValidationFailed("unknown source", code="bad_source")
        where.append("x.source = :src")
        p["src"] = source
    return await db.fetch_all(conn, f"SELECT x.* FROM ({LEADS_SQL}) x WHERE {' AND '.join(where)} "
                                    "ORDER BY x.activity_at DESC, x.source_id DESC LIMIT :n", p)


async def leads(ctx: RequestContext, *, stage: str | None = None, assignee: str | None = None,
                listing_id: uuid.UUID | None = None, source: str | None = None, limit: int = 300) -> dict[str, Any]:
    async with db.read_only() as conn:
        agency = await require_role(conn, ctx, SELLERS)
        rows = await _leads(conn, agency, ctx, stage=stage, assignee=assignee, listing_id=listing_id, source=source,
                            limit=min(max(limit, 1), 500))
        everything = await _leads(conn, agency, ctx, stage=None, assignee=None, listing_id=None, source=None,
                                  limit=5000) if (stage or assignee or listing_id or source) else rows
        team = await team_members(conn, agency["organization_id"], roles=SELLERS)
    counts = {st: 0 for st in STAGES}
    for r in everything:
        counts[r["stage"]] = counts.get(r["stage"], 0) + 1
    return {"items": rows, "counts": counts, "team": team, "can_assign": agency["role"] in MANAGERS,
            "days": LEAD_DAYS}


class LeadPatch(pydantic.BaseModel):
    stage: Stage | None = None
    assignee_user_id: uuid.UUID | None = None
    unassign: bool = False
    note: str | None = pydantic.Field(default=None, max_length=1000)


async def update_lead(ctx: RequestContext, source: str, source_id: uuid.UUID, body: LeadPatch) -> dict[str, Any]:
    if source not in ("conversation", "viewing"):
        raise ValidationFailed("unknown source", code="bad_source")
    async with db.transaction(ctx) as conn:
        agency = await require_role(conn, ctx, SELLERS)
        found = await db.fetch_one(conn, f"SELECT x.* FROM ({LEADS_SQL}) x WHERE x.source = :src AND x.source_id = :sid",
                                   {"a": agency["id"], "o": agency["organization_id"], "src": source, "sid": source_id})
        if found is None:
            raise NotFound("lead not found")
        manager = agency["role"] in MANAGERS
        if not manager and found["assignee_user_id"] != ctx.actor.user_id:
            raise Forbidden("this lead belongs to a colleague", code="lead_not_yours")
        assignee = found["assignee_user_id"]
        if body.unassign or body.assignee_user_id is not None:
            if not manager:
                raise Forbidden("only managers hand leads to colleagues", code="agency_manager_only")
            assignee = None if body.unassign else body.assignee_user_id
            if assignee is not None and not await db.fetch_val(conn, """
                    SELECT 1 FROM identity.organization_members WHERE organization_id = :o AND user_id = :u
                       AND removed_at IS NULL AND role IN ('owner','admin','manager','agent')""",
                    {"o": agency["organization_id"], "u": assignee}):
                raise ValidationFailed("pick someone in your team", code="bad_assignee")
        stage = body.stage or found["stage"]
        note = found["note"] if body.note is None else (body.note.strip() or None)
        await db.execute(conn, """
            INSERT INTO listing.leads (account_id, source, source_id, stage, assignee_user_id, note, updated_by)
            VALUES (:a, :src, :sid, :st, :as, :n, :u)
            ON CONFLICT (account_id, source, source_id) DO UPDATE SET stage = EXCLUDED.stage,
              assignee_user_id = EXCLUDED.assignee_user_id, note = EXCLUDED.note, updated_by = EXCLUDED.updated_by""",
            {"a": agency["id"], "src": source, "sid": source_id, "st": stage, "as": assignee, "n": note,
             "u": ctx.actor.user_id})
        if assignee != found["assignee_user_id"] or stage != found["stage"]:
            await audit(conn, ctx, action="lead.update", target_type=source, target_id=source_id,
                        before={"stage": found["stage"], "assignee": str(found["assignee_user_id"] or "")},
                        after={"stage": stage, "assignee": str(assignee or "")})
        if assignee and assignee != found["assignee_user_id"] and assignee != ctx.actor.user_id:
            from vendii.modules.notify.service import notify

            person = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u AND kind = 'individual'",
                                        {"u": assignee})
            if person:
                await notify(conn, account_id=person, kind="lead_assigned", title_key="notify.lead_assigned",
                             params={"title": found["listing_title"], "agency": agency["display_name"]},
                             link="/account/business/leads")
        row = await db.fetch_one(conn, f"SELECT x.* FROM ({LEADS_SQL}) x WHERE x.source = :src AND x.source_id = :sid",
                                 {"a": agency["id"], "o": agency["organization_id"], "src": source, "sid": source_id})
    return row or {}


def _cell(v: Any) -> str:
    """Spreadsheet-safe: a cell that starts like a formula is kept as text."""
    if v is None:
        return ""
    s = v.isoformat(timespec="minutes") if isinstance(v, datetime) else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


async def leads_csv(ctx: RequestContext, *, stage: str | None = None, assignee: str | None = None) -> str:
    async with db.read_only() as conn:
        agency = await require_role(conn, ctx, SELLERS)
        rows = await _leads(conn, agency, ctx, stage=stage, assignee=assignee, listing_id=None, source=None, limit=5000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["source", "listing_code", "listing_title", "contact", "stage", "assignee", "note", "first_contact",
                "last_activity", "viewing_at", "viewing_status"])
    for r in rows:
        w.writerow([_cell(x) for x in (r["source"], r["public_code"], r["listing_title"], r["contact_name"], r["stage"],
                                       r["assignee_name"], r["note"], r["created_at"], r["activity_at"], r["viewing_at"],
                                       r["viewing_status"])])
    return buf.getvalue()


# --- team -----------------------------------------------------------------------------------------------------

async def team_members(conn: AsyncConnection, organization_id: uuid.UUID, *, roles: tuple[str, ...],
                       public_only: bool = False) -> list[dict[str, Any]]:
    return await db.fetch_all(conn, f"""
        SELECT m.user_id, m.role, m.title, m.show_on_profile, pa.display_name, pa.handle, pa.avatar_media_id
          FROM identity.organization_members m
          LEFT JOIN identity.accounts pa ON pa.user_id = m.user_id AND pa.kind = 'individual'
         WHERE m.organization_id = :o AND m.removed_at IS NULL AND m.role = ANY(:r)
               {"AND m.show_on_profile AND pa.status = 'active'" if public_only else ""}
         ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 WHEN 'manager' THEN 2 ELSE 3 END, m.joined_at""",
        {"o": organization_id, "r": list(roles)})


class TeamMe(pydantic.BaseModel):
    show_on_profile: bool
    title: str | None = pydantic.Field(default=None, max_length=60)


async def set_my_team_card(ctx: RequestContext, body: TeamMe) -> dict[str, Any]:
    """Only the person themselves puts their name on the agency's public page."""
    async with db.transaction(ctx) as conn:
        agency = await require_role(conn, ctx, SELLERS)
        await db.execute(conn, "UPDATE identity.organization_members SET show_on_profile = :s, "
                               "title = coalesce(:t, title) WHERE organization_id = :o AND user_id = :u",
                         {"s": body.show_on_profile, "t": (body.title or "").strip() or None,
                          "o": agency["organization_id"], "u": ctx.actor.user_id})
        await audit(conn, ctx, action="organization.team_card", target_type="organization",
                    target_id=agency["organization_id"], after={"show_on_profile": body.show_on_profile})
        return {"show_on_profile": body.show_on_profile}


async def hide_member(ctx: RequestContext, user_id: uuid.UUID) -> None:
    """Managers can take anyone off the public page (they cannot put anyone on it)."""
    async with db.transaction(ctx) as conn:
        agency = await require_manager(conn, ctx)
        n = await db.fetch_val(conn, "UPDATE identity.organization_members SET show_on_profile = false "
                                     "WHERE organization_id = :o AND user_id = :u AND removed_at IS NULL RETURNING 1",
                               {"o": agency["organization_id"], "u": user_id})
        if not n:
            raise NotFound("not a member of this business")
        await audit(conn, ctx, action="organization.team_hide", target_type="organization",
                    target_id=agency["organization_id"], after={"user_id": str(user_id)})


async def public_team(handle_or_id: str) -> list[dict[str, Any]]:
    from vendii.modules.profiles.service import picture_urls

    async with db.read_only() as conn:
        acc = await db.fetch_one(conn, "SELECT id, organization_id FROM identity.accounts WHERE (handle = :h OR id::text = :h) "
                                       "AND status = 'active' AND kind = 'organization' AND is_public",
                                 {"h": handle_or_id.lower()})
        if acc is None:
            return []
        people = await team_members(conn, acc["organization_id"], roles=SELLERS, public_only=True)
        counts = {r["u"]: r["n"] for r in await db.fetch_all(conn, """
            SELECT coalesce(agent_user_id, created_by_user_id) AS u, count(*)::int AS n FROM listing.listings
             WHERE account_id = :a AND status = 'active' AND deleted_at IS NULL GROUP BY 1""", {"a": acc["id"]})}
        pics = await picture_urls(conn, [p["avatar_media_id"] for p in people])
    return [{"user_id": p["user_id"], "name": p["display_name"], "handle": p["handle"], "title": p["title"],
             "role": p["role"], "picture": pics.get(str(p["avatar_media_id"])) if p["avatar_media_id"] else None,
             "active_listings": counts.get(p["user_id"], 0)} for p in people if p["display_name"]]


class AgentIn(pydantic.BaseModel):
    user_id: uuid.UUID | None = None


async def set_listing_agent(ctx: RequestContext, listing_id: uuid.UUID, body: AgentIn) -> dict[str, Any]:
    from vendii.modules.listing.service import show_in_search

    async with db.transaction(ctx) as conn:
        agency = await require_manager(conn, ctx)
        cur = await db.fetch_one(conn, "SELECT id, account_id, agent_user_id FROM listing.listings WHERE id = :l "
                                       "AND deleted_at IS NULL FOR UPDATE", {"l": listing_id})
        if cur is None or cur["account_id"] != agency["id"]:
            raise NotFound("listing not found")
        if body.user_id is not None and not await db.fetch_val(conn, """
                SELECT 1 FROM identity.organization_members WHERE organization_id = :o AND user_id = :u
                   AND removed_at IS NULL AND role IN ('owner','admin','manager','agent')""",
                {"o": agency["organization_id"], "u": body.user_id}):
            raise ValidationFailed("pick someone in your team", code="bad_assignee")
        await db.execute(conn, "UPDATE listing.listings SET agent_user_id = :u WHERE id = :l",
                         {"u": body.user_id, "l": listing_id})
        await audit(conn, ctx, action="listing.agent", target_type="listing", target_id=listing_id,
                    before={"agent": str(cur["agent_user_id"] or "")}, after={"agent": str(body.user_id or "")})
        await show_in_search(conn, listing_id)
    return {"listing_id": listing_id, "agent_user_id": body.user_id}


# --- team performance -------------------------------------------------------------------------------------------
# Each listing counts for the colleague who handles it: the agent a manager assigned, else whoever posted it. A
# closed deal counts in the period it was marked sold or rented, even after the listing has left the site.

PERIODS = {"7d": 7, "30d": 30, "90d": 90, "365d": 365}

PERFORMANCE_SQL = """
WITH ls AS (
  SELECT l.id, coalesce(l.agent_user_id, l.created_by_user_id) AS uid, l.status, l.created_at, l.deleted_at
    FROM listing.listings l WHERE l.account_id = :a
),
counts AS (
  SELECT uid,
         count(*) FILTER (WHERE created_at >= :since) AS posted,
         count(*) FILTER (WHERE deleted_at IS NULL AND status IN ('active','reserved','under_offer')) AS live,
         count(*) FILTER (WHERE deleted_at IS NULL AND status = 'pending_review') AS in_review,
         count(*) FILTER (WHERE deleted_at IS NULL AND status = 'draft') AS drafts,
         count(*) FILTER (WHERE deleted_at IS NULL AND status IN ('expired','paused','rejected')) AS stopped
    FROM ls GROUP BY uid
),
closed AS (
  SELECT ls.uid,
         count(DISTINCT h.listing_id) FILTER (WHERE h.to_status = 'sold') AS sold,
         count(DISTINCT h.listing_id) FILTER (WHERE h.to_status = 'rented') AS rented
    FROM listing.status_history h JOIN ls ON ls.id = h.listing_id
   WHERE h.to_status IN ('sold','rented') AND h.changed_at >= :since
   GROUP BY ls.uid
),
engagement AS (
  SELECT ls.uid, sum(sd.views) AS views, sum(sd.conversations) AS messages, sum(sd.phone_reveals) AS calls,
         sum(sd.offers) AS offers
    FROM listing.stats_daily sd JOIN ls ON ls.id = sd.listing_id
   WHERE sd.day >= CAST(:since AS date)
   GROUP BY ls.uid
),
people AS (
  SELECT m.user_id AS uid, m.role, m.title, m.removed_at IS NOT NULL AS left_team, m.joined_at
    FROM identity.organization_members m WHERE m.organization_id = :o
)
SELECT coalesce(p.uid, c.uid) AS user_id, p.role, p.title, coalesce(p.left_team, true) AS left_team,
       pa.display_name, pa.handle,
       (SELECT v.storage_key FROM media.variants v WHERE v.asset_id = pa.avatar_media_id AND v.variant = 'square_96') AS avatar,
       coalesce(c.posted, 0) AS posted, coalesce(c.live, 0) AS live, coalesce(c.in_review, 0) AS in_review,
       coalesce(c.drafts, 0) AS drafts, coalesce(c.stopped, 0) AS stopped,
       coalesce(cl.sold, 0) AS sold, coalesce(cl.rented, 0) AS rented,
       coalesce(e.views, 0) AS views, coalesce(e.messages, 0) AS messages, coalesce(e.calls, 0) AS calls,
       coalesce(e.offers, 0) AS offers
  FROM people p
  FULL JOIN counts c ON c.uid = p.uid
  LEFT JOIN closed cl ON cl.uid = coalesce(p.uid, c.uid)
  LEFT JOIN engagement e ON e.uid = coalesce(p.uid, c.uid)
  LEFT JOIN identity.accounts pa ON pa.user_id = coalesce(p.uid, c.uid) AND pa.kind = 'individual'
 -- people who left stay on the board only while they still have listings here
 WHERE (p.uid IS NOT NULL AND NOT p.left_team) OR c.uid IS NOT NULL
 ORDER BY coalesce(cl.sold, 0) + coalesce(cl.rented, 0) DESC, coalesce(c.live, 0) DESC, coalesce(e.views, 0) DESC,
          p.joined_at NULLS LAST
"""

MEMBER_LISTINGS_SQL = """
SELECT l.id, l.public_code, l.title, l.status, l.sector_key, l.price_amount, l.price_currency, l.price_period,
       l.created_at, l.published_at, l.expires_at, l.agent_user_id, l.created_by_user_id,
       coalesce(s.views, 0) AS views, coalesce(s.conversations, 0) AS messages, coalesce(s.phone_reveals, 0) AS calls,
       (SELECT max(h.changed_at) FROM listing.status_history h WHERE h.listing_id = l.id
         AND h.to_status IN ('sold','rented')) AS closed_at,
       (SELECT v.storage_key FROM listing.listing_media lm JOIN media.variants v ON v.asset_id = lm.asset_id
         AND v.variant = 'square_96' WHERE lm.listing_id = l.id ORDER BY lm.is_cover DESC, lm.position LIMIT 1) AS thumb
  FROM listing.listings l LEFT JOIN listing.stats s ON s.listing_id = l.id
 WHERE l.account_id = :a AND coalesce(l.agent_user_id, l.created_by_user_id) = :u
   AND l.deleted_at IS NULL AND l.status <> 'archived'
   AND (CAST(:st AS text) IS NULL
        OR (:st = 'live' AND l.status IN ('active','reserved','under_offer'))
        OR (:st = 'closed' AND l.status IN ('sold','rented'))
        OR (:st = 'open' AND l.status IN ('draft','pending_review','expired','paused','rejected')))
 ORDER BY l.updated_at DESC LIMIT :lim
"""


async def team_performance(ctx: RequestContext, period: str) -> dict[str, Any]:
    """Who posted what, what is live, what sold or rented, and how buyers responded, per colleague. Managers see
    the whole team; an agent sees their own line."""
    from datetime import UTC, timedelta

    days = PERIODS.get(period)
    if days is None:
        raise ValidationFailed("period must be 7d, 30d, 90d or 365d", code="bad_period")
    since = datetime.now(UTC) - timedelta(days=days)
    async with db.read_only() as conn:
        me = await require_role(conn, ctx, SELLERS)
        rows = await db.fetch_all(conn, PERFORMANCE_SQL, {"a": me["id"], "o": me["organization_id"], "since": since})
    manager = me["role"] in MANAGERS
    people = [dict(r) for r in rows if manager or r["user_id"] == ctx.actor.user_id]
    keys = ("posted", "live", "in_review", "drafts", "stopped", "sold", "rented", "views", "messages", "calls", "offers")
    totals = {k: sum(int(p[k]) for p in people) for k in keys}
    return {"period": period, "since": since, "can_manage": manager, "people": people, "totals": totals}


async def member_listings(ctx: RequestContext, user_id: uuid.UUID, state: str | None, limit: int = 100) -> list[dict[str, Any]]:
    if state not in {None, "live", "closed", "open"}:
        raise ValidationFailed("state must be live, closed or open", code="bad_filter")
    async with db.read_only() as conn:
        me = await require_role(conn, ctx, SELLERS)
        if me["role"] not in MANAGERS and user_id != ctx.actor.user_id:
            raise Forbidden("only the agency's managers can see a colleague's listings", code="agency_manager_only")
        return await db.fetch_all(conn, MEMBER_LISTINGS_SQL, {"a": me["id"], "u": user_id, "st": state, "lim": limit})
