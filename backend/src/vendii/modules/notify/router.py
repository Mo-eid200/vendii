from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from vendii.core import db
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit

router = APIRouter(tags=["notifications"])


@router.get("/v1/notifications")
async def list_(ctx: UserCtx, before: datetime | None = None,
                limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 30) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        items = await db.fetch_all(
            conn, "SELECT id, kind, title_key, params, link, read_at, created_at FROM notify.notifications "
                  "WHERE account_id = :a AND (CAST(:b AS timestamptz) IS NULL OR created_at < :b) "
                  "ORDER BY created_at DESC LIMIT :l", {"a": acc, "b": before, "l": limit_})
        unread = await db.fetch_val(conn, "SELECT count(*) FROM notify.notifications WHERE account_id = :a "
                                          "AND read_at IS NULL", {"a": acc})
    return {"items": items, "unread": unread}


class ReadIn(BaseModel):
    ids: list[uuid.UUID] | None = Field(default=None, max_length=200)  # none = everything


@router.post("/v1/notifications/read", status_code=204)
async def mark_read(ctx: UserCtx, body: ReadIn | None = None) -> None:
    """Mark notifications read: the ones named (opening one from the bell), or all of them."""
    ids = body.ids if body else None
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE notify.notifications SET read_at = now() WHERE account_id = :a AND read_at IS NULL "
                               "AND (CAST(:ids AS uuid[]) IS NULL OR id = ANY(:ids))",
                         {"a": ctx.actor.require_account(), "ids": ids})



# --- push --------------------------------------------------------------------------------------------------------

class PushIn(BaseModel):
    platform: str = Field(default="web", pattern=r"^(web|expo|fcm|apns)$")
    endpoint: str = Field(min_length=10, max_length=1000)
    p256dh: str | None = Field(default=None, max_length=200)
    auth: str | None = Field(default=None, max_length=100)


@router.get("/v1/push/config")
async def push_config(ctx: Ctx, settings: SettingsDep) -> dict[str, Any]:
    """The public VAPID key the browser subscribes with (empty = push is off)."""
    from vendii.modules.notify.push import enabled

    return {"web": enabled(settings), "vapid_public_key": settings.vapid_public_key if enabled(settings) else ""}


@router.post("/v1/me/push-subscriptions", status_code=204, dependencies=[limit("push_sub", per_ip=30, window_s=3600)])
async def push_subscribe(body: PushIn, ctx: UserCtx, request: Request) -> None:
    """Register this browser (or phone) for push. Re-subscribing the same device moves it to this person."""
    from vendii.modules.notify.push import is_push_service

    if body.platform == "web" and not (is_push_service(body.endpoint) and body.p256dh and body.auth):
        from vendii.core.errors import ValidationFailed

        raise ValidationFailed("incomplete push subscription", code="push_invalid")
    async with db.transaction(ctx) as conn:
        # A browser that re-subscribes sends the same endpoint with the same keys, so a signed-in switch on one
        # device moves it. Different keys for a known web endpoint come from somewhere else: leave the row alone.
        await db.execute(
            conn, "INSERT INTO notify.push_subscriptions (user_id, platform, endpoint, p256dh, auth, user_agent) "
                  "VALUES (:u, :pl, :e, :k, :a, :ua) ON CONFLICT (endpoint) DO UPDATE SET user_id = EXCLUDED.user_id, "
                  "failures = 0 WHERE notify.push_subscriptions.platform = EXCLUDED.platform "
                  "AND notify.push_subscriptions.p256dh IS NOT DISTINCT FROM EXCLUDED.p256dh "
                  "AND notify.push_subscriptions.auth IS NOT DISTINCT FROM EXCLUDED.auth",
            {"u": ctx.actor.require_user(), "pl": body.platform, "e": body.endpoint, "k": body.p256dh, "a": body.auth,
             "ua": (request.headers.get("user-agent") or "")[:300]})


class PushOut(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


@router.post("/v1/me/push-subscriptions/remove", status_code=204)
async def push_unsubscribe(body: PushOut, ctx: UserCtx) -> None:
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "DELETE FROM notify.push_subscriptions WHERE endpoint = :e AND user_id = :u",
                         {"e": body.endpoint, "u": ctx.actor.require_user()})


# --- which emails, and the one-click way out ------------------------------------------------------------------

class EmailPrefsIn(BaseModel):
    all: bool | None = None
    kinds: dict[str, bool] = Field(default_factory=dict, max_length=30)


@router.get("/v1/me/email-preferences")
async def email_preferences(ctx: UserCtx) -> dict[str, Any]:
    from vendii.modules.notify import prefs

    async with db.read_only() as conn:
        return await prefs.get(conn, ctx.actor.require_user())


@router.put("/v1/me/email-preferences")
async def set_email_preferences(body: EmailPrefsIn, ctx: UserCtx) -> dict[str, Any]:
    from vendii.modules.notify import prefs

    uid = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        if body.all is not None:
            await prefs.set_email(conn, uid, prefs.ALL, body.all)
        for kind, on in body.kinds.items():
            await prefs.set_email(conn, uid, kind, on)
        return await prefs.get(conn, uid)


class UnsubscribeIn(BaseModel):
    token: str = Field(min_length=40, max_length=200)
    everything: bool = False


@router.post("/v1/email/unsubscribe", dependencies=[limit("unsubscribe", per_ip=60, window_s=3600)])
async def unsubscribe(ctx: Ctx, settings: SettingsDep, body: UnsubscribeIn | None = None,
                      t: Annotated[str | None, Query(max_length=200)] = None) -> dict[str, Any]:
    """From the link at the foot of an email, no sign-in needed. The mail app's own one-click button posts here
    with the token in the address; the page on the site posts it in the body and may turn off every email."""
    from vendii.core.errors import ValidationFailed
    from vendii.modules.notify import prefs

    raw = body.token if body else t
    if not raw:
        raise ValidationFailed("this unsubscribe link is not valid", code="bad_unsubscribe_link")
    user_id, kind = prefs.read_token(settings, raw)
    async with db.transaction(ctx) as conn:
        await prefs.set_email(conn, user_id, prefs.ALL if body and body.everything else kind, False)
    return {"kind": prefs.ALL if body and body.everything else kind, "email": False}
