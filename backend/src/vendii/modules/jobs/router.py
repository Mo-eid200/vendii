"""Jobs: CV reading, the career profile, jobs that fit, applying with screening answers, both sides' lists."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel

from vendii.core.deps import SettingsDep, UserCtx, limit
from vendii.modules.jobs import career, service

router = APIRouter(tags=["jobs"])


class ParseIn(BaseModel):
    asset_id: uuid.UUID


@router.post("/v1/jobs/cv/parse", dependencies=[limit("cv_parse", per_ip=30, window_s=3600)])
async def parse_cv(body: ParseIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Read an uploaded CV (PDF, Word or text) into profile fields the applicant then checks."""
    return await service.parse_cv(settings, ctx, body.asset_id)


@router.post("/v1/listings/{listing_id}/apply", status_code=201, dependencies=[limit("job_apply", per_ip=60, window_s=3600)])
async def apply(listing_id: uuid.UUID, body: service.ApplyIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.apply(ctx, listing_id, body)


@router.get("/v1/listings/{listing_id}/my-application")
async def my_application(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return {"application": await service.mine(ctx, listing_id)}


@router.get("/v1/listings/{listing_id}/applications")
async def applications(listing_id: uuid.UUID, ctx: UserCtx, sort: service.Sort = "best") -> dict[str, Any]:
    """The job's applicants for the hiring team: ranked by fit and screening ("best") or newest first."""
    return await service.applications(ctx, listing_id, sort)


@router.post("/v1/applications/{application_id}/status")
async def set_status(application_id: uuid.UUID, body: service.StatusIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.set_status(ctx, application_id, body)


@router.put("/v1/applications/{application_id}/team-note", dependencies=[limit("team_note", per_ip=600, window_s=3600)])
async def set_team_note(application_id: uuid.UUID, body: service.TeamNoteIn, ctx: UserCtx) -> dict[str, Any]:
    """The hiring team's private note on an applicant."""
    return await service.set_team_note(ctx, application_id, body)


@router.get("/v1/me/hiring")
async def hiring(ctx: UserCtx, open_only: bool = False) -> dict[str, Any]:
    """The jobs this account posted or manages, with applicants per stage."""
    return await service.hiring(ctx, open_only=open_only)


@router.get("/v1/me/career")
async def get_career(ctx: UserCtx) -> dict[str, Any]:
    """The person's private career profile, or null before they make one."""
    return {"career": await career.get(ctx)}


@router.put("/v1/me/career", dependencies=[limit("career_save", per_ip=120, window_s=3600)])
async def save_career(body: career.CareerIn, ctx: UserCtx) -> dict[str, Any]:
    return {"career": await career.save(ctx, body)}


@router.delete("/v1/me/career", status_code=204)
async def delete_career(ctx: UserCtx) -> Response:
    await career.delete(ctx)
    return Response(status_code=204)


@router.get("/v1/jobs/for-you", dependencies=[limit("jobs_for_you", per_ip=240, window_s=3600)])
async def jobs_for_you(ctx: UserCtx, limit_: Annotated[int, Query(alias="limit", ge=1, le=50)] = 20,
                       visa: bool = False) -> dict[str, Any]:
    """Open jobs ranked by how well they fit the person's career profile."""
    return await career.for_you(ctx, limit=limit_, visa_only=visa)


@router.get("/v1/listings/{listing_id}/match")
async def job_match(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await career.match_for(ctx, listing_id)


@router.get("/v1/me/applications")
async def my_applications(ctx: UserCtx, cursor: Annotated[str | None, Query(max_length=40)] = None,
                          limit_: Annotated[int, Query(alias="limit", ge=1, le=50)] = 20) -> dict[str, Any]:
    """Every job the person applied to, newest first."""
    from vendii.modules.profiles.service import _cursor, _offset

    off = _offset(cursor)
    rows = await career.my_applications(ctx, offset=off, limit=limit_)
    return {"items": rows[:limit_], "next_cursor": _cursor(off + limit_) if len(rows) > limit_ else None}
