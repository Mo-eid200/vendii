"""Job applications: CV reading, applying with screening answers, the employer's applicants list."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from vendii.core.deps import SettingsDep, UserCtx, limit
from vendii.modules.jobs import service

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
async def applications(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.applications(ctx, listing_id)


@router.post("/v1/applications/{application_id}/status")
async def set_status(application_id: uuid.UUID, body: service.StatusIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.set_status(ctx, application_id, body)
