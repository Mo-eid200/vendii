"""Server-to-server client for Q-pip's integration API (`/api/v1/integrations/*`, header X-Platform-Key).

VENDII keeps its own people, plans and billing; Q-pip runs the team workspace of each business account.
One Q-pip company per VENDII organisation account, keyed by `vendii:<account id>`, and one more, `vendii:hub`, for
VENDII's own conversations: support and the chats between buyers and sellers about a listing (see hub.py).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import time
import uuid
from typing import Any

import httpx
import jwt

from vendii.config import Settings
from vendii.core.errors import Conflict, NotAvailable, UpstreamFailed
from vendii.core.logging import log

SSO_TTL_S = 300
SIGNATURE_TOLERANCE_S = 300


HUB_REF = "vendii:hub"


def ext_ref(account_id: uuid.UUID | str) -> str:
    return f"vendii:{account_id}"


def account_scope(account_id: uuid.UUID | str) -> str:
    """How a VENDII account is tagged on Q-pip conversations (deals, support) for the messages bar."""
    return f"acc:{account_id}"


def person_ref(user_id: uuid.UUID | str) -> str:
    """The external id a VENDII person has in every Q-pip company."""
    return f"user:{user_id}"


def user_from_ref(ref: str | None) -> uuid.UUID | None:
    if not ref or not ref.startswith("user:"):
        return None
    try:
        return uuid.UUID(ref[5:])
    except ValueError:
        return None


async def _call(settings: Settings, method: str, path: str, body: dict[str, Any] | None = None, *,
                timeout_s: float = 15.0) -> dict[str, Any]:
    if not settings.qpip_enabled:
        raise NotAvailable("the team workspace is not set up on this server", code="workspace_unavailable")
    url = settings.qpip_base_url.rstrip("/") + "/api/v1" + path
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_s, connect=5.0)) as c:
            r = await c.request(method, url, json=body, headers={
                "X-Platform-Key": settings.qpip_platform_key.get_secret_value(), "Accept": "application/json"})
    except httpx.HTTPError as exc:
        log.info(f"qpip_unreachable path={path} reason={type(exc).__name__}")
        raise UpstreamFailed("the team workspace is not reachable right now — try again", code="workspace_unreachable") from exc
    data: dict[str, Any] = {}
    with contextlib.suppress(ValueError):
        data = r.json()
    if r.status_code == 402:
        raise Conflict("the workspace's AI allowance is used up", code="workspace_ai_limit")
    if r.status_code >= 300:
        err = (data.get("error") or {}) if isinstance(data.get("error"), dict) else {}
        log.info(f"qpip_error path={path} status={r.status_code} code={err.get('code')}")
        # Say what Q-pip answered (its status and error code, never its message), so the owner can see why.
        raise UpstreamFailed(f"Q-pip refused the request ({r.status_code} {err.get('code') or 'no code'})",
                             code="workspace_failed",
                             details={"status": r.status_code, "qpip_code": err.get("code")})
    return data


async def ensure_company(settings: Settings, account_id: uuid.UUID | str, *, name: str, plan_id: str, admin_email: str,
                         admin_name: str, lang: str, allowed_origins: list[str],
                         admin_external_id: str | None = None) -> dict[str, Any]:
    """`admin_external_id` (Q-pip 4.7.3+) ties the company's first admin to the person who signs in with SSO, so the
    workspace never holds a second copy of them; older Q-pip ignores it."""
    body: dict[str, Any] = {"name": name[:120], "plan_id": plan_id, "admin_email": admin_email, "admin_name": admin_name[:120],
                            "lang": lang, "allowed_origins": allowed_origins}
    if admin_external_id:
        body["admin_external_id"] = admin_external_id
    if settings.qpip_webhook_url:
        body["webhook_url"] = settings.qpip_webhook_url
    return await _call(settings, "PUT", f"/integrations/companies/{ext_ref(account_id)}", body)


async def get_company(settings: Settings, account_id: uuid.UUID | str) -> dict[str, Any]:
    return await _call(settings, "GET", f"/integrations/companies/{ext_ref(account_id)}")


async def update_company(settings: Settings, account_id: uuid.UUID | str, **patch: Any) -> dict[str, Any]:
    return await _call(settings, "PATCH", f"/integrations/companies/{ext_ref(account_id)}", patch)


async def rotate(settings: Settings, account_id: uuid.UUID | str, which: str) -> dict[str, Any]:
    return await _call(settings, "POST", f"/integrations/companies/{ext_ref(account_id)}/rotate", {"secret": which})


async def set_person(settings: Settings, account_id: uuid.UUID | str, user_id: uuid.UUID | str, *, disabled: bool) -> dict[str, Any]:
    return await _call(settings, "PUT", f"/integrations/companies/{ext_ref(account_id)}/users/{person_ref(user_id)}",
                       {"disabled": disabled})


async def upsert_group(settings: Settings, account_id: uuid.UUID | str, key: str, *, title: str, description: str | None,
                       members: list[dict[str, Any]]) -> dict[str, Any]:
    """A business's internal group in its workspace; `members` is the complete list (Q-pip 4.6.0+)."""
    return await _call(settings, "PUT", f"/integrations/companies/{ext_ref(account_id)}/groups/{key}",
                       {"title": title, "description": description, "members": members})


async def close_group(settings: Settings, account_id: uuid.UUID | str, key: str) -> dict[str, Any]:
    return await _call(settings, "DELETE", f"/integrations/companies/{ext_ref(account_id)}/groups/{key}")


# --- the messaging hub (VENDII's own company on Q-pip) --------------------------------------------------------

def _hub(path: str = "") -> str:
    return f"/integrations/companies/{HUB_REF}{path}"


async def ensure_hub(settings: Settings, *, name: str, admin_email: str, admin_name: str, lang: str,
                     allowed_origins: list[str], adopt_tenant_id: str | None = None) -> dict[str, Any]:
    """Create the hub (or link the support company made by hand, keeping its people and history)."""
    body: dict[str, Any] = {"name": name[:120], "plan_id": "enterprise", "admin_email": admin_email,
                            "admin_name": admin_name[:120], "lang": lang, "allowed_origins": allowed_origins}
    if settings.qpip_webhook_url:
        body["webhook_url"] = settings.qpip_webhook_url
    if adopt_tenant_id:
        body["adopt_tenant_id"] = adopt_tenant_id
    return await _call(settings, "PUT", _hub(), body)


async def rotate_hub(settings: Settings, which: str) -> dict[str, Any]:
    return await _call(settings, "POST", _hub("/rotate"), {"secret": which})


async def hub_person(settings: Settings, user_id: uuid.UUID | str, *, name: str, role: str, lang: str | None = None,
                     email: str | None = None, disabled: bool | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"name": name[:120], "role": role}
    if lang:
        body["lang"] = lang
    if email:
        body["email"] = email
    if disabled is not None:
        body["disabled"] = disabled
    return await _call(settings, "PUT", _hub(f"/people/{person_ref(user_id)}"), body)


async def hub_teams(settings: Settings, teams: list[dict[str, Any]]) -> dict[str, Any]:
    return await _call(settings, "PUT", _hub("/teams"), {"teams": teams})


async def hub_deal(settings: Settings, key: str, *, context: dict[str, Any], members: list[dict[str, Any]],
                   message: dict[str, Any] | None = None, scopes: list[str] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"context": context, "members": members}
    if scopes is not None:
        body["scopes"] = scopes  # whose chat it is: the messages bar shows it to people acting as one of these
    if message:
        body["message"] = message
    return await _call(settings, "PUT", _hub(f"/deals/{key}"), body)


async def hub_post(settings: Settings, key: str, body: str, *, from_ref: str | None = None, agent: str | None = None,
                   client_id: str | None = None) -> dict[str, Any]:
    """A message in a listing chat: from one of its people, marked as their AI assistant when `agent` is set
    (Q-pip 4.7.0+), or with no `from_ref` a note from VENDII that everyone sees."""
    msg: dict[str, Any] = {"body": body[:4000]}
    if from_ref:
        msg["from"] = from_ref
    if agent:
        msg["agent"] = {"name": agent[:60]}
    if client_id:
        msg["client_id"] = client_id[:64]
    return await _call(settings, "POST", _hub(f"/deals/{key}/messages"), msg)


async def hub_context(settings: Settings, ref: str, *, close: bool, reason: str | None = None) -> int:
    """Closes (or reopens) every hub chat about one listing. Returns how many changed."""
    body: dict[str, Any] = {"type": "listing", "ref": ref}
    if close:
        body["reason"] = reason or "ended"
    out = await _call(settings, "POST", _hub("/contexts/close" if close else "/contexts/reopen"), body)
    return int(out.get("closed" if close else "reopened") or 0)


async def hub_overview(settings: Settings) -> dict[str, Any]:
    return await _call(settings, "GET", _hub("/overview"))


async def hub_reported(settings: Settings) -> list[dict[str, Any]]:
    return list((await _call(settings, "GET", _hub("/reported"))).get("deals") or [])


async def translate(settings: Settings, text: str, target: str, *, company: uuid.UUID | str | None = None,
                    thread: str | None = None, context: list[dict[str, str]] | None = None) -> dict[str, Any] | None:
    """Translate with Q-pip's engine. Never raises: None when unavailable, refused or over quota."""
    if not settings.qpip_enabled:
        return None
    body: dict[str, Any] = {"text": text[:4000], "target": target}
    if company:
        body["company_ref"] = ext_ref(company)
    if thread:
        body["thread"] = thread[:80]
    if context:
        body["context"] = context[-6:]
    try:
        out = await _call(settings, "POST", "/integrations/translate", body, timeout_s=30.0)
    except Exception as exc:
        log.info(f"qpip_translate_skipped reason={getattr(exc, 'code', type(exc).__name__)}")
        return None
    return out if isinstance(out.get("text"), str) else None


def sso_token(secret: str, *, user_id: uuid.UUID | str, name: str, email: str | None, role: str, lang: str,
              tenant_id: str | None = None, now: int | None = None, scopes: list[str] | None = None) -> str:
    """Short-lived HS256 token the browser trades for a Q-pip session (POST /auth/sso).

    Single use: Q-pip remembers each `jti` until the token expires and refuses it a second time, so a token
    copied from a browser or a log is worthless. `aud` is the workspace's company id, so a token signed for one
    business can't be used at another even if two secrets ever matched.
    """
    iat = int(time.time()) if now is None else now
    claims: dict[str, Any] = {"sub": person_ref(user_id), "name": name[:120], "role": role, "lang": lang,
                              "iat": iat, "exp": iat + SSO_TTL_S, "jti": uuid.uuid4().hex}
    if tenant_id:
        claims["aud"] = tenant_id
    if email:
        claims["email"] = email
    if scopes is not None:
        claims["scopes"] = scopes  # the accounts this person may act for (support is written on behalf of one)
    return jwt.encode(claims, secret, algorithm="HS256")


def verify_signature(secret: str, timestamp: str, raw_body: bytes, signature: str, *, now: float | None = None) -> bool:
    """X-Qpip-Signature: sha256=<hex HMAC-SHA256(secret, "<timestamp>.<raw body>")>, timestamp within 5 minutes."""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs((now or time.time()) - ts) > SIGNATURE_TOLERANCE_S:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")
