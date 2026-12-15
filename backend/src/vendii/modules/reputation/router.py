"""Reviews: write one after a completed deal, reply to one about you, read an account's reviews."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from vendii.core.deps import Ctx, UserCtx, limit
from vendii.modules.reputation import service

router = APIRouter(tags=["reviews"])


class ReviewIn(BaseModel):
    subject_role: Literal["buyer", "seller", "broker"]
    overall: int = Field(ge=1, le=5)
    dimensions: dict[str, int] = Field(default_factory=dict)
    body: str | None = Field(default=None, max_length=2000)


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.get("/v1/deals/{deal_id}/reviews")
async def deal_reviews(deal_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.deal_reviews(ctx, deal_id)


@router.post("/v1/deals/{deal_id}/reviews", dependencies=[limit("review", per_ip=60, per_user=30, window_s=3600)])
async def write_review(deal_id: uuid.UUID, body: ReviewIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.submit(ctx, deal_id, subject_role=body.subject_role, overall=body.overall,
                                dimensions=body.dimensions, body=body.body, locale=ctx.actor.locale)


@router.post("/v1/reviews/{review_id}/reply", dependencies=[limit("review_reply", per_ip=60, per_user=30, window_s=3600)])
async def reply(review_id: uuid.UUID, body: ReplyIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.reply(ctx, review_id, body.body)


@router.get("/v1/me/reviews/to-write")
async def to_write(ctx: UserCtx) -> dict[str, Any]:
    return {"items": await service.to_write(ctx)}


@router.get("/v1/profiles/{handle}/reviews")
async def profile_reviews(handle: str, ctx: Ctx, offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
                          limit_: Annotated[int, Query(alias="limit", ge=1, le=50)] = 20) -> dict[str, Any]:
    return await service.public(handle, offset=offset, limit=limit_)
