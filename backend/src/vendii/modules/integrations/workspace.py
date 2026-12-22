"""Team workspace (Q-pip) for business accounts.

* A business owner or admin turns it on; VENDII creates the Q-pip company and keeps its secrets sealed.
* Every active member signs in with a 5-minute SSO token from VENDII: no second password, and someone who
  leaves the business on VENDII is signed out of the workspace at once.
* The workspace plan follows the VENDII plan (business_free → free, business → business, business_max →
  enterprise); a suspended VENDII account suspends the workspace.
* Q-pip's signed `notification` webhook becomes a VENDII notification: bell, sound and (when offline) email.
  The same webhook address serves the messaging hub (hub.py); the company id in the event says which.
"""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db, security
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotAvailable, NotFound, QuotaExceeded, ValidationFailed
from vendii.core.logging import log
from vendii.core.outbox import audit
from vendii.modules.billing import quota
from vendii.modules.integrations import qpip

ADMIN_ROLES = {"owner", "admin"}
# VENDII business role → Q-pip role. Q-pip "agent" = support staff, "employee" = internal team member.
ROLE_MAP = {"owner": "admin", "admin": "admin", "manager": "agent", "agent": "agent", "member": "employee"}


def _key(settings: Settings) -> str:
    return settings.integrations_enc_key.get_secret_value()


def _seal(settings: Settings, value: str, ctx: str) -> bytes:
    return security.seal_bytes(_key(settings), value.encode(), context=ctx)


def _open(settings: Settings, sealed: Any, ctx: str) -> str:
    return security.open_bytes(_key(settings), bytes(sealed), context=ctx).decode()


def _origin(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


async def _membership(conn: AsyncConnection, account_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any]:
    row = await db.fetch_one(
        conn, "SELECT a.id, a.kind, a.display_name, a.status, a.organization_id, m.role "
              "FROM identity.accounts a JOIN identity.organization_members m ON m.organization_id = a.organization_id "
              "WHERE a.id = :a AND m.user_id = :u AND m.removed_at IS NULL", {"a": account_id, "u": user_id})
    if row is None:
        raise NotFound("business not found")
    return row


def _out(settings: Settings, acc: dict[str, Any], plan: dict[str, Any], ws: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "account_id": acc["id"], "name": acc["display_name"], "role": acc["role"],
        "can_manage": acc["role"] in ADMIN_ROLES,
        "available": settings.qpip_enabled,
        "included": bool(plan["entitlements"].get("workspace")),
        "plan": plan.get("key"),
        "workspace": None if ws is None else {
            "tenant_id": ws["tenant_id"], "plan_id": ws["plan_id"], "status": ws["status"],
            "last_synced_at": ws["last_synced_at"], "created_at": ws["created_at"]},
        "embed_base": settings.qpip_public_url.rstrip("/") or None,
    }


async def mine(settings: Settings, ctx: RequestContext) -> list[dict[str, Any]]:
    """Every business the person belongs to, with its workspace."""
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT a.id, a.kind, a.display_name, a.status, a.organization_id, m.role FROM identity.organization_members m "
                  "JOIN identity.accounts a ON a.organization_id = m.organization_id WHERE m.user_id = :u "
                  "AND m.removed_at IS NULL AND a.status = 'active' ORDER BY a.display_name", {"u": uid})
        out = []
        for r in rows:
            ws = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_workspaces WHERE account_id = :a", {"a": r["id"]})
            out.append(_out(settings, r, await quota.plan_for(conn, r["id"]), ws))
    return out


async def enable(settings: Settings, ctx: RequestContext, account_id: uuid.UUID) -> dict[str, Any]:
    """Create (or repair) the business's workspace. Owner or admin only; the plan must include it."""
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        acc = await _membership(conn, account_id, uid)
        if acc["role"] not in ADMIN_ROLES:
            raise Forbidden("only the owner or an admin can turn on the workspace")
        if acc["status"] != "active":
            raise Forbidden("this business account is not active")
        plan = await quota.plan_for(conn, account_id)
        if not plan["entitlements"].get("workspace"):
            raise QuotaExceeded("your plan does not include the team workspace", details={"feature": "workspace",
                                                                                         "plan": plan.get("key")})
        user = await db.fetch_one(conn, "SELECT u.email::text AS email, u.locale, a.display_name FROM identity.users u "
                                        "JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                                        "WHERE u.id = :u", {"u": uid})
    if not settings.qpip_enabled:
        raise NotAvailable("the team workspace is not set up on this server", code="workspace_unavailable")
    if user is None or not user["email"]:
        raise ValidationFailed("add an email address to your account first", code="email_required")
    res = await qpip.ensure_company(
        settings, account_id, name=acc["display_name"], plan_id=str(plan["entitlements"].get("qpip_plan") or "free"),
        admin_email=user["email"], admin_name=user["display_name"] or user["email"], lang=user["locale"] or "en",
        allowed_origins=[_origin(settings.public_web_url)], admin_external_id=qpip.person_ref(uid))
    tenant_id = res["company"]["id"]
    hook = res.get("webhook") or {}
    if hook and not hook.get("secret"):
        # The webhook existed already and Q-pip never shows a secret twice: rotate to learn the new one.
        hook = (await qpip.rotate(settings, account_id, "webhook")).get("webhook") or hook
    async with db.transaction(ctx) as conn:
        await db.execute(
            conn,
            "INSERT INTO integrations.qpip_workspaces (account_id, tenant_id, plan_id, status, sso_secret_enc, webhook_id, "
            "webhook_secret_enc, last_synced_at, created_by) VALUES (:a, :t, :p, :s, :sso, :wid, :wsec, now(), :u) "
            "ON CONFLICT (account_id) DO UPDATE SET tenant_id = EXCLUDED.tenant_id, plan_id = EXCLUDED.plan_id, "
            "status = EXCLUDED.status, sso_secret_enc = EXCLUDED.sso_secret_enc, "
            "webhook_id = coalesce(EXCLUDED.webhook_id, integrations.qpip_workspaces.webhook_id), "
            "webhook_secret_enc = coalesce(EXCLUDED.webhook_secret_enc, integrations.qpip_workspaces.webhook_secret_enc), "
            "last_synced_at = now(), last_error = NULL",
            {"a": account_id, "t": tenant_id, "p": (res["company"].get("plan") or {}).get("id") or "free",
             "s": "suspended" if res["company"].get("status") == "suspended" else "active",
             "sso": _seal(settings, res["sso_secret"], f"qpip-sso:{account_id}"),
             "wid": hook.get("id"),
             "wsec": _seal(settings, hook["secret"], f"qpip-webhook:{account_id}") if hook.get("secret") else None,
             "u": uid})
        await audit(conn, ctx, action="workspace.enabled", target_type="account", target_id=account_id,
                    after={"tenant_id": tenant_id})
    # Groups made before the workspace was on go to it now.
    from vendii.modules.identity import groups

    await groups.sync_account(settings, account_id)
    return (await _one(settings, ctx, account_id))


async def _one(settings: Settings, ctx: RequestContext, account_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        acc = await _membership(conn, account_id, ctx.actor.require_user())
        ws = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_workspaces WHERE account_id = :a", {"a": account_id})
        return _out(settings, acc, await quota.plan_for(conn, account_id), ws)


async def token(settings: Settings, ctx: RequestContext, account_id: uuid.UUID) -> dict[str, Any]:
    """A 5-minute SSO token for this person in this business's workspace."""
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        acc = await _membership(conn, account_id, uid)
        if acc["status"] != "active":
            raise Forbidden("this business account is not active")
        ws = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_workspaces WHERE account_id = :a", {"a": account_id})
        if ws is None:
            raise NotFound("this business has no workspace yet", code="no_workspace")
        if ws["status"] != "active":
            raise Forbidden("the workspace is paused — check the business plan", code="workspace_suspended")
        me = await db.fetch_one(conn, "SELECT u.email::text AS email, u.email_verified_at, u.locale, a.display_name "
                                      "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id "
                                      "AND a.kind = 'individual' WHERE u.id = :u", {"u": uid})
    assert me is not None
    secret = _open(settings, ws["sso_secret_enc"], f"qpip-sso:{account_id}")
    tok = qpip.sso_token(secret, user_id=uid, name=me["display_name"] or (me["email"] or "VENDII user"),
                         email=me["email"] if me["email_verified_at"] else None, role=ROLE_MAP.get(acc["role"], "employee"),
                         lang=me["locale"] or "en", tenant_id=ws["tenant_id"])
    del secret
    return {"tenant_id": ws["tenant_id"], "token": tok, "expires_in": qpip.SSO_TTL_S,
            "embed_base": settings.qpip_public_url.rstrip("/") or None}


# --- keeping the workspace in step with VENDII -------------------------------------------------------------------

async def sync_plan(settings: Settings, account_id: uuid.UUID | str) -> str:
    """Plan follows the VENDII plan; status follows the VENDII account. Called by the worker; never raises."""
    async with db.engine().begin() as conn:
        ws = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_workspaces WHERE account_id = :a", {"a": account_id})
        if ws is None:
            return "none"
        plan = await quota.plan_for(conn, account_id)
        acc_status = await db.fetch_val(conn, "SELECT status FROM identity.accounts WHERE id = :a", {"a": account_id})
    want_plan = str(plan["entitlements"].get("qpip_plan") or "free")
    want_status = "active" if acc_status == "active" and plan["entitlements"].get("workspace") else "suspended"
    if want_plan == ws["plan_id"] and want_status == ws["status"]:
        return "unchanged"
    try:
        await qpip.update_company(settings, account_id, plan_id=want_plan, status=want_status)
    except Exception as exc:
        async with db.engine().begin() as conn:
            await db.execute(conn, "UPDATE integrations.qpip_workspaces SET last_error = :e WHERE account_id = :a",
                             {"e": str(getattr(exc, "message", exc))[:300], "a": account_id})
        log.info(f"workspace_sync_failed account_id={account_id}")
        raise  # the worker retries the event
    async with db.engine().begin() as conn:
        await db.execute(conn, "UPDATE integrations.qpip_workspaces SET plan_id = :p, status = :s, last_synced_at = now(), "
                               "last_error = NULL WHERE account_id = :a", {"p": want_plan, "s": want_status, "a": account_id})
    return "synced"


async def sign_out_person(settings: Settings, account_id: uuid.UUID | str, user_id: uuid.UUID | str, *, disabled: bool = True) -> str:
    async with db.engine().begin() as conn:
        if not await db.fetch_val(conn, "SELECT 1 FROM integrations.qpip_workspaces WHERE account_id = :a", {"a": account_id}):
            return "none"
    await qpip.set_person(settings, account_id, user_id, disabled=disabled)
    return "disabled" if disabled else "enabled"


# --- inbound webhook ------------------------------------------------------------------------------------------

async def handle_webhook(settings: Settings, raw: bytes, *, timestamp: str, signature: str) -> dict[str, str]:
    import orjson

    try:
        event = orjson.loads(raw)
    except orjson.JSONDecodeError as exc:
        raise ValidationFailed("bad payload", code="bad_payload") from exc
    tenant_id, event_id, etype = str(event.get("tenant_id") or ""), str(event.get("id") or ""), event.get("type")
    from vendii.modules.integrations import hub as messaging_hub

    async with db.engine().begin() as conn:
        ws = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_workspaces WHERE tenant_id = :t", {"t": tenant_id})
        main = None if ws is not None else await messaging_hub.hub_for_tenant(conn, tenant_id)
        if ws is not None:
            secret = None if ws["webhook_secret_enc"] is None else _open(
                settings, ws["webhook_secret_enc"], f"qpip-webhook:{ws['account_id']}")
        else:
            secret = None if main is None else messaging_hub.webhook_secret(settings, main)
        # Same answer for unknown companies and bad signatures: nothing to learn by probing.
        if secret is None or not qpip.verify_signature(secret, timestamp, raw, signature):
            raise Forbidden("bad signature", code="bad_signature")
        del secret
        if not event_id or not await db.fetch_val(
                conn, "INSERT INTO integrations.inbound_events (provider, event_id) VALUES ('qpip', :e) "
                      "ON CONFLICT DO NOTHING RETURNING 1", {"e": event_id}):
            return {"status": "duplicate"}
        if main is not None:
            return {"status": await messaging_hub.handle_webhook(conn, settings, main, event)}
        if etype == "notification" and ws is not None:
            return {"status": await _team_message(conn, settings, ws, event.get("data") or {})}
    return {"status": "ignored"}


async def _team_message(conn: AsyncConnection, settings: Settings, ws: dict[str, Any], data: dict[str, Any]) -> str:
    from vendii.modules.notify.service import email_account, notify

    uid = qpip.user_from_ref((data.get("recipient") or {}).get("external_id"))
    if uid is None:
        return "not_a_vendii_person"
    # Only people who still belong to this business hear about its team chat.
    person = await db.fetch_val(
        conn, "SELECT pa.id FROM identity.accounts org JOIN identity.organization_members m ON m.organization_id = "
              "org.organization_id AND m.user_id = :u AND m.removed_at IS NULL JOIN identity.accounts pa ON pa.user_id = :u "
              "AND pa.kind = 'individual' WHERE org.id = :org", {"u": uid, "org": ws["account_id"]})
    if person is None:
        return "not_a_member"
    conv = data.get("conversation") or {}
    msg = data.get("message") or {}
    sender = (data.get("sender") or {}).get("name") or ""
    business = await db.fetch_val(conn, "SELECT display_name FROM identity.accounts WHERE id = :a", {"a": ws["account_id"]})
    link = f"/account/workspace?business={ws['account_id']}" + (f"&c={conv['id']}" if conv.get("id") else "")
    params = {"sender": sender[:80], "business": business, "preview": str(msg.get("preview") or "")[:140],
              "title": str(conv.get("title") or "")[:80]}
    nid = await notify(conn, account_id=person, kind="team_message", title_key="notify.team_message", params=params,
                       link=link, dedupe_window_s=60)
    if nid and not data.get("online"):
        try:
            await email_account(conn, settings, person, "team_message", params, link_path=link)
        except Exception as exc:  # the bell already has it
            log.info(f"team_message_email_skipped reason={type(exc).__name__}")
    return "notified" if nid else "deduped"
