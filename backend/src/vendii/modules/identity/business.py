"""Business accounts inside one user account.

A person signs up once and gets a personal account. From the dashboard they can open one or more
business accounts (an organisation + its marketplace account), verify a company e-mail on the
company's own domain, add colleagues and publish under the company name. Every call here targets the
business the caller is acting as (X-Acting-Account), so the same endpoints serve every business a
person belongs to.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field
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
    UpstreamFailed,
    ValidationFailed,
)
from vendii.core.ids import uuid7
from vendii.core.outbox import audit, emit
from vendii.core.redis import rate_limit
from vendii.modules.notify import channels

OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
MANAGE_ROLES = {"owner", "admin"}
Role = Literal["admin", "manager", "agent", "member"]
OrgKind = Literal["business", "real_estate_agency", "developer", "dealership", "property_manager",
                  "service_provider", "other"]

# Free and personal mailbox providers: an address there proves nothing about a company.
FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.it", "hotmail.fr", "live.com", "live.it",
    "msn.com", "yahoo.com", "yahoo.it", "yahoo.fr", "yahoo.co.uk", "ymail.com", "rocketmail.com", "icloud.com",
    "me.com", "mac.com", "aol.com", "gmx.com", "gmx.de", "gmx.net", "web.de", "mail.com", "mail.ru", "yandex.com",
    "yandex.ru", "proton.me", "protonmail.com", "pm.me", "tutanota.com", "tuta.io", "zoho.com", "zohomail.com",
    "libero.it", "virgilio.it", "tiscali.it", "alice.it", "inbox.com", "qq.com", "163.com", "126.com",
    "hey.com", "fastmail.com", "abv.bg", "seznam.cz", "wp.pl", "o2.pl", "interia.pl", "t-online.de",
})


class BusinessIn(BaseModel):
    kind: OrgKind = "business"
    legal_name: str = Field(min_length=2, max_length=200)
    trade_name: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=40)   # NUIS in Albania
    vat_number: str | None = Field(default=None, max_length=40)
    website: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    industry: str | None = Field(default=None, max_length=80)
    employees_range: Literal["1", "2-10", "11-50", "51-200", "201-1000", "1000+"] | None = None
    logo_media_id: uuid.UUID | None = None   # required: buyers see the company by its logo


class BusinessPatch(BaseModel):
    kind: OrgKind | None = None
    legal_name: str | None = Field(default=None, min_length=2, max_length=200)
    trade_name: str | None = Field(default=None, max_length=120)
    registration_number: str | None = Field(default=None, max_length=40)
    vat_number: str | None = Field(default=None, max_length=40)
    website: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    industry: str | None = Field(default=None, max_length=80)
    employees_range: Literal["1", "2-10", "11-50", "51-200", "201-1000", "1000+"] | None = None
    logo_media_id: uuid.UUID | None = None


class EmailRequestIn(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EmailConfirmIn(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class PhoneRequestIn(BaseModel):
    phone: str = Field(min_length=6, max_length=40)


class PhoneConfirmIn(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class MemberPatch(BaseModel):
    role: Role


class InviteIn(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Role = "agent"
    title: str | None = Field(default=None, max_length=80)


class InviteTokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


# --- helpers ------------------------------------------------------------------------------------------------

def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].strip().lower().rstrip(".")


def website_domain(website: str | None) -> str | None:
    if not website:
        return None
    raw = website.strip()
    host = urlparse(raw if "://" in raw else f"https://{raw}").hostname or ""
    host = host.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host or None


def domain_matches(mail_domain: str, site_domain: str | None) -> bool:
    """mail@sales.acme.al matches acme.al; mail@acme.al matches www.acme.al. No website = any company domain."""
    if not site_domain:
        return True
    return mail_domain == site_domain or mail_domain.endswith("." + site_domain) or site_domain.endswith("." + mail_domain)


def check_company_email(email: str, website: str | None) -> str:
    domain = email_domain(email)
    if domain in FREE_MAIL_DOMAINS:
        raise ValidationFailed("use an address on your company's own domain, not a free mailbox",
                               code="free_mail_domain", details={"fields": [{"field": "email", "code": "free_mail_domain"}]})
    site = website_domain(website)
    if not domain_matches(domain, site):
        raise ValidationFailed("the e-mail must be on the same domain as the company website",
                               code="domain_mismatch",
                               details={"fields": [{"field": "email", "code": "domain_mismatch"}], "website_domain": site})
    return domain


async def _org_of(conn: AsyncConnection, ctx: RequestContext, *, manage: bool = False) -> dict[str, Any]:
    """The organisation behind the acting account, plus the caller's role in it."""
    account_id = ctx.actor.require_account()
    row = await db.fetch_one(
        conn,
        "SELECT a.id AS account_id, a.handle, a.display_name, a.avatar_media_id, o.*, m.role AS my_role, "
        "(SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id AND v.variant = 'square_256' "
        " UNION ALL SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id AND v.variant = 'square_96' "
        " LIMIT 1) AS logo_key, "
        "(SELECT c.value FROM identity.contact_channels c WHERE c.account_id = a.id AND c.kind = 'phone' "
        " AND c.verified_at IS NOT NULL) AS contact_phone, a.show_phone "
        "FROM identity.accounts a JOIN identity.organizations o ON o.id = a.organization_id "
        "JOIN identity.organization_members m ON m.organization_id = o.id AND m.user_id = :u AND m.removed_at IS NULL "
        "WHERE a.id = :a AND a.kind = 'organization'",
        {"a": account_id, "u": ctx.actor.user_id},
    )
    if row is None:
        raise NotFound("switch to a business account first", code="not_a_business")
    if manage and row["my_role"] not in MANAGE_ROLES:
        raise Forbidden("only the owner or an admin of this business can do that")
    return dict(row)


def _out(row: dict[str, Any], members: int | None = None) -> dict[str, Any]:
    return {
        "account_id": row["account_id"], "organization_id": row["id"], "kind": row["kind"],
        "legal_name": row["legal_name"], "trade_name": row["trade_name"], "display_name": row["display_name"],
        "handle": row["handle"], "registration_number": row["registration_number"], "vat_number": row["vat_number"],
        "website": row["website"], "phone": row.get("phone"), "address": row.get("address"),
        "industry": row["industry"], "employees_range": row["employees_range"], "country_code": row["country_code"],
        "business_email": row.get("business_email"), "email_domain": row.get("email_domain"),
        "domain_verified": row.get("domain_verified_at") is not None, "domain_verified_at": row.get("domain_verified_at"),
        "verified": row["verified_at"] is not None, "status": row["status"], "my_role": row["my_role"],
        "members": members, "logo_key": row.get("logo_key"), "has_logo": row.get("avatar_media_id") is not None,
        # The number buyers call or message on the company's listings (verified), and whether it is shown at all.
        "contact_phone": row.get("contact_phone"), "phone_verified": row.get("contact_phone") is not None,
        "show_phone": row.get("show_phone", True),
    }


# --- businesses I belong to ---------------------------------------------------------------------------------

MAX_BUSINESSES_PER_USER = 10


async def create_business(ctx: RequestContext, body: BusinessIn) -> dict[str, Any]:
    """Open a business account owned by the caller. Returns it; the client then acts as it."""
    from vendii.modules.identity import service
    from vendii.modules.identity.schemas import OrgIn

    await rate_limit(f"biz_create:{ctx.actor.user_id}", limit=5, window_s=86_400)
    async with db.read_only() as conn:
        owned = await db.fetch_val(conn, "SELECT count(*) FROM identity.organization_members WHERE user_id = :u "
                                         "AND role = 'owner' AND removed_at IS NULL", {"u": ctx.actor.user_id})
    if owned >= MAX_BUSINESSES_PER_USER:
        raise ValidationFailed("you already own the maximum number of business accounts", code="too_many_businesses")
    if body.logo_media_id is None:
        raise ValidationFailed("add the company logo", code="logo_required",
                               details={"fields": [{"field": "logo_media_id", "code": "required"}]})
    async with db.read_only() as conn:
        await _check_logo(conn, ctx, body.logo_media_id)
    created = await service.create_organization(ctx, OrgIn(
        kind=body.kind, legal_name=body.legal_name.strip(), trade_name=(body.trade_name or "").strip() or None,
        registration_number=body.registration_number, vat_number=body.vat_number, website=body.website,
    ))
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE identity.organizations SET phone = :p, address = :ad, industry = :i, "
                               "employees_range = :e WHERE id = (SELECT organization_id FROM identity.accounts WHERE id = :a)",
                         {"p": body.phone, "ad": body.address, "i": body.industry, "e": body.employees_range,
                          "a": created.id})
        await _set_logo(conn, created.id, body.logo_media_id)
    return await get_business(replace(ctx, actor=replace(ctx.actor, account_id=created.id)))


async def my_businesses(ctx: RequestContext) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn,
            "SELECT a.id AS account_id, a.display_name, a.handle, o.kind, o.domain_verified_at IS NOT NULL AS domain_verified, "
            "o.verified_at IS NOT NULL AS verified, m.role, "
            "(SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id AND v.variant = 'square_96') AS logo "
            "FROM identity.organization_members m JOIN identity.organizations o ON o.id = m.organization_id "
            "JOIN identity.accounts a ON a.organization_id = o.id "
            "WHERE m.user_id = :u AND m.removed_at IS NULL AND a.status = 'active' ORDER BY m.joined_at",
            {"u": ctx.actor.user_id},
        )
    return [dict(r) for r in rows]


async def get_business(ctx: RequestContext) -> dict[str, Any]:
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx)
        n = await db.fetch_val(conn, "SELECT count(*) FROM identity.organization_members WHERE organization_id = :o "
                                     "AND removed_at IS NULL", {"o": row["id"]})
    return _out(row, int(n))


async def _check_logo(conn: AsyncConnection, ctx: RequestContext, asset_id: uuid.UUID) -> None:
    ok = await db.fetch_val(conn, "SELECT 1 FROM media.assets WHERE id = :id AND kind = 'image' "
                                  "AND status IN ('processing','ready') AND uploaded_by = :u", {"id": asset_id, "u": ctx.actor.user_id})
    if not ok:
        raise ValidationFailed("the logo is missing or still uploading", code="bad_logo",
                               details={"fields": [{"field": "logo_media_id", "code": "bad_logo"}]})


async def _set_logo(conn: AsyncConnection, account_id: uuid.UUID, asset_id: uuid.UUID) -> None:
    await db.execute(conn, "UPDATE identity.accounts SET avatar_media_id = :m WHERE id = :a", {"m": asset_id, "a": account_id})
    await db.execute(conn, "UPDATE identity.organizations SET logo_media_id = :m "
                           "WHERE id = (SELECT organization_id FROM identity.accounts WHERE id = :a)",
                     {"m": asset_id, "a": account_id})


async def update_business(ctx: RequestContext, patch: BusinessPatch) -> dict[str, Any]:
    fields = patch.model_dump(exclude_unset=True)
    logo = fields.pop("logo_media_id", None)
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        if logo:
            await _check_logo(conn, ctx, logo)
            await _set_logo(conn, row["account_id"], logo)
        if fields.get("registration_number") and fields["registration_number"] != row["registration_number"] and \
                await db.fetch_val(conn, "SELECT 1 FROM identity.organizations WHERE country_code = :c AND "
                                         "registration_number = :r AND id <> :id",
                                   {"c": row["country_code"], "r": fields["registration_number"], "id": row["id"]}):
            raise Conflict("another business already uses this registration number", code="org_exists")
        if fields:
            sets = ", ".join(f"{k} = :{k}" for k in fields)
            await db.execute(conn, f"UPDATE identity.organizations SET {sets} WHERE id = :id",
                             {**fields, "id": row["id"]})
            # Changing the website to another domain voids an earlier domain verification.
            if "website" in fields and row.get("domain_verified_at") and \
                    not domain_matches(row.get("email_domain") or "", website_domain(fields["website"])):
                await db.execute(conn, "UPDATE identity.organizations SET domain_verified_at = NULL WHERE id = :id",
                                 {"id": row["id"]})
            # Staff verified this business under its name, number and kind: changing any of them needs a new check,
            # or a verified badge could be carried over to a different (or impersonated) name.
            identity_changed = [k for k in ("legal_name", "trade_name", "registration_number", "kind")
                                if k in fields and fields[k] != row.get(k)]
            if identity_changed and row.get("verified_at"):
                await db.execute(conn, "UPDATE identity.organizations SET verified_at = NULL WHERE id = :id",
                                 {"id": row["id"]})
                await audit(conn, ctx, action="organization.verification_reset", target_type="organization",
                            target_id=row["id"], after={"changed": identity_changed})
            if "trade_name" in fields or "legal_name" in fields:
                name = fields.get("trade_name") or row["trade_name"] or fields.get("legal_name") or row["legal_name"]
                await db.execute(conn, "UPDATE identity.accounts SET display_name = :n WHERE id = :a",
                                 {"n": name, "a": row["account_id"]})
            await audit(conn, ctx, action="organization.update", target_type="organization", target_id=row["id"],
                        before={k: row.get(k) for k in fields}, after=fields)
    return await get_business(ctx)


# --- company e-mail on the company domain -------------------------------------------------------------------

async def request_email_code(settings: Settings, ctx: RequestContext, body: EmailRequestIn) -> dict[str, Any]:
    email = body.email.strip().lower()
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx, manage=True)
    domain = check_company_email(email, row["website"])
    await rate_limit(f"bizmail:org:{row['id']}", limit=6, window_s=3600)
    await rate_limit(f"bizmail:ip:{ctx.ip_hash}", limit=20, window_s=3600)
    code = security.new_otp()
    challenge_id = uuid7()
    expires = datetime.now(UTC) + OTP_TTL
    async with db.transaction(ctx) as conn:
        if await db.fetch_val(conn, "SELECT 1 FROM identity.otp_challenges WHERE destination = :d "
                                    "AND created_at > now() - interval '45 seconds'", {"d": email}):
            raise RateLimited("wait a few seconds before asking for another code", details={"retry_after_s": 45})
        await db.execute(
            conn,
            "INSERT INTO identity.otp_challenges (id, channel, destination, purpose, code_hash, expires_at, organization_id) "
            "VALUES (:id, 'email', :d, 'verify_business_email', :h, :e, :o)",
            {"id": challenge_id, "d": email, "h": security.otp_hash(settings.otp_hmac_key.get_secret_value(), challenge_id, code),
             "e": expires, "o": row["id"]},
        )
    await channels.send_otp(settings, channel="email", destination=email, code=code, locale=ctx.actor.locale,
                            country=ctx.country, purpose="verify_business_email")
    return {"challenge_id": challenge_id, "expires_at": expires, "domain": domain}


async def confirm_email_code(settings: Settings, ctx: RequestContext, body: EmailConfirmIn) -> dict[str, Any]:
    failure: ValidationFailed | None = None
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        ch = await db.fetch_one(conn, "SELECT * FROM identity.otp_challenges WHERE id = :id AND purpose = "
                                      "'verify_business_email' AND organization_id = :o FOR UPDATE",
                                {"id": body.challenge_id, "o": row["id"]})
        if ch is None or ch["consumed_at"] is not None or ch["expires_at"] <= datetime.now(UTC):
            raise ValidationFailed("this code has expired, ask for a new one", code="otp_expired")
        if ch["attempts"] >= OTP_MAX_ATTEMPTS:
            raise ValidationFailed("too many wrong codes, ask for a new one", code="otp_locked")
        if not security.otp_matches(settings.otp_hmac_key.get_secret_value(), body.challenge_id, body.code, ch["code_hash"]):
            # Commit the failed attempt: leave the transaction normally, raise afterwards.
            await db.execute(conn, "UPDATE identity.otp_challenges SET attempts = attempts + 1 WHERE id = :id",
                             {"id": body.challenge_id})
            failure = ValidationFailed("that code is not right", code="otp_wrong",
                                       details={"attempts_left": OTP_MAX_ATTEMPTS - ch["attempts"] - 1})
        else:
            email = str(ch["destination"])
            domain = email_domain(email)
            await db.execute(conn, "UPDATE identity.otp_challenges SET consumed_at = now() WHERE id = :id",
                             {"id": body.challenge_id})
            await db.execute(conn, "UPDATE identity.organizations SET business_email = :e, email_domain = :d, "
                                   "domain_verified_at = now() WHERE id = :id",
                             {"e": email, "d": domain, "id": row["id"]})
            await db.execute(conn, "INSERT INTO identity.verifications (account_id, kind, status, method, decided_at, evidence) "
                                   "VALUES (:a, 'business', 'verified', 'otp', now(), CAST(:ev AS jsonb))",
                             {"a": row["account_id"], "ev": json.dumps({"email_domain": domain})})
            await db.execute(conn, "INSERT INTO trust.signals (subject_type, subject_id, signal_key, polarity, source, evidence) "
                                   "VALUES ('account', :a, 'business_domain_verified', 'positive', 'system', CAST(:ev AS jsonb))",
                             {"a": row["account_id"], "ev": json.dumps({"domain": domain})})
            await audit(conn, ctx, action="organization.domain_verified", target_type="organization", target_id=row["id"],
                        after={"email_domain": domain})
            await emit(conn, ctx, event_type="identity.business_domain_verified", aggregate_type="account",
                       aggregate_id=row["account_id"], payload={"domain": domain})
    if failure:
        raise failure
    return await get_business(ctx)


# --- company phone: the number buyers call or WhatsApp on the company's listings --------------------------------

async def _save_company_phone(conn: AsyncConnection, ctx: RequestContext, settings: Settings, row: dict[str, Any],
                              phone: str, how: str) -> None:
    """One verified number for calls and WhatsApp, replacing any earlier one."""
    value_hash = security.hmac_id(settings.trust_hmac_key.get_secret_value(), phone)
    for kind in ("phone", "whatsapp"):
        await db.execute(
            conn,
            "INSERT INTO identity.contact_channels (account_id, kind, value, value_hash, verified_at, is_public) "
            "VALUES (:a, :k, :v, :h, now(), false) ON CONFLICT (account_id, kind) DO UPDATE SET value = EXCLUDED.value, "
            "value_hash = EXCLUDED.value_hash, verified_at = now(), created_at = now()",
            {"a": row["account_id"], "k": kind, "v": phone, "h": value_hash})
    await db.execute(conn, "INSERT INTO identity.verifications (account_id, kind, status, method, decided_at, evidence) "
                           "VALUES (:a, 'phone', 'verified', 'otp', now(), CAST(:ev AS jsonb))",
                     {"a": row["account_id"], "ev": json.dumps({"how": how})})
    await db.execute(conn, "INSERT INTO trust.signals (subject_type, subject_id, signal_key, polarity, source) "
                           "VALUES ('account', :a, 'phone_verified', 'positive', 'system')", {"a": row["account_id"]})
    await audit(conn, ctx, action="organization.phone_set", target_type="organization", target_id=row["id"],
                before={"phone": row.get("contact_phone")}, after={"phone": phone, "how": how})


async def request_phone_code(settings: Settings, ctx: RequestContext, body: PhoneRequestIn) -> dict[str, Any]:
    """Send a WhatsApp code to the number the company wants buyers to use."""
    from vendii.modules.identity.service import normalize_for

    phone = await normalize_for(ctx, body.phone)
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx, manage=True)
    if not channels.whatsapp_ready(settings):
        raise NotAvailable("codes by WhatsApp aren't available yet; use your own verified number instead",
                           code="whatsapp_unavailable")
    await rate_limit(f"bizphone:org:{row['id']}", limit=6, window_s=3600)
    await rate_limit(f"otp:dest:{security.hmac_id(settings.trust_hmac_key.get_secret_value(), phone)}", limit=5,
                     window_s=3600)
    await rate_limit(f"bizphone:ip:{ctx.ip_hash}", limit=20, window_s=3600)
    code = security.new_otp()
    challenge_id = uuid7()
    expires = datetime.now(UTC) + OTP_TTL
    async with db.transaction(ctx) as conn:
        if await db.fetch_val(conn, "SELECT 1 FROM identity.otp_challenges WHERE destination = :d "
                                    "AND created_at > now() - interval '45 seconds'", {"d": phone}):
            raise RateLimited("wait a few seconds before asking for another code", details={"retry_after_s": 45})
        await db.execute(
            conn,
            "INSERT INTO identity.otp_challenges (id, channel, destination, purpose, code_hash, expires_at, organization_id) "
            "VALUES (:id, 'whatsapp', :d, 'verify_business_phone', :h, :e, :o)",
            {"id": challenge_id, "d": phone, "h": security.otp_hash(settings.otp_hmac_key.get_secret_value(), challenge_id, code),
             "e": expires, "o": row["id"]},
        )
    try:
        await channels.send_otp(settings, channel="whatsapp", destination=phone, code=code, locale=ctx.actor.locale,
                                country=ctx.country)
    except (channels.ChannelUnavailable, httpx.HTTPError) as exc:  # the code never left: drop it, asking again works
        async with db.transaction(ctx) as conn:
            await db.execute(conn, "DELETE FROM identity.otp_challenges WHERE id = :id", {"id": challenge_id})
        raise UpstreamFailed("we couldn't send the code just now; try again in a minute", code="code_not_sent") from exc
    return {"challenge_id": challenge_id, "expires_at": expires, "phone": phone}


async def confirm_phone_code(settings: Settings, ctx: RequestContext, body: PhoneConfirmIn) -> dict[str, Any]:
    failure: ValidationFailed | None = None
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        ch = await db.fetch_one(conn, "SELECT * FROM identity.otp_challenges WHERE id = :id AND purpose = "
                                      "'verify_business_phone' AND organization_id = :o FOR UPDATE",
                                {"id": body.challenge_id, "o": row["id"]})
        if ch is None or ch["consumed_at"] is not None or ch["expires_at"] <= datetime.now(UTC):
            raise ValidationFailed("this code has expired, ask for a new one", code="otp_expired")
        if ch["attempts"] >= OTP_MAX_ATTEMPTS:
            raise ValidationFailed("too many wrong codes, ask for a new one", code="otp_locked")
        if not security.otp_matches(settings.otp_hmac_key.get_secret_value(), body.challenge_id, body.code, ch["code_hash"]):
            # Commit the failed attempt: leave the transaction normally, raise afterwards.
            await db.execute(conn, "UPDATE identity.otp_challenges SET attempts = attempts + 1 WHERE id = :id",
                             {"id": body.challenge_id})
            failure = ValidationFailed("that code is not right", code="otp_wrong",
                                       details={"attempts_left": OTP_MAX_ATTEMPTS - ch["attempts"] - 1})
        else:
            await db.execute(conn, "UPDATE identity.otp_challenges SET consumed_at = now() WHERE id = :id",
                             {"id": body.challenge_id})
            await _save_company_phone(conn, ctx, settings, row, str(ch["destination"]), "whatsapp_code")
    if failure:
        raise failure
    return await get_business(ctx)


async def use_my_phone(settings: Settings, ctx: RequestContext) -> dict[str, Any]:
    """The owner or admin's own verified number becomes the company number (no new code needed)."""
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        mine = await db.fetch_val(conn, "SELECT phone_e164 FROM identity.users WHERE id = :u AND phone_verified_at IS NOT NULL",
                                  {"u": ctx.actor.user_id})
        if not mine:
            raise ValidationFailed("verify your own phone first", code="phone_unverified")
        await _save_company_phone(conn, ctx, settings, row, str(mine), "member_phone")
    return await get_business(ctx)


async def remove_phone(ctx: RequestContext) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        await db.execute(conn, "DELETE FROM identity.contact_channels WHERE account_id = :a AND kind IN ('phone','whatsapp')",
                         {"a": row["account_id"]})
        await audit(conn, ctx, action="organization.phone_removed", target_type="organization", target_id=row["id"],
                    before={"phone": row.get("contact_phone")})
    return await get_business(ctx)


# --- team ---------------------------------------------------------------------------------------------------

async def members(ctx: RequestContext) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx)
        rows = await db.fetch_all(
            conn,
            "SELECT m.user_id, m.role, m.title, m.joined_at, m.show_on_profile, u.email::text AS email, pa.display_name, pa.handle, "
            "m.work_email::text AS work_email, m.work_email_verified_at, "
            "(SELECT v.storage_key FROM media.variants v WHERE v.asset_id = pa.avatar_media_id AND v.variant = 'square_96') AS avatar "
            "FROM identity.organization_members m JOIN identity.users u ON u.id = m.user_id "
            "LEFT JOIN identity.accounts pa ON pa.user_id = u.id AND pa.kind = 'individual' "
            "WHERE m.organization_id = :o AND m.removed_at IS NULL "
            "ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 WHEN 'manager' THEN 2 ELSE 3 END, m.joined_at",
            {"o": row["id"]},
        )
    can_see_email = row["my_role"] in MANAGE_ROLES
    # Colleagues see each other's work address (it is the company's); a personal login address only managers see.
    return [{**dict(r), "email": r["email"] if can_see_email else None, "me": r["user_id"] == ctx.actor.user_id,
             "company_email": is_company_email(r["work_email"], row)} for r in rows]


# --- adding colleagues: an invitation to their work address, which they accept from their own account -----------

INVITE_MAX_SENDS = 5


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _company_domain(row: dict[str, Any]) -> str | None:
    """The company's own mail domain: the one it proved, else its website's."""
    if row.get("domain_verified_at") and row.get("email_domain"):
        return str(row["email_domain"])
    return website_domain(row.get("website"))


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def check_work_email(email: str, row: dict[str, Any]) -> str:
    """Any email can be invited, a company address or a personal one (many small businesses work from Gmail).
    Only the owner of that address can accept: through the link sent to it, or from an account that proved it."""
    if not EMAIL_RE.match(email or ""):
        raise ValidationFailed("enter a valid email address", code="bad_email",
                               details={"fields": [{"field": "email", "code": "bad_email"}]})
    return email_domain(email)


def is_company_email(email: str | None, row: dict[str, Any]) -> bool:
    """True when the address is on the company's own domain: shown as a verified company email."""
    if not email:
        return False
    company = _company_domain(row)
    domain = email_domain(email)
    return bool(company) and domain not in FREE_MAIL_DOMAINS and domain_matches(domain, company)


async def invites(ctx: RequestContext) -> list[dict[str, Any]]:
    """Open invitations (waiting until accepted or withdrawn; older ones may carry an end date). Owners and admins."""
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx, manage=True)
        rows = await db.fetch_all(
            conn,
            "SELECT i.id, i.work_email::text AS work_email, i.role, i.title, i.sent_count, i.last_sent_at, i.expires_at, "
            "i.created_at, coalesce(pa.display_name, '') AS invited_by_name, coalesce(i.expires_at <= now(), false) AS expired "
            "FROM identity.organization_invites i "
            "LEFT JOIN identity.accounts pa ON pa.user_id = i.invited_by AND pa.kind = 'individual' "
            "WHERE i.organization_id = :o AND i.accepted_at IS NULL AND i.revoked_at IS NULL ORDER BY i.created_at DESC",
            {"o": row["id"]})
    return [{**dict(r), "company_email": is_company_email(r["work_email"], row)} for r in rows]


async def _mail_invite(settings: Settings, ctx: RequestContext, row: dict[str, Any], *, email: str, role: str,
                       token: str) -> None:
    from vendii.modules.notify.templates import render

    locale = ctx.actor.locale or "en"
    async with db.read_only() as conn:
        inviter = await db.fetch_val(conn, "SELECT display_name FROM identity.accounts WHERE user_id = :u "
                                           "AND kind = 'individual'", {"u": ctx.actor.user_id})
    from vendii.modules.notify.copy_more import WORDS

    url = f"{settings.public_web_url.rstrip('/')}/{locale}/join/team?t={token}"
    words = {**WORDS["en"], **WORDS.get(locale, {})}
    who = inviter or row["display_name"]
    mail = render("team_invite", locale, {"inviter": who, "company": row["display_name"],
                                          "role": ROLE_WORDS.get(locale, ROLE_WORDS["en"])[role], "email": email},
                  cta_url=url, hero=row["display_name"],
                  details=[("role", role), ("work_email", email)],
                  status=("status", words["pending"], "signal"))
    await channels.send_email(settings, to=email, subject=mail.subject, html=mail.html, text=mail.text,
                              tags={"kind": "team_invite"})


ROLE_WORDS = {
    "en": {"admin": "an admin", "manager": "a manager", "agent": "a sales agent", "member": "a team member"},
    "sq": {"admin": "administrator", "manager": "menaxher", "agent": "agjent shitjesh", "member": "anëtar i ekipit"},
    "it": {"admin": "amministratore", "manager": "responsabile", "agent": "agente di vendita", "member": "membro del team"},
    "ar": {"admin": "مسؤول", "manager": "مدير", "agent": "مندوب مبيعات", "member": "عضو في الفريق"},
}


async def invite_member(settings: Settings, ctx: RequestContext, body: InviteIn) -> list[dict[str, Any]]:
    """Invite a colleague by their work address. Asking again for the same address sends a fresh link."""
    email = body.email.strip().lower()
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx, manage=True)
    check_work_email(email, row)
    await rate_limit(f"biz_invite:org:{row['id']}", limit=40, window_s=24 * 3600)
    token = secrets.token_urlsafe(32)
    async with db.transaction(ctx) as conn:
        if await db.fetch_val(conn, "SELECT 1 FROM identity.organization_members WHERE organization_id = :o "
                                    "AND work_email = :e AND removed_at IS NULL", {"o": row["id"], "e": email}):
            raise Conflict("this colleague is already on the team", code="already_member")
        await db.execute(
            conn,
            "INSERT INTO identity.organization_invites (organization_id, work_email, role, title, token_hash, invited_by, "
            "expires_at) VALUES (:o, :e, :r, :t, :h, :by, :x) "
            "ON CONFLICT (organization_id, work_email) WHERE accepted_at IS NULL AND revoked_at IS NULL "
            "DO UPDATE SET role = EXCLUDED.role, title = EXCLUDED.title, token_hash = EXCLUDED.token_hash, "
            "invited_by = EXCLUDED.invited_by, expires_at = EXCLUDED.expires_at, last_sent_at = now(), "
            "sent_count = identity.organization_invites.sent_count + 1",
            {"o": row["id"], "e": email, "r": body.role, "t": (body.title or "").strip() or None, "h": _token_hash(token),
             "by": ctx.actor.user_id, "x": None})
        sent = await db.fetch_val(conn, "SELECT sent_count FROM identity.organization_invites WHERE organization_id = :o "
                                        "AND work_email = :e AND accepted_at IS NULL AND revoked_at IS NULL",
                                  {"o": row["id"], "e": email})
        if sent and sent > INVITE_MAX_SENDS:
            raise RateLimited("this address has had enough invitations; ask your colleague to check their inbox",
                              code="invite_limit")
        await audit(conn, ctx, action="organization.member_invite", target_type="organization", target_id=row["id"],
                    after={"work_email": email, "role": body.role})
        await notify_invitee(conn, email, row["display_name"])
    await _mail_invite(settings, ctx, row, email=email, role=body.role, token=token)
    return await invites(ctx)


async def resend_invite(settings: Settings, ctx: RequestContext, invite_id: uuid.UUID) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        row = await _org_of(conn, ctx, manage=True)
        inv = await db.fetch_one(conn, "SELECT work_email::text AS work_email, role, title FROM identity.organization_invites "
                                       "WHERE id = :i AND organization_id = :o AND accepted_at IS NULL AND revoked_at IS NULL",
                                 {"i": invite_id, "o": row["id"]})
    if inv is None:
        raise NotFound("invitation not found")
    return await invite_member(settings, ctx, InviteIn(email=inv["work_email"], role=inv["role"], title=inv["title"]))


async def revoke_invite(ctx: RequestContext, invite_id: uuid.UUID) -> list[dict[str, Any]]:
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        done = await db.fetch_val(conn, "UPDATE identity.organization_invites SET revoked_at = now() WHERE id = :i "
                                        "AND organization_id = :o AND accepted_at IS NULL AND revoked_at IS NULL RETURNING id",
                                  {"i": invite_id, "o": row["id"]})
        if done is None:
            raise NotFound("invitation not found")
        await audit(conn, ctx, action="organization.member_invite_revoked", target_type="organization",
                    target_id=row["id"], after={"invite_id": str(invite_id)})
    return await invites(ctx)


async def _invite_by_token(conn: AsyncConnection, token: str, *, lock: bool = False) -> dict[str, Any] | None:
    row = await db.fetch_one(
        conn,
        "SELECT i.*, i.work_email::text AS work_email, a.id AS account_id, a.display_name AS company, a.handle, "
        "(SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id AND v.variant = 'square_96') AS logo_key "
        "FROM identity.organization_invites i JOIN identity.accounts a ON a.organization_id = i.organization_id "
        "AND a.kind = 'organization' WHERE i.token_hash = :h" + (" FOR UPDATE OF i" if lock else ""),
        {"h": _token_hash(token)})
    return dict(row) if row else None


def _invite_state(inv: dict[str, Any]) -> str:
    if inv["accepted_at"] is not None:
        return "accepted"
    if inv["revoked_at"] is not None:
        return "revoked"
    # Invitations stay open until accepted or withdrawn; only ones made before that rule carry an end date.
    return "expired" if inv["expires_at"] is not None and inv["expires_at"] <= datetime.now(UTC) else "open"


async def invite_preview(token: str) -> dict[str, Any]:
    """What the join page shows before the colleague accepts: which business, which role, which address."""
    async with db.read_only() as conn:
        inv = await _invite_by_token(conn, token)
    if inv is None:
        raise NotFound("this invitation link is not valid", code="invite_not_found")
    return {"company": inv["company"], "account_id": inv["account_id"], "handle": inv["handle"], "logo": inv["logo_key"],
            "role": inv["role"], "title": inv["title"], "work_email": inv["work_email"], "state": _invite_state(inv),
            "expires_at": inv["expires_at"]}


async def accept_invite(ctx: RequestContext, body: InviteTokenIn) -> dict[str, Any]:
    """The colleague, signed in to their own account, accepts: the link proved the work address is theirs."""
    uid = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        inv = await _invite_by_token(conn, body.token, lock=True)
        if inv is None:
            raise NotFound("this invitation link is not valid", code="invite_not_found")
        state = _invite_state(inv)
        if state == "accepted" and inv["accepted_by"] == uid:
            return {"account_id": inv["account_id"], "company": inv["company"], "role": inv["role"]}
        if state != "open":
            raise ValidationFailed({"accepted": "this invitation was already used", "revoked": "this invitation was withdrawn",
                                    "expired": "this invitation has expired; ask for a new one"}[state],
                                   code=f"invite_{state}")
        await _join(conn, ctx, inv, uid)
    return {"account_id": inv["account_id"], "company": inv["company"], "role": inv["role"]}


async def _join(conn: AsyncConnection, ctx: RequestContext, inv: dict[str, Any], uid: uuid.UUID) -> None:
    """Put the person on the team from an open invitation (the caller has checked how they proved the address)."""
    member = await db.fetch_one(conn, "SELECT removed_at FROM identity.organization_members WHERE organization_id = :o "
                                      "AND user_id = :u", {"o": inv["organization_id"], "u": uid})
    if member and member["removed_at"] is None:
        raise Conflict("you are already on this team", code="already_member")
    if await db.fetch_val(conn, "SELECT 1 FROM identity.organization_members WHERE organization_id = :o "
                                "AND work_email = :e AND removed_at IS NULL", {"o": inv["organization_id"], "e": inv["work_email"]}):
        raise Conflict("someone on the team already uses this work address", code="work_email_taken")
    await db.execute(
        conn,
        "INSERT INTO identity.organization_members (organization_id, user_id, role, title, invited_by, work_email, "
        "work_email_verified_at) VALUES (:o, :u, :r, :t, :by, :e, now()) "
        "ON CONFLICT (organization_id, user_id) DO UPDATE SET role = EXCLUDED.role, title = EXCLUDED.title, "
        "removed_at = NULL, joined_at = now(), invited_by = EXCLUDED.invited_by, work_email = EXCLUDED.work_email, "
        "work_email_verified_at = now()",
        {"o": inv["organization_id"], "u": uid, "r": inv["role"], "t": inv["title"], "by": inv["invited_by"],
         "e": inv["work_email"]})
    await db.execute(conn, "UPDATE identity.organization_invites SET accepted_at = now(), accepted_by = :u WHERE id = :i",
                     {"u": uid, "i": inv["id"]})
    await audit(conn, ctx, action="organization.member_add", target_type="organization", target_id=inv["organization_id"],
                after={"user_id": str(uid), "role": inv["role"], "work_email": inv["work_email"], "via": "invite"})
    await emit(conn, ctx, event_type="identity.member_added", aggregate_type="account", aggregate_id=inv["account_id"],
               payload={"user_id": str(uid), "role": inv["role"], "business": inv["company"]})


async def change_member(ctx: RequestContext, user_id: uuid.UUID, patch: MemberPatch) -> list[dict[str, Any]]:
    async with db.transaction(ctx) as conn:
        row = await _org_of(conn, ctx, manage=True)
        target = await db.fetch_val(conn, "SELECT role FROM identity.organization_members WHERE organization_id = :o "
                                          "AND user_id = :u AND removed_at IS NULL", {"o": row["id"], "u": user_id})
        if target is None:
            raise NotFound("not a member of this business")
        if target == "owner":
            raise Forbidden("the owner's role cannot be changed")
        await db.execute(conn, "UPDATE identity.organization_members SET role = :r WHERE organization_id = :o AND user_id = :u",
                         {"r": patch.role, "o": row["id"], "u": user_id})
        await audit(conn, ctx, action="organization.member_role", target_type="organization", target_id=row["id"],
                    before={"user_id": str(user_id), "role": target}, after={"role": patch.role})
    return await members(ctx)


async def remove_member(ctx: RequestContext, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """Owners/admins remove anyone but the owner; anyone can leave (remove themselves) except the owner."""
    async with db.transaction(ctx) as conn:
        leaving = user_id == ctx.actor.user_id
        row = await _org_of(conn, ctx, manage=not leaving)
        target = await db.fetch_val(conn, "SELECT role FROM identity.organization_members WHERE organization_id = :o "
                                          "AND user_id = :u AND removed_at IS NULL", {"o": row["id"], "u": user_id})
        if target is None:
            raise NotFound("not a member of this business")
        if target == "owner":
            raise Forbidden("the owner cannot leave or be removed; transfer the business first")
        await db.execute(conn, "UPDATE identity.organization_members SET removed_at = now() WHERE organization_id = :o "
                               "AND user_id = :u", {"o": row["id"], "u": user_id})
        await db.execute(conn, "DELETE FROM identity.organization_group_members gm USING identity.organization_groups g "
                               "WHERE g.id = gm.group_id AND g.organization_id = :o AND gm.user_id = :u",
                         {"o": row["id"], "u": user_id})
        await audit(conn, ctx, action="organization.member_remove", target_type="organization", target_id=row["id"],
                    before={"user_id": str(user_id), "role": target})
        await emit(conn, ctx, event_type="identity.member_removed", aggregate_type="account",
                   aggregate_id=row["account_id"], payload={"user_id": str(user_id)})
    return [] if leaving else await members(ctx)


# --- the platform's view: every team invitation and what became of its email --------------------------------------

INVITE_STATES = ("waiting", "expired", "accepted", "withdrawn")


async def staff_invites(q: str | None = None, state: str | None = None, limit: int = 200) -> dict[str, Any]:
    """For VENDII staff (Dashboard → Email → Invitations): who was invited to which company, by whom, whether they
    joined, and the delivery status of the last invitation email. Counts cover the last 30 days."""
    if state is not None and state not in INVITE_STATES:
        raise ValidationFailed("unknown state", code="bad_state")
    state_sql = ("CASE WHEN i.accepted_at IS NOT NULL THEN 'accepted' WHEN i.revoked_at IS NOT NULL THEN 'withdrawn' "
                 "WHEN i.expires_at IS NOT NULL AND i.expires_at <= now() THEN 'expired' ELSE 'waiting' END")
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn,
            f"SELECT * FROM (SELECT i.id, i.work_email::text AS work_email, i.role, i.title, i.sent_count, i.last_sent_at, "
            f"i.expires_at, i.accepted_at, i.revoked_at, i.created_at, {state_sql} AS state, "
            "a.display_name AS company, a.handle AS company_handle, "
            "coalesce(nullif(pa.display_name, ''), iu.email::text) AS invited_by, "
            "(SELECT l.status FROM notify.email_log l WHERE l.to_email = i.work_email AND l.kind = 'team_invite' "
            " ORDER BY l.created_at DESC LIMIT 1) AS email_status, "
            "(SELECT l.error FROM notify.email_log l WHERE l.to_email = i.work_email AND l.kind = 'team_invite' "
            " ORDER BY l.created_at DESC LIMIT 1) AS email_error "
            "FROM identity.organization_invites i "
            "LEFT JOIN identity.accounts a ON a.organization_id = i.organization_id AND a.kind = 'organization' "
            "LEFT JOIN identity.users iu ON iu.id = i.invited_by "
            "LEFT JOIN identity.accounts pa ON pa.user_id = i.invited_by AND pa.kind = 'individual') x "
            "WHERE (CAST(:s AS text) IS NULL OR x.state = CAST(:s AS text)) "
            "AND (CAST(:q AS text) IS NULL OR x.work_email ILIKE '%' || :q || '%' OR coalesce(x.company, '') ILIKE '%' || :q || '%') "
            "ORDER BY x.created_at DESC LIMIT :lim",
            {"s": state, "q": (q or "").strip() or None, "lim": max(1, min(limit, 500))})
        totals = await db.fetch_all(
            conn, f"SELECT {state_sql} AS state, count(*) AS n FROM identity.organization_invites i "
                  "WHERE i.created_at > now() - interval '30 days' GROUP BY 1")
    return {"items": [dict(r) for r in rows], "last_30_days": {s: 0 for s in INVITE_STATES} | {r["state"]: int(r["n"]) for r in totals}}


# --- the invitee's side: invitations to an address they already proved, accepted from inside VENDII -------------

INVITE_NOTICE_LINK = "/account/team-invites"


async def notify_invitee(conn: AsyncConnection, email: str, company: str) -> None:
    """If the invited work address already belongs to a VENDII account that proved it, the invitation also shows in
    that person's notifications, where they can accept it without the email link."""
    from vendii.modules.notify.service import notify

    acc = await db.fetch_val(
        conn, "SELECT a.id FROM identity.users u JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
              "WHERE u.email = :e AND u.email_verified_at IS NOT NULL AND u.status = 'active' LIMIT 1", {"e": email})
    if acc:
        await notify(conn, account_id=acc, kind="team_invite", title_key="notify.team_invite",
                     params={"company": company}, link=INVITE_NOTICE_LINK, dedupe_window_s=3600)


async def notify_pending_invites(conn: AsyncConnection, user_id: Any) -> int:
    """After someone proves their email: a notification for each open invitation waiting for that address."""
    rows = await db.fetch_all(
        conn, "SELECT a.display_name AS company FROM identity.users u JOIN identity.organization_invites i "
              "ON i.work_email = u.email JOIN identity.accounts a ON a.organization_id = i.organization_id "
              "AND a.kind = 'organization' WHERE u.id = :u AND u.email_verified_at IS NOT NULL AND i.accepted_at IS NULL "
              "AND i.revoked_at IS NULL AND (i.expires_at IS NULL OR i.expires_at > now())", {"u": user_id})
    email = await db.fetch_val(conn, "SELECT email::text FROM identity.users WHERE id = :u", {"u": user_id})
    for r in rows:
        await notify_invitee(conn, email, r["company"])
    return len(rows)


async def my_invites(ctx: RequestContext) -> list[dict[str, Any]]:
    """Open invitations addressed to the signed-in person's own proved email."""
    uid = ctx.actor.require_user()
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn,
            "SELECT i.id, i.role, i.title, i.expires_at, i.created_at, a.id AS account_id, a.display_name AS company, "
            "a.handle, (SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.avatar_media_id "
            "AND v.variant = 'square_96') AS logo, coalesce(nullif(pa.display_name, ''), '') AS invited_by_name, "
            "i.work_email::text AS work_email "
            "FROM identity.users u JOIN identity.organization_invites i ON i.work_email = u.email "
            "JOIN identity.accounts a ON a.organization_id = i.organization_id AND a.kind = 'organization' "
            "LEFT JOIN identity.accounts pa ON pa.user_id = i.invited_by AND pa.kind = 'individual' "
            "WHERE u.id = :u AND u.email_verified_at IS NOT NULL AND i.accepted_at IS NULL AND i.revoked_at IS NULL "
            "AND (i.expires_at IS NULL OR i.expires_at > now()) ORDER BY i.created_at DESC", {"u": uid})
    return [dict(r) for r in rows]


async def accept_my_invite(ctx: RequestContext, invite_id: uuid.UUID) -> dict[str, Any]:
    """Accept from inside VENDII. Owning the account whose proved email is the invited work address is the proof,
    the same thing the email link proves."""
    uid = ctx.actor.require_user()
    async with db.transaction(ctx) as conn:
        inv = await db.fetch_one(
            conn,
            "SELECT i.*, i.work_email::text AS work_email, a.id AS account_id, a.display_name AS company "
            "FROM identity.organization_invites i JOIN identity.accounts a ON a.organization_id = i.organization_id "
            "AND a.kind = 'organization' JOIN identity.users u ON u.id = :u AND u.email = i.work_email "
            "AND u.email_verified_at IS NOT NULL WHERE i.id = :i FOR UPDATE OF i", {"i": invite_id, "u": uid})
        if inv is None:
            raise NotFound("invitation not found", code="invite_not_found")
        inv = dict(inv)
        state = _invite_state(inv)
        if state != "open":
            raise ValidationFailed({"accepted": "this invitation was already used", "revoked": "this invitation was withdrawn",
                                    "expired": "this invitation has expired; ask for a new one"}[state],
                                   code=f"invite_{state}")
        await _join(conn, ctx, inv, uid)
    return {"account_id": inv["account_id"], "company": inv["company"], "role": inv["role"]}
