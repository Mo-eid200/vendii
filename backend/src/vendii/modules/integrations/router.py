"""Q-pip: business team workspaces, the messaging hub (support and listing chats), its webhook, the floating
messages button, and the owner dashboard's controls for all of it."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.errors import Forbidden
from vendii.core.platform_settings import setting
from vendii.modules.admin.router import Staff
from vendii.modules.integrations import hub, workspace

router = APIRouter(tags=["workspace"])


@router.get("/v1/me/workspaces")
async def mine(ctx: UserCtx, settings: SettingsDep) -> list[dict[str, Any]]:
    return await workspace.mine(settings, ctx)


@router.post("/v1/me/workspaces/{account_id}", dependencies=[limit("workspace_enable", per_ip=20, window_s=600)])
async def enable(account_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await workspace.enable(settings, ctx, account_id)


@router.post("/v1/me/workspaces/{account_id}/token",
             dependencies=[limit("workspace_token", per_ip=120, window_s=600, per_user=60)])
async def token(account_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await workspace.token(settings, ctx, account_id)


@router.post("/v1/integrations/qpip/webhook", include_in_schema=False,
             dependencies=[limit("qpip_webhook", per_ip=1200, window_s=60)])
async def qpip_webhook(request: Request, settings: SettingsDep,
                       x_qpip_timestamp: str = Header(default=""),
                       x_qpip_signature: str = Header(default="")) -> dict[str, str]:
    raw = await request.body()
    if len(raw) > 256 * 1024:
        return {"status": "too_large"}
    return await workspace.handle_webhook(settings, raw, timestamp=x_qpip_timestamp, signature=x_qpip_signature)


@router.get("/v1/support/chat")
async def support_chat(ctx: Ctx, settings: SettingsDep) -> dict[str, Any]:
    """Where the "Help" chat button connects: VENDII's own support team on Q-pip (empty = no button)."""
    async with db.read_only() as conn:
        tenant = str(await setting(conn, "qpip.support_tenant_id", "") or "")
    base = settings.qpip_public_url.rstrip("/")
    return {"enabled": bool(tenant and base), "tenant_id": tenant or None, "embed_base": base or None}


# --- messaging hub: everyone ---------------------------------------------------------------------------------

class SpaceIn(BaseModel):
    space: str = Field(min_length=1, max_length=80)


class ListingChatIn(BaseModel):
    listing_id: uuid.UUID
    body: str | None = Field(default=None, max_length=4000)
    client_message_id: str | None = Field(default=None, min_length=8, max_length=64)


class AnswererIn(BaseModel):
    user_id: uuid.UUID


@router.get("/v1/messaging/dock")
async def dock(ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """The floating messages button: whether it shows, and the spaces in it (VENDII, then each business team)."""
    return await hub.dock(settings, ctx)


@router.post("/v1/messaging/dock/token", dependencies=[limit("dock_token", per_ip=240, window_s=600, per_user=120)])
async def dock_token(body: SpaceIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await hub.dock_token(settings, ctx, body.space)


@router.post("/v1/messaging/listing-chat", status_code=201,
             dependencies=[limit("listing_chat", per_ip=60, window_s=600, per_user=30)])
async def listing_chat(body: ListingChatIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """"Message the seller": opens the buyer's chat about a listing where VENDII's chosen messenger is."""
    return await hub.start_listing_chat(settings, ctx, body.listing_id, body.body, body.client_message_id)


@router.get("/v1/me/businesses/{account_id}/listing-chats")
async def business_chats(account_id: uuid.UUID, ctx: UserCtx) -> list[dict[str, Any]]:
    return await hub.business_chats(ctx, account_id)


@router.put("/v1/messaging/listing-chats/{key}/answerer", dependencies=[limit("chat_answerer", per_ip=120, window_s=600)])
async def answerer(key: str, body: AnswererIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """A business hands a buyer's chat to another of its people."""
    return await hub.reassign(settings, ctx, key, body.user_id)


# --- messaging hub: owner dashboard -------------------------------------------------------------------------

def _need(ctx: RequestContext, permission: str) -> None:
    if not ctx.actor.has_staff(permission):
        raise Forbidden("this needs the messaging permission", code="staff_permission", details={"permission": permission})


class HubSettingsIn(BaseModel):
    provider: str | None = Field(default=None, pattern="^(vendii|qpip)$")
    dock: bool | None = None
    dock_skin: str | None = Field(default=None, pattern="^(neon|aurora|sunset|ocean|glass)$")


class ConnectIn(BaseModel):
    # The id of VENDII's support company in Q-pip (t_...), when it was made there by hand and should be kept.
    support_tenant_id: str | None = Field(default=None, max_length=80)


class TeamIn(BaseModel):
    description: str | None = Field(default=None, max_length=300)
    members: list[uuid.UUID] = Field(default_factory=list, max_length=200)


@router.get("/v1/listings/{listing_id}/chat-offers")
async def listing_chat_offers(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    """The owner's list of chats where buyers bargained with the AI agent, best offer first."""
    from vendii.modules.integrations import chat_negotiator

    return await chat_negotiator.chat_offers(ctx, listing_id)


@router.post("/v1/listings/{listing_id}/chat-offers/{conversation_id}/accept",
             dependencies=[limit("chat_take_over", per_ip=120, window_s=600)])
async def accept_chat_offer(listing_id: uuid.UUID, conversation_id: str, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """The owner continues this chat personally: the AI agent stops answering there."""
    from vendii.modules.integrations import chat_negotiator

    return await chat_negotiator.take_over(settings, ctx, listing_id, conversation_id[:80])


@router.post("/v1/messaging/listing-chats/{conversation_id}/sold",
             dependencies=[limit("chat_sold", per_ip=60, window_s=600)])
async def listing_chat_sold(conversation_id: str, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Mark as sold from the chat: the owner's press takes the listing down; a buyer's asks the owner to confirm."""
    from vendii.modules.integrations import chat_negotiator

    return await chat_negotiator.mark_sold(settings, ctx, conversation_id[:80])


@router.get("/v1/admin/messaging")
async def admin_status(ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "messaging.read")
    return await hub.status(settings)


@router.post("/v1/admin/messaging/connect", dependencies=[limit("hub_connect", per_ip=20, window_s=600)])
async def admin_connect(ctx: Staff, settings: SettingsDep, body: ConnectIn | None = None) -> dict[str, Any]:
    _need(ctx, "messaging.write")
    return await hub.connect(settings, ctx, support_tenant_id=body.support_tenant_id if body else None)


@router.post("/v1/admin/messaging/sync-staff", dependencies=[limit("hub_sync", per_ip=30, window_s=600)])
async def admin_sync(ctx: Staff, settings: SettingsDep) -> dict[str, int]:
    _need(ctx, "messaging.write")
    return await hub.sync_staff(settings)


@router.put("/v1/admin/messaging/settings")
async def admin_settings(body: HubSettingsIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "messaging.write")
    await hub.save_settings(ctx, provider_value=body.provider, dock_value=body.dock, skin_value=body.dock_skin)
    return await hub.status(settings)


@router.get("/v1/admin/messaging/overview")
async def admin_overview(ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "messaging.read")
    return await hub.overview(settings)


@router.get("/v1/admin/messaging/reported")
async def admin_reported(ctx: Staff, settings: SettingsDep) -> list[dict[str, Any]]:
    _need(ctx, "messaging.read")
    return await hub.reported(settings)


@router.put("/v1/admin/messaging/teams/{name}")
async def admin_team(name: str, body: TeamIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "messaging.write")
    return await hub.save_team(settings, ctx, name[:80], body.description, body.members)


@router.get("/v1/admin/messaging/workspaces")
async def admin_workspaces(ctx: Staff) -> list[dict[str, Any]]:
    """Business team spaces: which business, plan, status and when they last synced."""
    _need(ctx, "messaging.read")
    async with db.read_only() as conn:
        return await db.fetch_all(
            conn, "SELECT w.account_id, a.display_name, w.tenant_id, w.plan_id, w.status, w.last_synced_at, w.last_error, "
                  "w.created_at FROM integrations.qpip_workspaces w JOIN identity.accounts a ON a.id = w.account_id "
                  "ORDER BY a.display_name LIMIT 500")
