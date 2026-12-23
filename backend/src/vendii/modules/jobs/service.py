"""Applying to jobs: read the CV into a profile, check the screening answers, open the conversation,
keep the application so the hiring team can rank, move it through the stages, note and decide."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.ids import uuid7
from vendii.modules.jobs import career, cv, match, rank

Status = Literal["applied", "shortlisted", "interview", "offer", "hired", "rejected", "withdrawn"]
EMPLOYER_STATUSES = {"shortlisted", "interview", "offer", "hired", "rejected", "applied"}


class Answer(BaseModel):
    id: str = Field(min_length=1, max_length=24)
    answer: str = Field(min_length=1, max_length=80)


class ApplyIn(BaseModel):
    profile: dict[str, Any] = Field(default_factory=dict)
    answers: list[Answer] = Field(default_factory=list, max_length=10)
    cv_asset_id: uuid.UUID | None = None
    note: str = Field(default="", max_length=2000)
    needs_visa: bool | None = None     # "do you need a visa or work permit to work here?"; None when not said


class StatusIn(BaseModel):
    status: Status


class TeamNoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


Sort = Literal["best", "newest"]


def _fetch_object(settings: Settings, key: str) -> bytes:
    from vendii.modules.media.service import s3

    obj = s3(settings).get_object(Bucket=settings.s3_bucket, Key=key)
    data: bytes = obj["Body"].read(cv.MAX_BYTES + 1)
    return data


async def parse_cv(settings: Settings, ctx: RequestContext, asset_id: uuid.UUID) -> dict[str, Any]:
    """Profile fields read from an uploaded CV, for the applicant to check and complete."""
    async with db.read_only() as conn:
        a = await db.fetch_one(conn, "SELECT storage_key, mime_type, bytes, status FROM media.assets "
                                     "WHERE id = :id AND kind = 'document' AND uploaded_by = :u",
                               {"id": asset_id, "u": ctx.actor.user_id})
    if a is None or a["status"] in {"rejected", "deleted"}:
        raise NotFound("CV not found")
    if int(a["bytes"]) > cv.MAX_BYTES:
        raise ValidationFailed("the CV is too large to read (max 6 MB)", code="cv_too_large")
    data = await asyncio.to_thread(_fetch_object, settings, a["storage_key"])
    text = cv.extract_text(data, a["mime_type"])
    profile, source = await cv.profile_from_text(settings, text)
    return {"profile": profile, "source": source, "readable": bool(text)}


def _check_answers(questions: list[dict[str, Any]], answers: list[Answer]) -> tuple[list[dict[str, str]], int, int]:
    given = {a.id: a.answer.strip() for a in answers}
    clean: list[dict[str, str]] = []
    matches = mismatches = 0
    for q in questions:
        a = given.get(q["id"])
        if not a:
            if q.get("required", True):
                raise ValidationFailed("answer every required question", code="screening_unanswered",
                                       details={"fields": [{"field": f"q_{q['id']}", "code": "required"}]})
            continue
        allowed = ["yes", "no"] if q.get("kind", "yes_no") == "yes_no" else list(q.get("options") or [])
        if a not in allowed:
            raise ValidationFailed("that answer is not one of the options", code="screening_bad_answer",
                                   details={"fields": [{"field": f"q_{q['id']}", "code": "bad_answer"}]})
        clean.append({"id": q["id"], "answer": a})
        if q.get("preferred"):
            if a == q["preferred"]:
                matches += 1
            else:
                mismatches += 1
    return clean, matches, mismatches


def _summary_text(profile: dict[str, Any], questions: list[dict[str, Any]], answers: list[dict[str, str]], note: str) -> str:
    lines: list[str] = []
    head = " · ".join(str(x) for x in (profile.get("full_name"), profile.get("headline")) if x)
    if head:
        lines.append(head)
    facts = []
    if profile.get("years_experience") is not None:
        facts.append(f"{profile['years_experience']}y")
    if profile.get("location"):
        facts.append(str(profile["location"]))
    if facts:
        lines.append(" · ".join(facts))
    if profile.get("skills"):
        lines.append(", ".join(profile["skills"][:10]))
    by_id = {q["id"]: q for q in questions}
    for a in answers:
        q = by_id.get(a["id"])
        if q:
            lines.append(f"• {q['text']} — {a['answer']}")
    if note.strip():
        lines.append("")
        lines.append(note.strip())
    return "\n".join(lines)[:3900] or "👋"


async def apply(ctx: RequestContext, listing_id: uuid.UUID, body: ApplyIn) -> dict[str, Any]:
    from vendii.modules.messaging import service as messaging

    account = ctx.actor.require_account()
    async with db.read_only() as conn:
        job = await db.fetch_one(conn, "SELECT id, sector_key, status, screening FROM listing.listings "
                                       "WHERE id = :id AND deleted_at IS NULL", {"id": listing_id})
        if job is None or job["sector_key"] != "jobs" or job["status"] not in {"active", "reserved", "under_offer"}:
            raise NotFound("job not found")
        if await db.fetch_val(conn, "SELECT 1 FROM listing.job_applications WHERE listing_id = :l AND applicant_account_id = :a",
                              {"l": listing_id, "a": account}):
            raise Conflict("you already applied to this job", code="already_applied")
        if body.cv_asset_id and not await db.fetch_val(
                conn, "SELECT 1 FROM media.assets WHERE id = :id AND kind = 'document' AND uploaded_by = :u",
                {"id": body.cv_asset_id, "u": ctx.actor.user_id}):
            raise ValidationFailed("upload the CV again", code="bad_cv")
    questions = list(job["screening"] or [])
    answers, matches, mismatches = _check_answers(questions, body.answers)
    profile = cv._clean(body.profile)  # same shape and limits whether it came from the CV or was typed

    started = await messaging.start_listing_conversation(ctx, messaging.StartIn(
        listing_id=listing_id, body=_summary_text(profile, questions, answers, body.note), client_message_id=f"apply-{uuid7().hex[:20]}"))
    conv = started["conversation_id"]
    if body.cv_asset_id:
        await messaging.send(ctx, conv, messaging.SendIn(
            kind="document", attachment_ids=[body.cv_asset_id], payload={"file_name": profile.get("full_name", "CV") + " — CV"},
            client_message_id=f"cv-{uuid7().hex[:20]}"))
    app_id = uuid7()
    async with db.transaction(ctx) as conn:
        fit = await career.score_application(conn, ctx, listing_id, profile)
        await db.execute(
            conn,
            "INSERT INTO listing.job_applications (id, listing_id, applicant_account_id, applicant_user_id, conversation_id, "
            "cv_asset_id, profile, answers, matches, mismatches, note, match_score, needs_visa) VALUES (:id, :l, :a, :u, :c, "
            ":cv, CAST(:p AS jsonb), CAST(:ans AS jsonb), :m, :mm, :n, :fit, :visa)",
            {"id": app_id, "l": listing_id, "a": account, "u": ctx.actor.user_id, "c": conv, "cv": body.cv_asset_id,
             "p": db.jsonb(profile), "ans": db.jsonb(answers), "m": matches, "mm": mismatches, "n": body.note.strip(),
             "fit": fit, "visa": body.needs_visa})
        # The company hears about the new applicant (the worker emails its owners and admins).
        from vendii.core.outbox import emit

        await emit(conn, ctx, event_type="job.application_received", aggregate_type="listing", aggregate_id=listing_id,
                   payload={"application_id": str(app_id), "conversation_id": str(conv)})
    return {"application_id": app_id, "conversation_id": conv, "match_score": fit}


async def _owned_job(conn: Any, ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    from vendii.modules.listing.service import _role

    row = await db.fetch_one(conn, "SELECT id, account_id, managed_by_account_id, sector_key, screening, title, attributes "
                                   "FROM listing.listings WHERE id = :id AND deleted_at IS NULL", {"id": listing_id})
    if row is None or row["sector_key"] != "jobs":
        raise NotFound("job not found")
    await _role(conn, ctx, dict(row), "edit_listing")
    return dict(row)


APPLICATIONS_SQL = """
SELECT j.id, j.applicant_account_id, j.conversation_id, j.cv_asset_id, j.profile, j.answers, j.matches, j.mismatches,
       j.note, j.status, j.created_at, j.match_score, j.needs_visa, j.team_note, j.status_changed_at, a.display_name,
       (SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id AND v.variant = 'square_96') AS avatar_key
  FROM listing.job_applications j JOIN identity.accounts a ON a.id = j.applicant_account_id
 WHERE j.listing_id = :l
 ORDER BY j.created_at DESC, j.id DESC
"""

# What the hiring team sees of the fit. Only what the applicant sent is used, never their private wishes.
FIT_REASONS = ("skills", "role", "experience", "years_needed", "languages_missing")


def _fit_reasons(job: match.Job | None, profile: dict[str, Any]) -> dict[str, Any] | None:
    if job is None:
        return None
    seeker = match.Seeker.build(profile or {})
    if seeker.empty:
        return None
    reasons = match.score(seeker, job)["reasons"]
    return {k: reasons[k] for k in FIT_REASONS if k in reasons}


def _as_list(v: Any) -> list[str]:
    return [str(x) for x in v] if isinstance(v, list) else [v] if isinstance(v, str) and v else []


async def applications(ctx: RequestContext, listing_id: uuid.UUID, sort: Sort = "best") -> dict[str, Any]:
    """Everyone who applied, ranked for the hiring team (see rank.py), or newest first."""
    async with db.read_only() as conn:
        job = await _owned_job(conn, ctx, listing_id)
        doc = await db.fetch_one(conn, career.ONE_JOB_SQL, {"id": listing_id})
        rows = await db.fetch_all(conn, APPLICATIONS_SQL, {"l": listing_id})
    questions = list(job["screening"] or [])
    fit_job = career._job(dict(doc)) if doc else None
    items: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        missed = rank.must_missed(questions, item["answers"] or [])
        item["must_missed"] = missed
        item["rank"] = rank.rank(item["match_score"], int(item["matches"]), int(item["mismatches"]), len(missed))
        item["fit"] = _fit_reasons(fit_job, item["profile"] or {})
        items.append(item)
    if sort == "best":          # rows come newest first, so equal ranks stay newest first
        items.sort(key=rank.sort_key)
    return {"job": {"id": job["id"], "title": job["title"], "screening": questions,
                    "work_authorization": _as_list((job.get("attributes") or {}).get("work_authorization"))},
            "sort": sort, "items": items}


async def set_status(ctx: RequestContext, application_id: uuid.UUID, body: StatusIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(conn, "SELECT id, listing_id, applicant_account_id, status FROM listing.job_applications "
                                       "WHERE id = :id FOR UPDATE", {"id": application_id})
        if row is None:
            raise NotFound("application not found")
        if body.status == "withdrawn":
            if row["applicant_account_id"] != ctx.actor.account_id:
                raise Forbidden("only the applicant can withdraw")
        else:
            await _owned_job(conn, ctx, row["listing_id"])
            if body.status not in EMPLOYER_STATUSES:
                raise ValidationFailed("unknown status", code="bad_status")
            if row["status"] == "withdrawn":
                raise Conflict("the applicant withdrew this application", code="application_withdrawn")
        if row["status"] != body.status:
            await db.execute(conn, "UPDATE listing.job_applications SET status = :s, status_changed_at = now() WHERE id = :id",
                             {"s": body.status, "id": application_id})
    return {"id": application_id, "status": body.status}


async def set_team_note(ctx: RequestContext, application_id: uuid.UUID, body: TeamNoteIn) -> dict[str, Any]:
    """The hiring team's private note on an applicant. The applicant never sees it."""
    note = body.note.strip()
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(conn, "SELECT listing_id FROM listing.job_applications WHERE id = :id", {"id": application_id})
        if row is None:
            raise NotFound("application not found")
        await _owned_job(conn, ctx, row["listing_id"])
        await db.execute(conn, "UPDATE listing.job_applications SET team_note = :n WHERE id = :id",
                         {"n": note, "id": application_id})
    return {"id": application_id, "team_note": note}


HIRING_SQL = """
SELECT l.id, l.title, l.public_code AS code, l.status, l.created_at, l.published_at, l.expires_at,
       count(j.id) AS total,
       count(j.id) FILTER (WHERE j.status = 'applied') AS new,
       count(j.id) FILTER (WHERE j.status = 'shortlisted') AS shortlisted,
       count(j.id) FILTER (WHERE j.status = 'interview') AS interview,
       count(j.id) FILTER (WHERE j.status = 'offer') AS offer,
       count(j.id) FILTER (WHERE j.status = 'hired') AS hired,
       count(j.id) FILTER (WHERE j.status = 'rejected') AS rejected,
       count(j.id) FILTER (WHERE j.created_at >= now() - interval '7 days') AS this_week,
       count(j.id) FILTER (WHERE j.match_score >= 75 AND j.status NOT IN ('rejected', 'withdrawn')) AS strong,
       count(j.id) FILTER (WHERE j.needs_visa AND j.status NOT IN ('rejected', 'withdrawn')) AS need_visa,
       max(j.created_at) AS last_applied_at
  FROM listing.listings l
  LEFT JOIN listing.job_applications j ON j.listing_id = l.id
 WHERE (l.account_id = :a OR l.managed_by_account_id = :a) AND l.sector_key = 'jobs' AND l.deleted_at IS NULL
   AND (NOT :open_only OR l.status IN ('active', 'reserved', 'under_offer', 'pending_review'))
 GROUP BY l.id
 ORDER BY (l.status = 'active') DESC, max(j.created_at) DESC NULLS LAST, l.created_at DESC
 LIMIT :lim
"""
HIRING_KEYS = ("total", "new", "shortlisted", "interview", "offer", "hired", "this_week", "strong", "need_visa")


async def hiring(ctx: RequestContext, *, open_only: bool, limit: int = 100) -> dict[str, Any]:
    """Every job the account (a company or a person) posted or manages, with its applicants per stage."""
    account = ctx.actor.require_account()
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, HIRING_SQL, {"a": account, "open_only": open_only, "lim": limit})
    jobs = [dict(r) for r in rows]
    totals = {k: sum(int(j[k]) for j in jobs) for k in HIRING_KEYS}
    totals["open_jobs"] = sum(1 for j in jobs if j["status"] == "active")
    return {"jobs": jobs, "totals": totals}


async def mine(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any] | None:
    """The caller's own application to this job, if any (so the page shows "Applied")."""
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT id, status, conversation_id, created_at FROM listing.job_applications "
                                       "WHERE listing_id = :l AND applicant_account_id = :a",
                                 {"l": listing_id, "a": ctx.actor.account_id})
    return dict(row) if row else None
