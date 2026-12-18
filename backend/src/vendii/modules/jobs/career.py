"""A person's career profile, the jobs that fit it, and the jobs they applied to.

* The profile belongs to the person's own account, whatever business they are acting for, and it is private:
  employers see only what the person sends with an application.
* It holds the CV profile (read by the AI from their CV, then checked by them) and what they want: roles,
  places, how they work, what kind of contract, and whether they need a visa or work permit.
* "Jobs for you" scores the country's open jobs against it (see match.py) and lists the best fits first.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, field_validator

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound, ValidationFailed
from vendii.modules.jobs import cv, match

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

WorkMode = Literal["on_site", "hybrid", "remote"]
EmploymentType = Literal["full_time", "part_time", "contract", "freelance", "internship", "seasonal"]

POOL = 400            # newest open jobs considered for "jobs for you"
MIN_SHOWN = 35        # below this a job is not a fit worth showing


class CareerIn(BaseModel):
    profile: dict[str, Any] = Field(default_factory=dict)
    cv_asset_id: uuid.UUID | None = None
    cv_name: str | None = Field(default=None, max_length=160)
    target_roles: list[str] = Field(default_factory=list, max_length=5)
    location_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    work_modes: list[WorkMode] = Field(default_factory=list, max_length=3)
    employment_types: list[EmploymentType] = Field(default_factory=list, max_length=6)
    needs_visa: bool = False

    @field_validator("target_roles")
    @classmethod
    def _roles(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for r in v:
            r = " ".join(str(r).split())[:80]
            if r and r.lower() not in {x.lower() for x in out}:
                out.append(r)
        return out


CAREER_SQL = """
SELECT c.profile, c.cv_asset_id, c.cv_name, c.target_roles, c.location_ids, c.work_modes, c.employment_types,
       c.needs_visa, c.updated_at,
       coalesce((SELECT jsonb_agg(jsonb_build_object('id', g.id, 'path', g.path::text, 'name_i18n', g.name_i18n)
                                  ORDER BY array_position(c.location_ids, g.id))
                   FROM geo.locations g WHERE g.id = ANY(c.location_ids)), '[]'::jsonb) AS locations
  FROM identity.career_profiles c WHERE c.account_id = :a
"""

CAREER_BY_USER_SQL = CAREER_SQL.replace("c.account_id = :a", "c.user_id = :u")

# Open jobs in the country, newest first, without the person's own posts and the ones they already applied to.
POOL_SQL = """
SELECT d.card, l.summary, l.description, d.location_path::text AS location_path
  FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id
 WHERE d.country_code = :cc AND d.sector_key = 'jobs' AND d.status = 'active' AND d.group_lead
   AND l.account_id <> ALL(:mine)
   AND NOT EXISTS (SELECT 1 FROM listing.job_applications j WHERE j.listing_id = l.id AND j.applicant_user_id = :u)
   AND (NOT :visa OR d.card #> '{attributes,work_authorization}' ?| ARRAY['visa_sponsorship','work_permit_support']
        OR d.card #>> '{attributes,work_authorization}' IN ('visa_sponsorship','work_permit_support'))
 ORDER BY d.published_at DESC NULLS LAST
 LIMIT :pool
"""

ONE_JOB_SQL = """
SELECT d.card, l.summary, l.description, d.location_path::text AS location_path
  FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id
 WHERE d.listing_id = :id AND d.sector_key = 'jobs'
"""

MY_APPLICATIONS_SQL = """
SELECT j.id, j.status, j.created_at, j.updated_at, j.conversation_id, j.match_score,
       l.id AS listing_id, l.public_code AS code, l.title, l.status AS job_status,
       coalesce(o.trade_name, a.display_name) AS company, a.handle AS company_handle
  FROM listing.job_applications j
  JOIN listing.listings l ON l.id = j.listing_id
  JOIN identity.accounts a ON a.id = l.account_id
  LEFT JOIN identity.organizations o ON o.id = a.organization_id
 WHERE j.applicant_user_id = :u
 ORDER BY j.created_at DESC
 LIMIT :lim OFFSET :off
"""


async def own_account(conn: AsyncConnection, ctx: RequestContext) -> uuid.UUID:
    """The signed-in person's own account, whatever business they are acting for."""
    user_id = ctx.actor.require_user()
    acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u AND kind = 'individual' "
                                   "AND status <> 'closed' ORDER BY created_at LIMIT 1", {"u": user_id})
    if acc is None:
        raise Forbidden("your account can't keep a career profile right now", code="no_personal_account")
    return uuid.UUID(str(acc))


def _out(row: dict[str, Any] | None, locale: str) -> dict[str, Any] | None:
    if row is None:
        return None
    from vendii.modules.profiles.service import _locale_name

    return {"profile": row["profile"] or {}, "cv_asset_id": row["cv_asset_id"], "cv_name": row["cv_name"],
            "target_roles": list(row["target_roles"] or []),
            "locations": [{"id": g["id"], "name": _locale_name(g["name_i18n"], locale)} for g in row["locations"] or []],
            "work_modes": list(row["work_modes"] or []), "employment_types": list(row["employment_types"] or []),
            "needs_visa": row["needs_visa"], "updated_at": row["updated_at"]}


async def get(ctx: RequestContext) -> dict[str, Any] | None:
    async with db.transaction(ctx) as conn:
        acc = await own_account(conn, ctx)
        row = await db.fetch_one(conn, CAREER_SQL, {"a": acc})
    return _out(row, ctx.actor.locale)


async def save(ctx: RequestContext, body: CareerIn) -> dict[str, Any]:
    """Create or replace the whole career profile (the editor always sends all of it)."""
    profile = cv._clean(body.profile)
    async with db.transaction(ctx) as conn:
        acc = await own_account(conn, ctx)
        if body.cv_asset_id and not await db.fetch_val(
                conn, "SELECT 1 FROM media.assets WHERE id = :id AND kind = 'document' AND uploaded_by = :u "
                      "AND status NOT IN ('rejected','deleted')", {"id": body.cv_asset_id, "u": ctx.actor.user_id}):
            raise ValidationFailed("upload the CV again", code="bad_cv")
        found = await db.fetch_val(conn, "SELECT count(*) FROM geo.locations WHERE id = ANY(:ids) AND is_active",
                                   {"ids": body.location_ids}) if body.location_ids else 0
        if found != len(set(body.location_ids)):
            raise ValidationFailed("pick the places from the list", code="bad_location")
        await db.execute(
            conn,
            "INSERT INTO identity.career_profiles (account_id, user_id, profile, cv_asset_id, cv_name, target_roles, "
            "location_ids, work_modes, employment_types, needs_visa) VALUES (:a, :u, CAST(:p AS jsonb), :cv, :cvn, :roles, "
            ":locs, :modes, :types, :visa) ON CONFLICT (account_id) DO UPDATE SET profile = EXCLUDED.profile, "
            "cv_asset_id = EXCLUDED.cv_asset_id, cv_name = EXCLUDED.cv_name, target_roles = EXCLUDED.target_roles, "
            "location_ids = EXCLUDED.location_ids, work_modes = EXCLUDED.work_modes, "
            "employment_types = EXCLUDED.employment_types, needs_visa = EXCLUDED.needs_visa",
            {"a": acc, "u": ctx.actor.user_id, "p": db.jsonb(profile), "cv": body.cv_asset_id,
             "cvn": ((body.cv_name or "").strip() or None) if body.cv_asset_id else None, "roles": body.target_roles,
             "locs": list(dict.fromkeys(body.location_ids)), "modes": list(dict.fromkeys(body.work_modes)),
             "types": list(dict.fromkeys(body.employment_types)), "visa": body.needs_visa})
        row = await db.fetch_one(conn, CAREER_SQL, {"a": acc})
    out = _out(row, ctx.actor.locale)
    if out is None:   # the row was just written in this transaction, so this would mean the write was lost
        raise NotFound("career profile not found")
    return out


async def delete(ctx: RequestContext) -> None:
    async with db.transaction(ctx) as conn:
        acc = await own_account(conn, ctx)
        await db.execute(conn, "DELETE FROM identity.career_profiles WHERE account_id = :a", {"a": acc})


def _seeker(row: dict[str, Any] | None, profile: dict[str, Any] | None = None) -> match.Seeker | None:
    """The person's side for matching: their saved profile (or the one they are sending) and their saved wishes."""
    if row is None and profile is None:
        return None
    w = row or {}
    return match.Seeker.build(profile if profile is not None else (w.get("profile") or {}),
                              target_roles=list(w.get("target_roles") or []),
                              location_paths=[g["path"] for g in w.get("locations") or []],
                              work_modes=list(w.get("work_modes") or []),
                              employment_types=list(w.get("employment_types") or []),
                              needs_visa=bool(w.get("needs_visa")))


def _job(r: dict[str, Any]) -> match.Job:
    card = r["card"] or {}
    return match.Job.build(title=card.get("title") or "", summary=r.get("summary") or "", description=r.get("description") or "",
                           category=card.get("category_name") or "", attributes=card.get("attributes") or {},
                           location_path=r.get("location_path"))


def _company(card: dict[str, Any]) -> dict[str, Any] | None:
    s = card.get("seller") or {}
    return {"name": s.get("name"), "handle": s.get("handle"), "avatar_key": s.get("avatar_key"),
            "kind": s.get("kind")} if s.get("name") else None


async def for_you(ctx: RequestContext, *, limit: int, visa_only: bool) -> dict[str, Any]:
    """The open jobs that fit the person best, with the fit and its reasons. Empty until they have a profile."""
    from vendii.modules.profiles.service import JOB_LABEL_KEYS, JOB_OPTIONS_SQL, job_row

    async with db.transaction(ctx) as conn:
        acc = await own_account(conn, ctx)
        seeker = _seeker(await db.fetch_one(conn, CAREER_SQL, {"a": acc}))
        if seeker is None or seeker.empty:   # "needs_more": saved, but no skills, roles, years or languages to match on
            return {"has_profile": seeker is not None, "needs_more": seeker is not None, "items": [], "considered": 0}
        mine = [r["id"] for r in await db.fetch_all(conn, "SELECT id FROM identity.accounts WHERE user_id = :u",
                                                    {"u": ctx.actor.user_id})]
        rows = await db.fetch_all(conn, POOL_SQL, {"cc": ctx.country, "mine": mine, "u": ctx.actor.user_id,
                                                   "visa": visa_only, "pool": POOL})
        scored = [(match.score(seeker, _job(r)), r) for r in rows]
        best = sorted((x for x in scored if x[0]["score"] >= MIN_SHOWN), key=lambda x: -x[0]["score"])[:limit]
        labels = {(o["key"], o["value_key"]): o["label_i18n"]
                  for o in await db.fetch_all(conn, JOB_OPTIONS_SQL, {"keys": list(JOB_LABEL_KEYS)})} if best else {}
    items = []
    for m, r in best:
        row = job_row(r["card"], labels, ctx.actor.locale).model_dump(mode="json")
        items.append({**row, "company": _company(r["card"]), "match": m})
    return {"has_profile": True, "needs_more": False, "items": items, "considered": len(rows)}


async def match_for(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    """How well one job fits the signed-in person, for the job's page."""
    async with db.transaction(ctx) as conn:
        acc = await own_account(conn, ctx)
        r = await db.fetch_one(conn, ONE_JOB_SQL, {"id": listing_id})
        if r is None:
            raise NotFound("job not found")
        seeker = _seeker(await db.fetch_one(conn, CAREER_SQL, {"a": acc}))
    if seeker is None or seeker.empty:
        return {"has_profile": seeker is not None, "needs_more": seeker is not None, "match": None}
    return {"has_profile": True, "needs_more": False, "match": match.score(seeker, _job(r))}


async def score_application(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID,
                            profile: dict[str, Any]) -> int | None:
    """The fit of the profile sent with an application, with the person's saved wishes when they have them."""
    r = await db.fetch_one(conn, ONE_JOB_SQL, {"id": listing_id})
    if r is None:
        return None
    saved = await db.fetch_one(conn, CAREER_BY_USER_SQL, {"u": ctx.actor.user_id})
    seeker = _seeker(saved, profile)
    if seeker is None or seeker.empty:
        return None
    return int(match.score(seeker, _job(r))["score"])


async def my_applications(ctx: RequestContext, *, offset: int, limit: int) -> list[dict[str, Any]]:
    """Every job the person applied to, newest first, with where each one stands."""
    user_id = ctx.actor.require_user()
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, MY_APPLICATIONS_SQL, {"u": user_id, "lim": limit + 1, "off": offset})
    return [dict(r) for r in rows]
