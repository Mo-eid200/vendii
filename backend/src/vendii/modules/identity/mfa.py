"""Two-factor sign-in with an authenticator app (TOTP). Required for staff before the dashboard opens.

Secrets are sealed with VENDII_MFA_ENC_KEY (AES-256-GCM, bound to the factor id). Recovery codes
are stored as SHA-256 hashes and work once each. Accepted time steps are remembered so a code
cannot be replayed within its 30-second window.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

import jwt
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db, security
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Unauthenticated, ValidationFailed
from vendii.core.ids import uuid7
from vendii.core.outbox import audit, emit

MFA_TOKEN_TTL = 300


async def has_totp(conn: AsyncConnection, user_id: uuid.UUID) -> bool:
    return bool(await db.fetch_val(conn, "SELECT 1 FROM identity.mfa_factors WHERE user_id = :u AND kind = 'totp' "
                                         "AND verified_at IS NOT NULL", {"u": user_id}))


def issue_mfa_token(settings: Settings, user_id: uuid.UUID) -> str:
    now = int(time.time())
    return jwt.encode({"iss": settings.jwt_issuer, "aud": "vendii-mfa", "sub": str(user_id), "iat": now,
                       "exp": now + MFA_TOKEN_TTL}, settings.jwt_secret.get_secret_value(), algorithm="HS256")


def read_mfa_token(settings: Settings, token: str) -> uuid.UUID:
    try:
        data = jwt.decode(token, settings.jwt_secret.get_secret_value(), algorithms=["HS256"], audience="vendii-mfa",
                          issuer=settings.jwt_issuer)
    except jwt.InvalidTokenError as exc:
        raise Unauthenticated("this sign-in step expired, start again", code="mfa_token_invalid") from exc
    return uuid.UUID(data["sub"])


async def setup(settings: Settings, ctx: RequestContext) -> dict[str, Any]:
    uid = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        if await has_totp(conn, uid):
            raise Conflict("an authenticator is already set up", code="mfa_exists")
        await db.execute(conn, "DELETE FROM identity.mfa_factors WHERE user_id = :u AND kind = 'totp' AND verified_at IS NULL",
                         {"u": uid})
        fid, secret = uuid7(), security.new_totp_secret()
        await db.execute(conn, "INSERT INTO identity.mfa_factors (id, user_id, kind, secret_enc, label) VALUES "
                               "(:id, :u, 'totp', :s, 'Authenticator app')",
                         {"id": fid, "u": uid, "s": security.seal_bytes(settings.mfa_enc_key.get_secret_value(),
                                                                         secret.encode(), context=str(fid))})
        who = await db.fetch_val(conn, "SELECT coalesce(email::text, phone_e164) FROM identity.users WHERE id = :u", {"u": uid})
    return {"secret": secret, "otpauth_uri": security.otpauth_uri(secret, who or str(uid))}


async def _factor(conn: AsyncConnection, settings: Settings, uid: uuid.UUID, verified: bool) -> tuple[dict[str, Any], str]:
    row = await db.fetch_one(conn, "SELECT * FROM identity.mfa_factors WHERE user_id = :u AND kind = 'totp' AND "
                                   f"verified_at IS {'NOT ' if verified else ''}NULL ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                             {"u": uid})
    if row is None:
        raise ValidationFailed("set up an authenticator first", code="mfa_missing")
    secret = security.open_bytes(settings.mfa_enc_key.get_secret_value(), bytes(row["secret_enc"]),
                                 context=str(row["id"])).decode()
    return row, secret


async def confirm(settings: Settings, ctx: RequestContext, code: str) -> dict[str, Any]:
    from vendii.modules.identity.service import _issue

    uid = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        row, secret = await _factor(conn, settings, uid, verified=False)
        step = security.verify_totp(secret, code)
        if step is None:
            raise ValidationFailed("that code is not right — check the time on your phone", code="otp_wrong")
        recovery = security.new_recovery_codes()
        await db.execute(conn, "UPDATE identity.mfa_factors SET verified_at = now(), credential = CAST(:c AS jsonb) "
                               "WHERE id = :id", {"id": row["id"], "c": db.jsonb({
                                   "last_step": step, "recovery": [security.sha256_hex(r) for r in recovery]})})
        await db.execute(conn, "UPDATE identity.users SET mfa_enabled = true WHERE id = :u", {"u": uid})
        await audit(conn, ctx, action="user.mfa_enabled", target_type="user", target_id=uid)
        await emit(conn, ctx, event_type="identity.security_changed", aggregate_type="user", aggregate_id=uid,
                   payload={"change": "mfa_on"})
        issued = await _issue(conn, settings, uid, mfa=True)
    return {"recovery_codes": recovery, "session": issued}


async def complete_login(settings: Settings, ctx: RequestContext, mfa_token: str, code: str) -> Any:
    from vendii.core.redis import rate_limit
    from vendii.modules.identity.service import _issue

    uid = read_mfa_token(settings, mfa_token)
    await rate_limit(f"mfa:{uid}", limit=6, window_s=300)
    async with db.transaction(ctx) as conn:
        row, secret = await _factor(conn, settings, uid, verified=True)
        cred = dict(row["credential"] or {})
        step = security.verify_totp(secret, code, last_step=cred.get("last_step"))
        if step is not None:
            cred["last_step"] = step
        else:
            digest = security.sha256_hex(code.strip().lower())
            if digest not in cred.get("recovery", []):
                raise ValidationFailed("that code is not right", code="otp_wrong")
            cred["recovery"] = [h for h in cred["recovery"] if h != digest]
            await audit(conn, ctx, action="user.mfa_recovery_code_used", target_type="user", target_id=uid,
                        after={"remaining": len(cred["recovery"])})
            await emit(conn, ctx, event_type="identity.security_changed", aggregate_type="user", aggregate_id=uid,
                       payload={"change": "recovery_code_used"})
        await db.execute(conn, "UPDATE identity.mfa_factors SET credential = CAST(:c AS jsonb) WHERE id = :id",
                         {"c": db.jsonb(cred), "id": row["id"]})
        return await _issue(conn, settings, uid, mfa=True)
