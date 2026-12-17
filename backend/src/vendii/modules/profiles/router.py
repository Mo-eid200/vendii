"""Public profile pages, the professionals directory, and editing your own profile."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from vendii.core.deps import Ctx, SettingsDep, UserCtx
from vendii.modules.profiles import schemas as s
from vendii.modules.profiles import service

router = APIRouter(tags=["profiles"])


@router.get("/v1/profiles/{handle}", response_model=s.Profile)
async def get_profile(handle: str, ctx: Ctx, settings: SettingsDep) -> s.Profile:
    return await service.get_profile(settings, ctx, handle)


@router.get("/v1/profiles/{handle}/listings")
async def profile_listings(handle: str, ctx: Ctx, sector: str | None = None, cursor: str | None = None,
                           agent: uuid.UUID | None = None,
                           limit: Annotated[int, Query(ge=1, le=48)] = 24) -> dict[str, Any]:
    return await service.profile_listings(ctx, handle, sector=sector, cursor=cursor, limit=limit, agent=agent)


@router.get("/v1/profiles/{handle}/team")
async def profile_team(handle: str, response: Response) -> dict[str, Any]:
    """The agency's people who chose to appear on its page, with how many live listings each one handles."""
    from vendii.modules.listing.agency import public_team

    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=600"
    return {"items": await public_team(handle)}


@router.post("/v1/profiles/{handle}/reveal")
async def reveal_contact(handle: str, ctx: UserCtx,
                         channel: Literal["phone", "whatsapp"] = "phone") -> dict[str, str]:
    """Signed-in only, 30 a day, logged. Keeps numbers out of page source and away from scrapers."""
    return await service.reveal_phone(ctx, handle, channel)


@router.get("/v1/directory", response_model=s.DirectoryPage)
async def directory(ctx: Ctx, settings: SettingsDep,
                    type: Literal["broker", "agency", "developer", "dealership", "store", "company"] | None = None,
                    location_id: str | None = None, q: Annotated[str | None, Query(max_length=80)] = None,
                    verified: bool = False, cursor: str | None = None,
                    limit: Annotated[int, Query(ge=1, le=48)] = 24) -> s.DirectoryPage:
    loc = uuid.UUID(location_id) if location_id else None
    return await service.directory(settings, ctx, seller_type=type, location_id=loc, q=q, verified_only=verified,
                                   cursor=cursor, limit=limit)


@router.get("/v1/me/profile")
async def my_profile(ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """The profile of the account you are acting as (send X-Acting-Account to edit a business)."""
    return await service.my_profile(settings, ctx)


@router.patch("/v1/me/profile")
async def update_my_profile(body: s.ProfilePatch, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.update_my_profile(settings, ctx, body)
