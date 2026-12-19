"""FastAPI dependencies: settings, the calling actor, request context, rate limits."""

from __future__ import annotations

import hmac
import uuid
from typing import Annotated

import jwt
from fastapi import Depends, Header, Request

from vendii.config import Settings, get_settings
from vendii.core import db
from vendii.core.context import Actor, RequestContext
from vendii.core.errors import Forbidden, Unauthenticated
from vendii.core.i18n import negotiate
from vendii.core.redis import rate_limit
from vendii.core.security import decode_access_token, hmac_id

SettingsDep = Annotated[Settings, Depends(get_settings)]


EDGE_KEY_HEADER = "x-vendii-edge-key"


def came_through_edge(request: Request, settings: Settings) -> bool:
    """Whether the request carries the web edge's shared secret. With no secret configured, every request
    is taken at its word (the behaviour before the secret existed)."""
    expected = settings.edge_key.get_secret_value()
    if not expected:
        return True
    given = request.headers.get(EDGE_KEY_HEADER, "")
    return hmac.compare_digest(given.encode(), expected.encode())


def client_ip(request: Request, settings: Settings) -> str:
    """The visitor's address. X-Forwarded-For is read `trusted_proxies` hops from the right, each proxy having
    appended the address it saw. The outermost of those proxies is the web edge, so a request that skipped it
    (sent straight to the API host, without the edge's secret) is read one hop closer: the entry the API's own
    load balancer appended, which the sender cannot forge."""
    hops = settings.trusted_proxies
    if hops > 0 and not came_through_edge(request, settings):
        hops -= 1
    if hops > 0:
        fwd = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(fwd) >= hops:
            return str(fwd[-hops])
    return request.client.host if request.client else "0.0.0.0"  # noqa: S104 - placeholder, never bound


async def _actor_from_request(
    request: Request,
    settings: Settings,
    authorization: str | None,
    acting_account: str | None,
) -> Actor:
    locale = negotiate(request.headers.get("accept-language"))
    if not authorization:
        return Actor(kind="user", locale=locale)
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthenticated("use a Bearer token")
    try:
        claims = decode_access_token(token, secret=settings.jwt_secret.get_secret_value(), issuer=settings.jwt_issuer)
    except jwt.ExpiredSignatureError as exc:
        raise Unauthenticated("session expired", code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise Unauthenticated("invalid token") from exc

    from vendii.core.revocation import is_revoked

    if await is_revoked(claims.user_id, claims.expires_at, settings.access_token_ttl_s):
        raise Unauthenticated("this session was ended", code="session_revoked")

    account_id = claims.account_id
    if acting_account and acting_account != str(claims.account_id):
        # Acting as an organisation account: must be an active member with a role that can act.
        try:
            wanted = uuid.UUID(acting_account)
        except ValueError as exc:
            raise Forbidden("bad X-Acting-Account", code="acting_forbidden") from exc
        async with db.read_only() as conn:
            ok = await db.fetch_val(
                conn,
                """
                SELECT 1 FROM identity.accounts a
                  JOIN identity.organization_members m ON m.organization_id = a.organization_id
                 WHERE a.id = :acc AND a.status = 'active' AND m.user_id = :uid AND m.removed_at IS NULL
                   AND m.role IN ('owner','admin','manager','agent')
                """,
                {"acc": wanted, "uid": claims.user_id},
            )
        if not ok:
            raise Forbidden("you cannot act for that account", code="acting_forbidden")
        account_id = wanted

    # The token's staff claim only means "look this user up": live permissions come from the database, and
    # they count only in a session that passed the second factor where the dashboard requires one.
    staff_permissions: frozenset[str] = frozenset()
    staff_countries: frozenset[str] | None = None
    if claims.staff:
        from vendii.core.staff import load_staff

        async with db.read_only() as conn:
            grant = await load_staff(conn, claims.user_id)
        if grant is not None and (claims.mfa or not grant.require_mfa):
            staff_permissions, staff_countries = grant.permissions, grant.countries

    return Actor(
        kind="staff" if staff_permissions else "user",
        user_id=claims.user_id,
        account_id=account_id,
        staff_permissions=staff_permissions,
        staff_countries=staff_countries,
        mfa=claims.mfa,
        locale=locale,
    )


async def get_ctx(
    request: Request,
    settings: SettingsDep,
    authorization: Annotated[str | None, Header()] = None,
    x_acting_account: Annotated[str | None, Header()] = None,
    x_country: Annotated[str | None, Header()] = None,
) -> RequestContext:
    from vendii.core.country import countries, pick_country

    actor = await _actor_from_request(request, settings, authorization, x_acting_account)
    ip = client_ip(request, settings)
    country = pick_country([request.query_params.get("country"), x_country], await countries(),
                           settings.default_country)
    return RequestContext(
        actor=actor,
        trace_id=getattr(request.state, "trace_id", "") or "",
        ip_hash=hmac_id(settings.trust_hmac_key.get_secret_value(), ip),
        user_agent=request.headers.get("user-agent"),
        country=country,
    )


Ctx = Annotated[RequestContext, Depends(get_ctx)]


async def require_user(ctx: Ctx) -> RequestContext:
    if ctx.actor.user_id is None:
        raise Unauthenticated("sign in to continue")
    return ctx


UserCtx = Annotated[RequestContext, Depends(require_user)]


def require_staff(permission: str):  # type: ignore[no-untyped-def]
    async def _dep(ctx: UserCtx) -> RequestContext:
        if not ctx.actor.has_staff(permission):
            raise Forbidden("staff permission required", details={"permission": permission})
        return ctx

    return Depends(_dep)


def limit(bucket: str, *, per_ip: int, window_s: int, per_user: int | None = None):  # type: ignore[no-untyped-def]
    """Route-level rate limit:  dependencies=[limit("login", per_ip=10, window_s=60)]"""

    async def _dep(request: Request, ctx: Ctx) -> None:
        await rate_limit(f"{bucket}:ip:{ctx.ip_hash}", limit=per_ip, window_s=window_s)
        if per_user and ctx.actor.user_id:
            await rate_limit(f"{bucket}:u:{ctx.actor.user_id}", limit=per_user, window_s=window_s)

    return Depends(_dep)
