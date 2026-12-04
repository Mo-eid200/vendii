"""Public ad-slot endpoints: what to show, click redirect, impression beacon."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from vendii.core.deps import Ctx, SettingsDep, limit
from vendii.modules.adslots import service

router = APIRouter(tags=["ads"])


@router.get("/v1/site/ads")
async def slots(ctx: Ctx, response: Response, page: Literal["home", "search", "listing_detail", "category", "content"],
                sector: str | None = None) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, max-age=60"
    return {"slots": await service.slots(ctx, page, sector)}


@router.get("/v1/ads/c/{banner_id}", include_in_schema=False, dependencies=[limit("ad_click", per_ip=120, window_s=60)])
async def click(banner_id: uuid.UUID, settings: SettingsDep) -> RedirectResponse:
    url = await service.click(banner_id)
    if url.startswith("/"):
        url = settings.public_web_url.rstrip("/") + url
    return RedirectResponse(url, status_code=302, headers={"Referrer-Policy": "strict-origin-when-cross-origin"})


class SeenIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


@router.post("/v1/ads/seen", status_code=204, dependencies=[limit("ad_seen", per_ip=60, window_s=60)])
async def seen(body: SeenIn) -> None:
    await service.seen(body.ids)
