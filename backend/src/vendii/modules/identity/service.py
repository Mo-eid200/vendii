"""Identity use-cases. Every write goes through `db.transaction(ctx)` so triggers see the actor."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db, security
from vendii.core.context import RequestContext
from vendii.core.errors import (
    Conflict,
    Forbidden,
    NotAvailable,
    NotFound,
    RateLimited,
    Unauthenticated,
    UpstreamFailed,
    ValidationFailed,
)
from vendii.core.ids import uuid7
from vendii.core.outbox import audit, emit
from vendii.core.phone import normalize_phone
from vendii.core.redis import rate_limit
from vendii.modules.identity import schemas as s
from vendii.modules.notify import channels

OTP_TTL = timedelta(minutes=5)
OTP_MAX_ATTEMPTS = 5


@dataclass(frozen=True)
class IssuedSession:
    access_token: str
    refresh_token: str
    expires_in: int
    account_id: uuid.UUID
    business_account_id: uuid.UUID | None = None


# --- sessions ----------------------------------------------------------------------------------

async def _staff_roles(conn: AsyncConnection, user_id: uuid.UUID) -> tuple[str, ...]:
    rows = await db.fetch_all(
        conn,
        "SELECT r.permissions FROM admin.staff_members m JOIN admin.staff_roles r ON r.key = m.role_key "
        "WHERE m.user_id = :u",
        {"u": user_id},
    )
    perms: set[str] = set()
    for r in rows:
        perms.update(r["permissions"])
    return tuple(sorted(perms))


async def _personal_account(conn: AsyncConnection, user_id: uuid.UUID) -> uuid.UUID:
    acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u", {"u": user_id})
    if acc is None:
        raise NotFound("account missing")
    return uuid.UUID(str(acc))


async def _issue(conn: AsyncConnection, settings: Settings, user_id: uuid.UUID,
                 family: uuid.UUID | None = None, device_id: uuid.UUID | None = None, mfa: bool = False) -> IssuedSession:
    account_id = await _personal_account(conn, user_id)
    family = family or uuid7()
    token, digest = security.new_opaque_token()
    await db.execute(
        conn,
        "INSERT INTO identity.refresh_tokens (user_id, token_hash, family_id, device_id, expires_at, mfa) "
        "VALUES (:u, :h, :f, :d, now() + make_interval(secs => :ttl), :mfa)",
        {"u": user_id, "h": digest, "f": family, "d": device_id, "ttl": settings.refresh_token_ttl_s, "mfa": mfa},
    )
    await db.execute(conn, "UPDATE identity.users SET last_login_at = now() WHERE id = :u", {"u": user_id})
    access = security.issue_access_token(
        secret=settings.jwt_secret.get_secret_value(), issuer=settings.jwt_issuer, ttl_s=settings.access_token_ttl_s,
        user_id=user_id, account_id=account_id, session_family=family, staff=await _staff_roles(conn, user_id), mfa=mfa,
    )
    return IssuedSession(access, token, settings.access_token_ttl_s, account_id)


async def refresh(settings: Settings, ctx: RequestContext, refresh_token: str) -> IssuedSession:
    digest = security.sha256_hex(refresh_token)
    stolen: Any = None
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(
            conn,
            "SELECT t.id, t.user_id, t.family_id, t.expires_at, t.revoked_at, t.mfa, u.status "
            "FROM identity.refresh_tokens t JOIN identity.users u ON u.id = t.user_id "
            "WHERE t.token_hash = :h FOR UPDATE OF t",
            {"h": digest},
        )
        if row is None:
            raise Unauthenticated("session not found", code="session_invalid")
        if row["expires_at"] <= datetime.now(UTC) or row["status"] in {"suspended", "deleted"}:
            raise Unauthenticated("session expired", code="session_invalid")
        if row["revoked_at"] is not None:
            if await _benign_race(conn, row):
                # Two refreshes raced (two tabs, a reload while a refresh was in flight): the browser kept the
                # previous cookie for a few seconds. Continue the same family instead of signing the user out.
                return await _issue(conn, settings, row["user_id"], family=row["family_id"], mfa=row["mfa"])
            stolen = row
        else:
            issued = await _issue(conn, settings, row["user_id"], family=row["family_id"], mfa=row["mfa"])
            await db.execute(
                conn,
                "UPDATE identity.refresh_tokens SET revoked_at = now(), "
                "replaced_by = (SELECT id FROM identity.refresh_tokens WHERE token_hash = :new) WHERE id = :id",
                {"new": security.sha256_hex(issued.refresh_token), "id": row["id"]},
            )
            return issued
    # Reuse of a token rotated long ago = likely theft. Kill the whole family in its own transaction, so the
    # revocation commits even though this request fails.
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE identity.refresh_tokens SET revoked_at = now() "
                               "WHERE family_id = :f AND revoked_at IS NULL", {"f": stolen["family_id"]})
        await emit(conn, ctx, event_type="identity.session_reuse_detected", aggregate_type="user",
                   aggregate_id=stolen["user_id"], payload={"family_id": str(stolen["family_id"])})
    raise Unauthenticated("session ended, please sign in again", code="session_reused")


REFRESH_RACE_GRACE_S = 60


async def _benign_race(conn: AsyncConnection, row: Any) -> bool:
    """A rotated token presented again within a short grace window, while its family is still alive."""
    return bool(await db.fetch_val(
        conn,
        "SELECT t.revoked_at > now() - make_interval(secs => :g) AND t.replaced_by IS NOT NULL "
        "AND EXISTS (SELECT 1 FROM identity.refresh_tokens f WHERE f.family_id = t.family_id AND f.revoked_at IS NULL) "
        "FROM identity.refresh_tokens t WHERE t.id = :id",
        {"id": row["id"], "g": REFRESH_RACE_GRACE_S},
    ))


async def logout(ctx: RequestContext, refresh_token: str | None) -> None:
    async with db.transaction(ctx) as conn:
        if refresh_token:
            await db.execute(
                conn,
                "UPDATE identity.refresh_tokens SET revoked_at = now() WHERE family_id = "
                "(SELECT family_id FROM identity.refresh_tokens WHERE token_hash = :h) AND revoked_at IS NULL",
                {"h": security.sha256_hex(refresh_token)},
            )


# --- registration & password login ------------------------------------------------------------------

async def normalize_for(ctx: RequestContext, raw: str) -> str:
    from vendii.core.country import countries

    info = (await countries()).get(ctx.country)
    try:
        return normalize_phone(raw, info.phone_prefix if info else "+355", info.trunk_prefix if info else "0")
    except ValueError as exc:
        raise ValidationFailed("not a valid phone number", code="bad_phone",
                               details={"fields": [{"field": "phone", "code": "bad_format", "message": str(exc)}]}) from exc


async def _create_user(conn: AsyncConnection, ctx: RequestContext, *, email: str | None, phone: str | None,
                       password_hash: str | None, display_name: str, locale: str,
                       phone_verified: bool = False) -> uuid.UUID:
    user_id = uuid7()
    lang = locale if await db.fetch_val(conn, "SELECT 1 FROM i18n.languages WHERE code = :l AND is_active",
                                        {"l": locale}) else "en"
    await db.execute(
        conn,
        "INSERT INTO identity.users (id, email, phone_e164, phone_verified_at, password_hash, locale, country_code, "
        "currency, timezone, terms_version, terms_accepted_at) SELECT :id, :email, :phone, CASE WHEN :pv THEN now() END, "
        ":ph, :loc, c.code, c.default_currency, c.timezone, "
        "coalesce((SELECT value #>> '{}' FROM admin.settings WHERE key = 'legal.terms_version'), '2026-12'), now() "
        "FROM geo.countries c WHERE c.code = :cc",
        {"id": user_id, "email": email, "phone": phone, "pv": phone_verified, "ph": password_hash, "loc": lang,
         "cc": ctx.country},
    )
    account_id = uuid7()
    await db.execute(
        conn,
        "INSERT INTO identity.accounts (id, kind, user_id, display_name, languages, country_code) "
        "VALUES (:id, 'individual', :u, :name, ARRAY[CAST(:loc AS text)], :cc)",
        {"id": account_id, "u": user_id, "name": display_name, "loc": lang, "cc": ctx.country},
    )
    await db.execute(conn, "INSERT INTO ai.agent_profiles (account_id, language) VALUES (:a, :l)",
                     {"a": account_id, "l": lang})
    await emit(conn, ctx, event_type="identity.user_registered", aggregate_type="user", aggregate_id=user_id,
               payload={"account_id": str(account_id), "has_email": bool(email), "has_phone": bool(phone)})
    return user_id


async def claim_unverified_email(conn: AsyncConnection, ctx: RequestContext, user_id: uuid.UUID | str) -> bool:
    """The first person to prove they hold an address that was never verified on an account gets that account clean.

    Anyone can sign up with someone else's email before its owner does. When the owner then proves the address
    (a code to it, Google/Apple/Microsoft saying it is theirs, a reset link), whatever was set up on the account
    before stops working: the password, a phone, an authenticator, other social sign-ins and every open session.
    Returns True when there was something to clear."""
    from vendii.config import get_settings
    from vendii.core.revocation import revoke_user

    unverified = await db.fetch_val(
        conn, "SELECT email_verified_at IS NULL FROM identity.users WHERE id = :u FOR UPDATE", {"u": user_id})
    if not unverified:
        return False
    await db.execute(conn, "UPDATE identity.users SET password_hash = NULL, phone_e164 = NULL, phone_verified_at = NULL, "
                           "mfa_enabled = false, email_verified_at = now() WHERE id = :u", {"u": user_id})
    await db.execute(conn, "DELETE FROM identity.mfa_factors WHERE user_id = :u", {"u": user_id})
    await db.execute(conn, "DELETE FROM identity.auth_identities WHERE user_id = :u", {"u": user_id})
    await db.execute(conn, "UPDATE identity.refresh_tokens SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL",
                     {"u": user_id})
    accounts = [str(r["id"]) for r in await db.fetch_all(conn, "SELECT id FROM identity.accounts WHERE user_id = :u",
                                                         {"u": user_id})]
    try:
        ttl = get_settings().access_token_ttl_s
    except Exception:  # settings unreadable: a generous window still covers any live token
        ttl = 3600
    await revoke_user(user_id, accounts, ttl, keep_new=True)
    await audit(conn, ctx, action="user.email_claimed", target_type="user", target_id=uuid.UUID(str(user_id)))
    await emit(conn, ctx, event_type="identity.email_verified", aggregate_type="user", aggregate_id=uuid.UUID(str(user_id)))
    return True


async def register(settings: Settings, ctx: RequestContext, body: s.RegisterIn) -> IssuedSession:
    await rate_limit(f"register:{ctx.ip_hash}", limit=10, window_s=3600)
    if body.phone:
        body = body.model_copy(update={"phone": await normalize_for(ctx, body.phone)})
    pw_hash = security.hash_password(body.password) if body.password else None
    async with db.transaction(ctx) as conn:
        if body.email and await db.fetch_val(conn, "SELECT 1 FROM identity.users WHERE email = :e", {"e": body.email}):
            raise Conflict("an account with this email already exists", code="email_taken")
        if body.phone and await db.fetch_val(
            conn, "SELECT 1 FROM identity.users WHERE phone_e164 = :p AND phone_verified_at IS NOT NULL "
                  "AND deleted_at IS NULL", {"p": body.phone}):
            raise Conflict("this phone number already has an account — sign in with a code instead",
                           code="phone_taken")
        user_id = await _create_user(conn, ctx, email=str(body.email) if body.email else None, phone=body.phone,
                                     password_hash=pw_hash, display_name=body.display_name, locale=body.locale)
        business_id = None
        if body.account_type == "business" and body.company_name:
            # The company exists from the first screen; its logo and details follow on its own setup page.
            me = replace(ctx, actor=replace(ctx.actor, kind="user", user_id=user_id,
                                            account_id=await _personal_account(conn, user_id)))
            business_id = await _insert_organization(conn, me, s.OrgIn(kind="business", legal_name=body.company_name))
        issued = await _issue(conn, settings, user_id)
        return replace(issued, business_account_id=business_id)


@dataclass(frozen=True)
class MfaChallenge:
    mfa_token: str


async def _session_or_challenge(conn: AsyncConnection, settings: Settings, user_id: uuid.UUID) -> IssuedSession | MfaChallenge:
    from vendii.modules.identity.mfa import has_totp, issue_mfa_token

    if await has_totp(conn, user_id):
        return MfaChallenge(issue_mfa_token(settings, user_id))
    return await _issue(conn, settings, user_id)


async def login(settings: Settings, ctx: RequestContext, body: s.LoginIn) -> IssuedSession | MfaChallenge:
    await rate_limit(f"login:ip:{ctx.ip_hash}", limit=20, window_s=300)
    await rate_limit(f"login:email:{security.sha256_hex(str(body.email).lower())}", limit=8, window_s=900)
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(
            conn, "SELECT id, password_hash, status FROM identity.users WHERE email = :e AND deleted_at IS NULL",
            {"e": str(body.email)})
        ok, new_hash = security.verify_password(row["password_hash"] if row else None, body.password)
        if not row or not ok:
            raise Unauthenticated("email or password is wrong", code="bad_credentials")
        if row["status"] in {"suspended", "deleted"}:
            raise Forbidden("this account is suspended", code="account_suspended")
        if new_hash:
            await db.execute(conn, "UPDATE identity.users SET password_hash = :h WHERE id = :u",
                             {"h": new_hash, "u": row["id"]})
        return await _session_or_challenge(conn, settings, row["id"])


# --- one-time codes -------------------------------------------------------------------------------------

async def request_otp(settings: Settings, ctx: RequestContext, body: s.OtpRequestIn) -> s.OtpChallengeOut:
    if body.channel != "email":
        body = body.model_copy(update={"destination": await normalize_for(ctx, body.destination)})
    dest_key = security.hmac_id(settings.trust_hmac_key.get_secret_value(), body.destination)
    await rate_limit(f"otp:dest:{dest_key}", limit=5, window_s=3600)
    await rate_limit(f"otp:ip:{ctx.ip_hash}", limit=20, window_s=3600)
    if body.purpose in {"verify_phone", "verify_email"} and ctx.actor.user_id is None:
        raise Unauthenticated("sign in to verify a contact")
    if body.channel != "email" and not channels.whatsapp_ready(settings):
        # Not set up on this deployment yet: say so plainly instead of failing after the code is stored.
        raise NotAvailable("codes by WhatsApp aren't available yet; use your email instead", code="whatsapp_unavailable")
    code = security.new_otp()
    challenge_id = uuid7()
    expires = datetime.now(UTC) + OTP_TTL
    async with db.transaction(ctx) as conn:
        recent = await db.fetch_val(
            conn, "SELECT count(*) FROM identity.otp_challenges WHERE destination = :d "
                  "AND created_at > now() - interval '45 seconds'", {"d": body.destination})
        if recent:
            raise RateLimited("wait a few seconds before asking for another code", details={"retry_after_s": 45})
        await db.execute(
            conn,
            "INSERT INTO identity.otp_challenges (id, channel, destination, purpose, code_hash, expires_at) "
            "VALUES (:id, :c, :d, :p, :h, :e)",
            {"id": challenge_id, "c": body.channel, "d": body.destination, "p": body.purpose,
             "h": security.otp_hash(settings.otp_hmac_key.get_secret_value(), challenge_id, code), "e": expires},
        )
    try:
        await channels.send_otp(settings, channel=body.channel, destination=body.destination, code=code,
                                locale=ctx.actor.locale, country=ctx.country, purpose=body.purpose)
    except (channels.ChannelUnavailable, httpx.HTTPError) as exc:
        # The code never left: drop it so asking again works at once, and tell the person what to do.
        async with db.transaction(ctx) as conn:
            await db.execute(conn, "DELETE FROM identity.otp_challenges WHERE id = :id", {"id": challenge_id})
        raise UpstreamFailed("we couldn't send the code just now; try again in a minute",
                             code="code_not_sent", details={"channel": body.channel}) from exc
    return s.OtpChallengeOut(challenge_id=challenge_id, expires_at=expires, channel=body.channel)


async def _consume_otp(conn: AsyncConnection, settings: Settings, body: s.OtpVerifyIn) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT * FROM identity.otp_challenges WHERE id = :id FOR UPDATE",
                             {"id": body.challenge_id})
    if row is None or row["consumed_at"] is not None or row["expires_at"] <= datetime.now(UTC):
        raise ValidationFailed("this code has expired, ask for a new one", code="otp_expired")
    if row["attempts"] >= OTP_MAX_ATTEMPTS:
        raise ValidationFailed("too many wrong codes, ask for a new one", code="otp_locked")
    if not security.otp_matches(settings.otp_hmac_key.get_secret_value(), body.challenge_id, body.code,
                                row["code_hash"]):
        await db.execute(conn, "UPDATE identity.otp_challenges SET attempts = attempts + 1 WHERE id = :id",
                         {"id": body.challenge_id})
        raise ValidationFailed("that code is not right", code="otp_wrong",
                               details={"attempts_left": OTP_MAX_ATTEMPTS - row["attempts"] - 1})
    await db.execute(conn, "UPDATE identity.otp_challenges SET consumed_at = now() WHERE id = :id",
                     {"id": body.challenge_id})
    return row


async def verify_otp(settings: Settings, ctx: RequestContext, body: s.OtpVerifyIn) -> IssuedSession | MfaChallenge | None:
    # Wrong guesses must persist even though we raise, so they commit in their own transaction.
    async with db.transaction(ctx) as conn:
        try:
            ch = await _consume_otp(conn, settings, body)
        except ValidationFailed as exc:
            if exc.code != "otp_wrong":
                raise
            failure: ValidationFailed | None = exc
        else:
            failure = None
    if failure:
        raise failure

    async with db.transaction(ctx) as conn:
        purpose, dest = ch["purpose"], ch["destination"]
        if purpose == "login":
            user = await db.fetch_one(
                conn, "SELECT id, status FROM identity.users WHERE phone_e164 = :p AND phone_verified_at IS NOT NULL "
                      "AND deleted_at IS NULL", {"p": dest}) if ch["channel"] != "email" else await db.fetch_one(
                conn, "SELECT id, status FROM identity.users WHERE email = :e AND deleted_at IS NULL", {"e": dest})
            if user is None:
                if ch["channel"] == "email":
                    raise NotFound("no account with this email", code="no_account")
                user_id = await _create_user(conn, ctx, email=None, phone=dest, password_hash=None,
                                             display_name=body.display_name or "VENDII user",
                                             locale=ctx.actor.locale, phone_verified=True)
            else:
                if user["status"] in {"suspended", "deleted"}:
                    raise Forbidden("this account is suspended", code="account_suspended")
                user_id = user["id"]
                if ch["channel"] == "email":
                    await claim_unverified_email(conn, ctx, user_id)
            return await _session_or_challenge(conn, settings, user_id)

        if purpose == "reset_password":
            if not body.new_password:
                raise ValidationFailed("choose a new password", code="password_required")
            # Only the contact the code went to, and only a verified phone: an unverified number on someone's
            # profile must never become a way into their account.
            user = await db.fetch_one(
                conn, "SELECT id, status FROM identity.users WHERE phone_e164 = :d AND phone_verified_at IS NOT NULL "
                      "AND deleted_at IS NULL", {"d": dest}) if ch["channel"] != "email" else await db.fetch_one(
                conn, "SELECT id, status FROM identity.users WHERE email = :d AND deleted_at IS NULL", {"d": dest})
            if user is None:
                raise NotFound("no account for this contact", code="no_account")
            if user["status"] in {"suspended", "deleted"}:
                raise Forbidden("this account is suspended", code="account_suspended")
            user_id = user["id"]
            if ch["channel"] == "email":
                await claim_unverified_email(conn, ctx, user_id)
            await db.execute(conn, "UPDATE identity.users SET password_hash = :h WHERE id = :u",
                             {"h": security.hash_password(body.new_password), "u": user_id})
            # Every other session ends now: refresh tokens, live access tokens and open sockets.
            await db.execute(conn, "UPDATE identity.refresh_tokens SET revoked_at = now() "
                                   "WHERE user_id = :u AND revoked_at IS NULL", {"u": user_id})
            from vendii.core.revocation import revoke_user

            accounts = [str(r["id"]) for r in await db.fetch_all(conn, "SELECT id FROM identity.accounts WHERE user_id = :u",
                                                                 {"u": user_id})]
            await revoke_user(user_id, accounts, settings.access_token_ttl_s, keep_new=True)
            await audit(conn, ctx, action="user.password_reset", target_type="user", target_id=user_id)
            await emit(conn, ctx, event_type="identity.security_changed", aggregate_type="user",
                       aggregate_id=uuid.UUID(str(user_id)), payload={"change": "password_changed"})
            # A new password is not a second factor: an authenticator still has to be passed.
            return await _session_or_challenge(conn, settings, user_id)

        # verify_phone / verify_email for the signed-in user
        if ctx.actor.user_id is None:
            raise Unauthenticated("sign in to verify a contact")
        if purpose == "verify_phone":
            taken = await db.fetch_val(
                conn, "SELECT 1 FROM identity.users WHERE phone_e164 = :p AND phone_verified_at IS NOT NULL "
                      "AND id <> :u AND deleted_at IS NULL", {"p": dest, "u": ctx.actor.user_id})
            if taken:
                raise Conflict("this phone is verified on another account", code="phone_taken")
            await db.execute(conn, "UPDATE identity.users SET phone_e164 = :p, phone_verified_at = now() WHERE id = :u",
                             {"p": dest, "u": ctx.actor.user_id})
            kind = "phone"
        else:
            await db.execute(conn, "UPDATE identity.users SET email = :e, email_verified_at = now() WHERE id = :u",
                             {"e": dest, "u": ctx.actor.user_id})
            await emit(conn, ctx, event_type="identity.email_verified", aggregate_type="user",
                       aggregate_id=uuid.UUID(str(ctx.actor.user_id)))
            kind = "email"
        account_id = ctx.actor.require_account()
        await db.execute(
            conn, "INSERT INTO identity.verifications (account_id, kind, status, method, decided_at) "
                  "VALUES (:a, :k, 'verified', 'otp', now())", {"a": account_id, "k": kind})
        await db.execute(
            conn, "INSERT INTO trust.signals (subject_type, subject_id, signal_key, polarity, source) "
                  "VALUES ('account', :a, :k, 'positive', 'system')", {"a": account_id, "k": f"{kind}_verified"})
        await emit(conn, ctx, event_type=f"identity.{kind}_verified", aggregate_type="account", aggregate_id=account_id)
        return None


# --- profile & organisations ------------------------------------------------------------------------------

async def me(ctx: RequestContext) -> s.MeOut:
    uid = ctx.actor.user_id
    async with db.read_only() as conn:
        u = await db.fetch_one(conn, "SELECT * FROM identity.users WHERE id = :u", {"u": uid})
        if u is None:
            raise Unauthenticated("user not found")
        accounts = await db.fetch_all(
            conn,
            """
            SELECT a.id, a.kind, a.display_name, a.handle, NULL::text AS role, a.features
              FROM identity.accounts a WHERE a.user_id = :u
            UNION ALL
            SELECT a.id, a.kind, a.display_name, a.handle, m.role, a.features
              FROM identity.organization_members m
              JOIN identity.accounts a ON a.organization_id = m.organization_id
             WHERE m.user_id = :u AND m.removed_at IS NULL
            """,
            {"u": uid},
        )
        staff = await db.fetch_all(conn, "SELECT role_key FROM admin.staff_members WHERE user_id = :u", {"u": uid})
    return s.MeOut(
        user_id=u["id"], email=u["email"], email_verified=u["email_verified_at"] is not None, phone=u["phone_e164"],
        phone_verified=u["phone_verified_at"] is not None, locale=u["locale"], currency=u["currency"],
        timezone=u["timezone"], accounts=[s.AccountOut(**a) for a in accounts],
        staff_roles=[r["role_key"] for r in staff],
    )


async def update_me(ctx: RequestContext, patch: s.MePatch) -> s.MeOut:
    async with db.transaction(ctx) as conn:
        if patch.locale or patch.currency or patch.timezone:
            await db.execute(
                conn,
                "UPDATE identity.users SET locale = coalesce(:l, locale), currency = coalesce(:c, currency), "
                "timezone = coalesce(:t, timezone) WHERE id = :u",
                {"l": patch.locale, "c": patch.currency, "t": patch.timezone, "u": ctx.actor.user_id},
            )
        if patch.display_name:
            await db.execute(conn, "UPDATE identity.accounts SET display_name = :n WHERE user_id = :u",
                             {"n": patch.display_name, "u": ctx.actor.user_id})
    return await me(ctx)


async def create_organization(ctx: RequestContext, body: s.OrgIn) -> s.AccountOut:
    async with db.transaction(ctx) as conn:
        account_id = await _insert_organization(conn, ctx, body)
    return s.AccountOut(id=account_id, kind="organization", display_name=body.trade_name or body.legal_name,
                        handle=None, role="owner")


async def _insert_organization(conn: AsyncConnection, ctx: RequestContext, body: s.OrgIn) -> uuid.UUID:
    """The organisation, its business account and the caller as its owner. Returns the business account."""
    org_id, account_id = uuid7(), uuid7()
    if body.registration_number and await db.fetch_val(
        conn, "SELECT 1 FROM identity.organizations WHERE country_code = :c AND registration_number = :r",
        {"c": body.country_code or ctx.country, "r": body.registration_number}):
        raise Conflict("an organisation with this registration number already exists", code="org_exists")
    await db.execute(
        conn,
        "INSERT INTO identity.organizations (id, kind, legal_name, trade_name, registration_number, vat_number, "
        "country_code, website) VALUES (:id, :k, :ln, :tn, :rn, :vat, :cc, :w)",
        {"id": org_id, "k": body.kind, "ln": body.legal_name, "tn": body.trade_name,
         "rn": body.registration_number, "vat": body.vat_number, "cc": body.country_code or ctx.country,
         "w": body.website},
    )
    await db.execute(
        conn,
        "INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code) "
        "VALUES (:id, 'organization', :o, :n, :cc)",
        {"id": account_id, "o": org_id, "n": body.trade_name or body.legal_name, "cc": body.country_code or ctx.country},
    )
    await db.execute(
        conn,
        "INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES (:o, :u, 'owner')",
        {"o": org_id, "u": ctx.actor.user_id},
    )
    await db.execute(conn, "INSERT INTO ai.agent_profiles (account_id) VALUES (:a)", {"a": account_id})
    await audit(conn, ctx, action="organization.create", target_type="organization", target_id=org_id,
                after=body.model_dump())
    await emit(conn, ctx, event_type="identity.organization_created", aggregate_type="account",
               aggregate_id=account_id, payload={"organization_id": str(org_id), "kind": body.kind})
    return account_id


# --- privacy: data export and account deletion (GDPR art. 15/17/20) -----------------------------------------

EXPORT_QUERIES = {
    "user": "SELECT id, email::text, email_verified_at, phone_e164, phone_verified_at, locale, currency, country_code, "
            "timezone, created_at, last_login_at FROM identity.users WHERE id = :u",
    "accounts": "SELECT id, kind, display_name, handle, bio, languages, country_code, created_at FROM identity.accounts "
                "WHERE user_id = :u",
    "listings": "SELECT l.id, l.public_code, l.status, l.title, l.description, l.price_amount, l.price_currency, "
                "l.attributes, l.created_at, l.published_at FROM listing.listings l JOIN identity.accounts a "
                "ON a.id = l.account_id WHERE a.user_id = :u",
    "messages_sent": "SELECT conversation_id, kind, body, created_at FROM messaging.messages WHERE sender_user_id = :u "
                     "AND deleted_at IS NULL ORDER BY created_at",
    "saved_searches": "SELECT s.name, s.natural_query, s.structured_query, s.created_at FROM search.saved_searches s "
                      "JOIN identity.accounts a ON a.id = s.account_id WHERE a.user_id = :u",
    "favourites": "SELECT f.listing_id, f.created_at FROM listing.saved_listings f JOIN identity.accounts a "
                  "ON a.id = f.account_id WHERE a.user_id = :u",
    "following": "SELECT coalesce(o.trade_name, t.display_name) AS page, t.handle, f.notify, f.created_at "
                 "FROM identity.follows f JOIN identity.accounts a ON a.id = f.follower_account_id "
                 "JOIN identity.accounts t ON t.id = f.account_id LEFT JOIN identity.organizations o "
                 "ON o.id = t.organization_id WHERE a.user_id = :u",
    "career_profile": "SELECT profile, cv_name, target_roles, work_modes, employment_types, needs_visa, updated_at "
                      "FROM identity.career_profiles WHERE user_id = :u",
    "job_applications": "SELECT l.title, l.public_code, j.status, j.profile, j.answers, j.note, j.needs_visa, j.created_at "
                        "FROM listing.job_applications j JOIN listing.listings l ON l.id = j.listing_id "
                        "WHERE j.applicant_user_id = :u ORDER BY j.created_at",
    "reviews_written": "SELECT r.overall, r.body, r.created_at FROM reputation.reviews r JOIN identity.accounts a "
                       "ON a.id = r.reviewer_account_id WHERE a.user_id = :u",
    "ai_preferences": "SELECT p.scope, p.key, p.value, p.updated_at FROM ai.preferences p JOIN identity.accounts a "
                      "ON a.id = p.account_id WHERE a.user_id = :u",
    "notifications": "SELECT n.kind, n.params, n.created_at, n.read_at FROM notify.notifications n JOIN identity.accounts a "
                     "ON a.id = n.account_id WHERE a.user_id = :u ORDER BY n.created_at DESC LIMIT 1000",
    "sessions": "SELECT created_at, expires_at, revoked_at FROM identity.refresh_tokens WHERE user_id = :u",
}


async def export_my_data(ctx: RequestContext) -> dict[str, Any]:
    from vendii.core.redis import rate_limit

    await rate_limit(f"export:{ctx.actor.user_id}", limit=3, window_s=86_400)
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat(), "format": "vendii-export-v1"}
    async with db.transaction(ctx) as conn:
        for key, sql in EXPORT_QUERIES.items():
            out[key] = await db.fetch_all(conn, sql, {"u": ctx.actor.user_id})
        await audit(conn, ctx, action="user.data_export", target_type="user", target_id=ctx.actor.user_id)
    return out


async def delete_my_account(ctx: RequestContext) -> None:
    """Erase personal data, keep what others rely on (messages they received, deals) without identifying the person."""
    uid = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        owner_left = await db.fetch_val(
            conn, "SELECT count(*) FROM admin.staff_members m JOIN admin.staff_roles r ON r.key = m.role_key "
                  "WHERE '*' = ANY(r.permissions) AND m.user_id <> :u", {"u": uid})
        is_owner = await db.fetch_val(conn, "SELECT 1 FROM admin.staff_members m JOIN admin.staff_roles r ON r.key = m.role_key "
                                            "WHERE '*' = ANY(r.permissions) AND m.user_id = :u", {"u": uid})
        if is_owner and not owner_left:
            raise Conflict("you are the last owner — add another owner first", code="last_owner")
        if await db.fetch_val(conn, "SELECT 1 FROM deal.deals d JOIN identity.accounts a ON a.id IN (d.buyer_account_id, "
                                    "d.seller_account_id) WHERE a.user_id = :u AND d.outcome IS NULL LIMIT 1", {"u": uid}):
            raise Conflict("finish or cancel your open deals first", code="open_deals")
        accounts = [r["id"] for r in await db.fetch_all(conn, "SELECT id FROM identity.accounts WHERE user_id = :u", {"u": uid})]
        await db.execute(conn, "UPDATE listing.listings SET status = 'archived', deleted_at = now() "
                               "WHERE account_id = ANY(:a) AND deleted_at IS NULL", {"a": accounts})
        await db.execute(conn, "DELETE FROM search.saved_searches WHERE account_id = ANY(:a)", {"a": accounts})
        await db.execute(conn, "DELETE FROM listing.saved_listings WHERE account_id = ANY(:a)", {"a": accounts})
        await db.execute(conn, "DELETE FROM identity.follows WHERE follower_account_id = ANY(:a)", {"a": accounts})
        await db.execute(conn, "DELETE FROM identity.career_profiles WHERE user_id = :u", {"u": uid})
        await db.execute(conn, "DELETE FROM ai.preferences WHERE account_id = ANY(:a)", {"a": accounts})
        await db.execute(conn, "DELETE FROM identity.contact_channels WHERE account_id = ANY(:a)", {"a": accounts})
        await db.execute(conn, "DELETE FROM notify.push_tokens WHERE user_id = :u", {"u": uid})
        await db.execute(conn, "DELETE FROM identity.mfa_factors WHERE user_id = :u", {"u": uid})
        await db.execute(conn, "DELETE FROM identity.auth_identities WHERE user_id = :u", {"u": uid})
        await db.execute(conn, "DELETE FROM identity.devices WHERE user_id = :u", {"u": uid})
        await db.execute(conn, "UPDATE identity.accounts SET display_name = 'Deleted user', handle = NULL, bio = NULL, "
                               "avatar_media_id = NULL, status = 'closed' WHERE user_id = :u", {"u": uid})
        # users require email OR phone (CHECK): keep a non-identifying, undeliverable placeholder
        await db.execute(conn, "UPDATE identity.users SET email = 'deleted+' || id || '@invalid.vendii', phone_e164 = NULL, "
                               "password_hash = NULL, email_verified_at = NULL, phone_verified_at = NULL, status = 'deleted', "
                               "deleted_at = now(), mfa_enabled = false WHERE id = :u", {"u": uid})
        await db.execute(conn, "UPDATE identity.refresh_tokens SET revoked_at = now() WHERE user_id = :u AND revoked_at IS NULL",
                         {"u": uid})
        await db.execute(conn, "DELETE FROM admin.staff_members WHERE user_id = :u", {"u": uid})
        await audit(conn, ctx, action="user.account_deleted", target_type="user", target_id=uid)
        await emit(conn, ctx, event_type="identity.user_deleted", aggregate_type="user", aggregate_id=uid)
