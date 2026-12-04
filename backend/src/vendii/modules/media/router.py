from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter

from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.modules.media import service
from vendii.modules.media.service import UploadIn, UploadOut

router = APIRouter(tags=["media"])


@router.post("/v1/media/uploads", response_model=UploadOut, status_code=201,
             dependencies=[limit("upload", per_ip=300, window_s=3600, per_user=300)])
async def create_upload(body: UploadIn, ctx: UserCtx, settings: SettingsDep) -> UploadOut:
    return await service.create_upload(settings, ctx, body)


@router.post("/v1/media/{asset_id}/complete", status_code=202)
async def complete(asset_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.complete_upload(settings, ctx, asset_id)


@router.get("/v1/media/{asset_id}")
async def get(asset_id: uuid.UUID, ctx: Ctx, settings: SettingsDep) -> dict[str, Any]:
    return await service.get_asset(settings, ctx, asset_id)
