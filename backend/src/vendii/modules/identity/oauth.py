"""Sign in with Google, Apple or Microsoft (OpenID Connect, authorization-code flow with PKCE and nonce).

    browser ── GET /v1/auth/oauth/{p}/start ──▶ provider ──▶ /v1/auth/oauth/{p}/callback (GET, or POST for Apple)
            ◀── 302 to the web app (/auth/done) with the refresh cookie set; the page trades it for an access token

* The flow runs entirely on the API, so the client secret and the code never touch the browser's JavaScript.
* `state` is a random key into Redis (10 minutes, single use) holding the PKCE verifier, the nonce and where to go next.
* The ID token is verified against the provider's published keys: signature, issuer, audience, expiry and nonce.
* Linking: an existing identity signs in; otherwise a *verified* email from the provider links to the user who owns it;
  otherwise a new user is created. Microsoft does not guarantee verified emails, so it never links by email.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, ValidationFailed
from vendii.core.outbox import emit

Provider = Literal["google", "apple", "microsoft"]
PROVIDERS: tuple[Provider, ...] = ("google", "apple", "microsoft")
STATE_TTL_S = 600


@dataclass(frozen=True)
class Endpoints:
    authorize: str
    token: str
    jwks: str
    scope: str
    issuer: str | re.Pattern[str]
    form_post: bool = False
    email_trusted: bool = True


ENDPOINTS: dict[Provider, Endpoints] = {
    "google": Endpoints("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
                        "https://www.googleapis.com/oauth2/v3/certs", "openid email profile",
                        re.compile(r"^(https://)?accounts\.google\.com$")),
    "apple": Endpoints("https://appleid.apple.com/auth/authorize", "https://appleid.apple.com/auth/token",
                       "https://appleid.apple.com/auth/keys", "name email", "https://appleid.apple.com", form_post=True),
    "microsoft": Endpoints("https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
                           "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                           "https://login.microsoftonline.com/common/discovery/v2.0/keys", "openid email profile",
                           re.compile(r"^https://login\.microsoftonline\.com/[0-9a-f-]{36}/v2\.0$"), email_trusted=False),
}


class OAuthError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def client_id(settings: Settings, p: Provider) -> str:
    return {"google": settings.google_client_id, "apple": settings.apple_client_id,
            "microsoft": settings.microsoft_client_id}[p]


def enabled(settings: Settings) -> list[Provider]:
    out: list[Provider] = []
    if settings.google_client_id and settings.google_client_secret.get_secret_value():
        out.append("google")
    if settings.apple_client_id and settings.apple_team_id and settings.apple_key_id \
            and settings.apple_private_key.get_secret_value():
        out.append("apple")
    if settings.microsoft_client_id and settings.microsoft_client_secret.get_secret_value():
        out.append("microsoft")
    return out


def redirect_uri(settings: Settings, p: Provider) -> str:
    return f"{settings.public_api_url.rstrip('/')}/v1/auth/oauth/{p}/callback"


def safe_next(value: str | None) -> str:
    """Only same-site paths: '/account', never '//evil.com' or 'https://…'."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    return value[:300]


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(settings: Settings, p: Provider, *, state: str, nonce: str, challenge: str, locale: str) -> str:
    e = ENDPOINTS[p]
    q = {"client_id": client_id(settings, p), "redirect_uri": redirect_uri(settings, p), "response_type": "code",
         "scope": e.scope, "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"}
    if e.form_post:
        q["response_mode"] = "form_post"
    if p == "google":
        q["prompt"] = "select_account"
        q["hl"] = locale
    if p == "microsoft":
        q["prompt"] = "select_account"
        q["ui_locales"] = locale
    return f"{e.authorize}?{urlencode(q)}"


def apple_client_secret(settings: Settings, now: int | None = None) -> str:
    now = now or int(time.time())
    return jwt.encode({"iss": settings.apple_team_id, "iat": now, "exp": now + 300, "aud": "https://appleid.apple.com",
                       "sub": settings.apple_client_id}, settings.apple_private_key.get_secret_value(),
                      algorithm="ES256", headers={"kid": settings.apple_key_id})


def _secret(settings: Settings, p: Provider) -> str:
    if p == "apple":
        return apple_client_secret(settings)
    return (settings.google_client_secret if p == "google" else settings.microsoft_client_secret).get_secret_value()


# --- ID token verification ------------------------------------------------------------------------------------

_JWKS: dict[str, tuple[float, dict[str, Any]]] = {}


async def _jwks(url: str, *, refresh: bool = False) -> dict[str, Any]:
    hit = _JWKS.get(url)
    if hit and not refresh and hit[0] > time.time():
        return hit[1]
    async with httpx.AsyncClient(timeout=8) as c:
        r = await c.get(url)
        r.raise_for_status()
        keys: dict[str, Any] = r.json()
    _JWKS[url] = (time.time() + 3600, keys)
    return keys


def verify_id_token(token: str, *, jwks: dict[str, Any], audience: str, issuer: str | re.Pattern[str],
                    nonce: str, leeway_s: int = 60) -> dict[str, Any]:
    """Raises OAuthError("bad_token") on anything suspicious. Pure: keys are passed in."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in {"RS256", "ES256"}:
            raise OAuthError("bad_token")
        key = next((k for k in jwks.get("keys", []) if k.get("kid") == header.get("kid")), None)
        if key is None:
            raise OAuthError("unknown_key")
        claims: dict[str, Any] = jwt.decode(token, jwt.PyJWK(key).key, algorithms=[header["alg"]], audience=audience,
                                            leeway=leeway_s, options={"require": ["exp", "iat", "iss", "sub", "aud"]})
    except jwt.PyJWTError as exc:
        raise OAuthError("bad_token") from exc
    iss = str(claims.get("iss", ""))
    if (issuer.match(iss) is None) if isinstance(issuer, re.Pattern) else iss != issuer:
        raise OAuthError("bad_issuer")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OAuthError("bad_nonce")
    return claims


@dataclass(frozen=True)
class Profile:
    provider: Provider
    subject: str
    email: str | None
    email_verified: bool
    name: str | None


def profile_from(p: Provider, claims: dict[str, Any], apple_user: dict[str, Any] | None = None) -> Profile:
    email = claims.get("email")
    verified = str(claims.get("email_verified", "false")).lower() == "true" and ENDPOINTS[p].email_trusted
    name = claims.get("name")
    if p == "apple" and apple_user:  # Apple sends the name once, in the first form post, outside the token
        n = apple_user.get("name") or {}
        name = " ".join(x for x in (n.get("firstName"), n.get("lastName")) if x) or None
    if p == "microsoft":
        email = email or None
    return Profile(p, str(claims["sub"]), str(email).lower() if email else None, verified, name)


# --- flow --------------------------------------------------------------------------------------------------------

BROWSER_COOKIE = "vendii_oauth"


def browser_tag(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


async def start(settings: Settings, p: Provider, *, next_path: str | None, locale: str,
                link_user: uuid.UUID | None = None, browser: str | None = None) -> str:
    """`browser` is a random value also set as a cookie on the browser that starts a sign-in; the callback must
    come back with the same cookie, so a sign-in someone else started can't be finished in your browser
    (login CSRF: being signed in to an attacker's account)."""
    from vendii.core.redis import redis

    if p not in enabled(settings):
        raise ValidationFailed("this sign-in option is not available", code="provider_disabled")
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    await redis().set(f"oauth:state:{state}", json.dumps({"p": p, "n": nonce, "v": verifier, "next": safe_next(next_path),
                                                          "loc": locale, "link": str(link_user) if link_user else None,
                                                          "b": browser_tag(browser) if browser else None}),
                        ex=STATE_TTL_S)
    return authorize_url(settings, p, state=state, nonce=nonce, challenge=challenge, locale=locale)


def check_browser(data: dict[str, Any], cookie: str | None) -> None:
    """A sign-in must finish in the browser that started it. Connecting a provider to a signed-in account is
    tied to that user instead (the state names them), so it carries no browser tag."""
    if data.get("link"):
        return
    want = data.get("b")
    if not want or not cookie or not hmac.compare_digest(want, browser_tag(cookie)):
        raise OAuthError("expired")


async def take_state(p: Provider, state: str) -> dict[str, Any]:
    from vendii.core.redis import redis

    raw = await redis().getdel(f"oauth:state:{state}") if state else None
    if not raw:
        raise OAuthError("expired")
    data: dict[str, Any] = json.loads(raw)
    if data.get("p") != p:
        raise OAuthError("expired")
    return data


async def exchange(settings: Settings, p: Provider, code: str, verifier: str) -> dict[str, Any]:
    e = ENDPOINTS[p]
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(settings, p),
            "client_id": client_id(settings, p), "client_secret": _secret(settings, p), "code_verifier": verifier}
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(e.token, data=form, headers={"Accept": "application/json"})
    if r.status_code != 200:
        raise OAuthError("exchange_failed")
    out: dict[str, Any] = r.json()
    if "id_token" not in out:
        raise OAuthError("exchange_failed")
    return out


async def identify(settings: Settings, p: Provider, id_token: str, nonce: str,
                   apple_user: dict[str, Any] | None = None) -> Profile:
    e = ENDPOINTS[p]
    keys = await _jwks(e.jwks)
    try:
        claims = verify_id_token(id_token, jwks=keys, audience=client_id(settings, p), issuer=e.issuer, nonce=nonce)
    except OAuthError as exc:
        if exc.code != "unknown_key":
            raise
        claims = verify_id_token(id_token, jwks=await _jwks(e.jwks, refresh=True), audience=client_id(settings, p),
                                 issuer=e.issuer, nonce=nonce)
    return profile_from(p, claims, apple_user)


async def link_or_create(conn: AsyncConnection, ctx: RequestContext, prof: Profile, locale: str) -> uuid.UUID:
    """Returns the user to sign in. Never takes over an account through an unverified email."""
    from vendii.modules.identity.service import _create_user

    user = await db.fetch_one(
        conn, "SELECT u.id, u.status FROM identity.auth_identities i JOIN identity.users u ON u.id = i.user_id "
              "WHERE i.provider = :p AND i.provider_subject = :s AND u.deleted_at IS NULL",
        {"p": prof.provider, "s": prof.subject})
    if user is None and prof.email:
        owner = await db.fetch_one(conn, "SELECT id, status FROM identity.users WHERE email = :e AND deleted_at IS NULL",
                                   {"e": prof.email})
        if owner is not None:
            if not prof.email_verified:
                raise Conflict("an account with this email already exists; sign in with it first, then connect "
                               f"{prof.provider.title()} from Security", code="email_exists")
            user = owner
            # Someone may have signed up with this address before its owner: what they set up stops working.
            from vendii.modules.identity.service import claim_unverified_email

            await claim_unverified_email(conn, ctx, owner["id"])
    if user is None:
        email = prof.email if prof.email and not await db.fetch_val(
            conn, "SELECT 1 FROM identity.users WHERE email = :e", {"e": prof.email}) else None
        if email is None:
            raise ValidationFailed("we need an email address from this provider", code="email_required")
        uid = await _create_user(conn, ctx, email=email, phone=None, password_hash=None,
                                 display_name=(prof.name or email.split("@")[0])[:80], locale=locale)
        if prof.email_verified:
            await db.execute(conn, "UPDATE identity.users SET email_verified_at = now() WHERE id = :u", {"u": uid})
        user = {"id": uid, "status": "active"}
    if user["status"] in {"suspended", "deleted"}:
        raise Forbidden("this account is suspended", code="account_suspended")
    await db.execute(conn, "INSERT INTO identity.auth_identities (user_id, provider, provider_subject, email) "
                           "VALUES (:u, :p, :s, :e) ON CONFLICT (provider, provider_subject) DO NOTHING",
                     {"u": user["id"], "p": prof.provider, "s": prof.subject, "e": prof.email})
    await emit(conn, ctx, event_type="identity.signed_in_with", aggregate_type="user", aggregate_id=user["id"],
               payload={"provider": prof.provider})
    return uuid.UUID(str(user["id"]))


async def attach(conn: AsyncConnection, ctx: RequestContext, prof: Profile, user_id: uuid.UUID) -> uuid.UUID:
    """Connect a provider to the signed-in user who started the flow (Security → Sign-in methods)."""
    owner = await db.fetch_val(conn, "SELECT user_id FROM identity.auth_identities WHERE provider = :p AND provider_subject = :s",
                               {"p": prof.provider, "s": prof.subject})
    if owner is not None and owner != user_id:
        raise Conflict("this account is already connected to another VENDII user", code="identity_taken")
    await db.execute(conn, "INSERT INTO identity.auth_identities (user_id, provider, provider_subject, email) "
                           "VALUES (:u, :p, :s, :e) ON CONFLICT (provider, provider_subject) DO NOTHING",
                     {"u": user_id, "p": prof.provider, "s": prof.subject, "e": prof.email})
    return user_id


async def my_identities(ctx: RequestContext) -> list[dict[str, Any]]:
    user = ctx.actor.require_user()
    async with db.read_only() as conn:
        return await db.fetch_all(conn, "SELECT provider, email, created_at FROM identity.auth_identities WHERE user_id = :u "
                                        "ORDER BY created_at", {"u": user})


async def unlink(ctx: RequestContext, provider: str) -> None:
    user = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        u = await db.fetch_one(conn, "SELECT password_hash, email, phone_verified_at FROM identity.users WHERE id = :u",
                               {"u": user})
        others = await db.fetch_val(conn, "SELECT count(*) FROM identity.auth_identities WHERE user_id = :u AND provider <> :p",
                                    {"u": user, "p": provider})
        if u is not None and not u["password_hash"] and not u["phone_verified_at"] and not u["email"] and not others:
            raise Conflict("this is your only way to sign in", code="last_sign_in_method")
        await db.execute(conn, "DELETE FROM identity.auth_identities WHERE user_id = :u AND provider = :p",
                         {"u": user, "p": provider})
