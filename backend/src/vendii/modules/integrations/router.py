"""Team workspace (Q-pip) for businesses, its webhook, and VENDII's own support chat."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Header, Request

from vendii.core import db
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.platform_settings import setting
from vendii.modules.integrations import workspace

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
