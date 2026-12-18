"""Profiles: one public page per account, photos for people, logos and covers for businesses.

* `cards()` is the batch helper every other module uses to show "who is this" (listing detail, chat,
  deal, review) so the avatar/logo/badges look the same everywhere.
* Phone numbers are never part of a profile payload; they are revealed one at a time, signed in,
  rate limited and logged — scrapers get nothing from the HTML or the JSON.
"""

from __future__ import annotations

import base64
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.outbox import audit, emit
from vendii.modules.profiles import schemas as s

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

    from vendii.config import Settings

MANAGER_ROLES = {"owner", "admin", "manager"}
RESERVED_HANDLES = {"admin", "api", "app", "help", "support", "vendii", "login", "account", "settings", "search",
                    "sell", "pros", "about", "terms", "privacy", "u", "l", "me", "inbox", "staff", "owner"}

# --- pure helpers (unit-tested) ---------------------------------------------------------------------------


def _url(public_base: str, keys: dict[str, str], k: str) -> str | None:
    return f"{public_base.rstrip('/')}/{keys[k]}" if keys.get(k) else None


def image_set(public_base: str, keys: dict[str, str]) -> s.Images:
    def url(k: str) -> str | None:
        return _url(public_base, keys, k)
    return s.Images(small=url("square_96"), medium=url("square_256"), large=url("square_512"))


def cover_set(public_base: str, keys: dict[str, str]) -> s.Cover:
    def url(k: str) -> str | None:
        return _url(public_base, keys, k)
    return s.Cover(medium=url("cover_960"), large=url("cover_1920"))


def open_now(hours: dict[str, list[list[str]]], now_local: datetime) -> bool | None:
    """None when the business has not published hours."""
    if not hours:
        return None
    day = s.DAYS[now_local.weekday()]
    hhmm = now_local.strftime("%H:%M")
    return any(start <= hhmm < end for start, end in hours.get(day, []))


def completeness(f: dict[str, Any]) -> s.Completeness:
    """What a profile still needs before buyers trust it. Weights favour what buyers look at first."""
    business = f["seller_type"] in s.BUSINESS_TYPES
    checks: list[tuple[str, int, bool]] = [
        ("add_logo" if business else "add_photo", 25, bool(f.get("avatar_media_id"))),
        ("verify_phone", 20, bool(f.get("phone_verified"))),
        ("verify_email", 10, bool(f.get("email_verified"))),
        ("add_bio", 10, bool(f.get("bio")) and len(f["bio"]) >= 40),
        ("choose_handle", 5, bool(f.get("handle"))),
        ("add_languages", 5, bool(f.get("languages"))),
    ]
    if business:
        checks += [("add_cover", 5, bool(f.get("cover_media_id"))),
                   ("add_address", 10, bool(f.get("public_address"))),
                   ("add_opening_hours", 5, bool(f.get("opening_hours"))),
                   ("verify_business", 5, bool(f.get("business_verified")))]
    elif f["seller_type"] == "broker":
        checks += [("add_license", 15, bool(f.get("license_number"))),
                   ("add_specialties", 5, bool(f.get("specialties")))]
    total = sum(w for _, w, _ in checks)
    got = sum(w for _, w, ok in checks if ok)
    return s.Completeness(percent=round(100 * got / total), missing=[k for k, _, ok in checks if not ok])


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()))
    except Exception as exc:
        raise ValidationFailed("bad cursor", code="bad_cursor") from exc


# --- queries ------------------------------------------------------------------------------------------------

PROFILE_SQL = """
SELECT a.id, a.kind, a.handle, a.display_name, a.seller_type, a.tagline, a.bio, a.languages, a.country_code,
       a.created_at, a.public_address, a.public_point_lat, a.public_point_lng, a.opening_hours, a.social_links,
       a.show_phone, a.is_public, a.status, a.avatar_media_id, a.cover_media_id,
       o.id AS org_id, o.kind AS org_kind, o.legal_name, o.trade_name, o.founded_year, o.employees_range, o.website,
       o.about, o.verified_at AS org_verified_at, o.logo_media_id, o.industry,
       CASE WHEN o.domain_verified_at IS NOT NULL THEN o.email_domain END AS verified_domain,
       (SELECT count(*) FROM identity.follows fl WHERE fl.account_id = a.id) AS followers,
       c.timezone AS country_tz,
       loc.name_i18n AS city_name,
       t.score AS trust_score, coalesce(t.badges, '{}') AS badges, t.completed_deals, t.response_rate,
       t.median_response_minutes,
       bp.license_number, bp.license_authority, bp.license_status, bp.license_expires_at, bp.specialties,
       (SELECT sum(review_count) FROM reputation.summaries r WHERE r.account_id = a.id) AS review_count,
       (SELECT round(avg(avg_overall), 2) FROM reputation.summaries r WHERE r.account_id = a.id
         AND r.review_count > 0) AS rating,
       (SELECT count(*) FROM listing.listings l WHERE l.account_id = a.id AND l.status = 'active'
         AND l.deleted_at IS NULL) AS active_listings,
       (SELECT count(*) FROM identity.organization_members m WHERE m.organization_id = o.id
         AND m.removed_at IS NULL) AS team_size,
       EXISTS (SELECT 1 FROM identity.contact_channels cc WHERE cc.account_id = a.id AND cc.kind = 'whatsapp'
         AND cc.verified_at IS NOT NULL) AS has_whatsapp,
       EXISTS (SELECT 1 FROM identity.contact_channels cc WHERE cc.account_id = a.id AND cc.kind = 'phone'
         AND cc.verified_at IS NOT NULL) OR EXISTS (SELECT 1 FROM identity.users u WHERE u.id = a.user_id
         AND u.phone_verified_at IS NOT NULL) AS has_phone
  FROM identity.accounts a
  LEFT JOIN identity.organizations o ON o.id = a.organization_id
  LEFT JOIN geo.countries c ON c.code = a.country_code
  LEFT JOIN geo.locations loc ON loc.id = a.home_location_id
  LEFT JOIN trust.scores t ON t.account_id = a.id
  LEFT JOIN identity.broker_profiles bp ON bp.account_id = a.id
"""

# What the page's tabs count: live listings by sector, the same set the listing and job tabs show.
LISTING_COUNTS_SQL = (
    "SELECT d.sector_key, count(*) AS n FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id "
    "WHERE l.account_id = :a GROUP BY d.sector_key")

VARIANTS_SQL = ("SELECT asset_id, variant, storage_key FROM media.variants WHERE asset_id = ANY(:ids) "
                "AND variant IN ('square_96','square_256','square_512','cover_960','cover_1920')")


async def _variants(conn: AsyncConnection, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, str]]:
    out: dict[uuid.UUID, dict[str, str]] = {}
    ids = [i for i in ids if i]
    if ids:
        for r in await db.fetch_all(conn, VARIANTS_SQL, {"ids": ids}):
            out.setdefault(r["asset_id"], {})[r["variant"]] = r["storage_key"]
    return out


async def picture_urls(conn: AsyncConnection, ids: list[Any]) -> dict[str, str | None]:
    """Small square photo or logo URL per media id, for lists (inbox, participants)."""
    from vendii.config import get_settings

    v = await _variants(conn, [uuid.UUID(str(i)) for i in ids if i])
    base = get_settings().s3_public_url
    return {str(k): _url(base, keys, "square_96") or _url(base, keys, "square_256") for k, keys in v.items()}


def _picture_id(r: dict[str, Any]) -> uuid.UUID | None:
    return r.get("logo_media_id") or r.get("avatar_media_id")


def _name(r: dict[str, Any]) -> str:
    return str(r.get("trade_name") or r["display_name"])


def _verified(r: dict[str, Any]) -> bool:
    return bool(r.get("org_verified_at")) or "id_verified" in (r.get("badges") or []) \
        or "business_verified" in (r.get("badges") or [])


def _locale_name(i18n: dict[str, str] | None, locale: str) -> str | None:
    if not i18n:
        return None
    return i18n.get(locale) or i18n.get("en") or next(iter(i18n.values()), None)


def _to_profile(settings: Settings, r: dict[str, Any], v: dict[uuid.UUID, dict[str, str]], locale: str) -> s.Profile:
    tz = ZoneInfo(r.get("country_tz") or "Europe/Tirane")
    lic = None
    if r["seller_type"] == "broker" or r.get("license_number"):
        lic = s.License(number=r.get("license_number"), authority=r.get("license_authority"),
                        status=r.get("license_status") or "unverified",
                        expires_at=str(r["license_expires_at"]) if r.get("license_expires_at") else None)
    org = None
    if r.get("org_id"):
        org = {"legal_name": r["legal_name"], "trade_name": r.get("trade_name"), "kind": r["org_kind"],
               "founded_year": r.get("founded_year"), "employees_range": r.get("employees_range"),
               "website": r.get("website"), "team_size": int(r.get("team_size") or 0),
               "industry": r.get("industry"), "verified_domain": r.get("verified_domain")}
    social = dict(r.get("social_links") or {})
    if r.get("website") and "website" not in social:
        social["website"] = r["website"]
    return s.Profile(
        id=r["id"], handle=r.get("handle"), name=_name(r), kind=r["kind"], seller_type=r["seller_type"],
        avatar=image_set(settings.s3_public_url, v.get(_picture_id(r), {})),   # type: ignore[arg-type]
        trust_score=r.get("trust_score"), badges=list(r.get("badges") or []), verified=_verified(r),
        tagline=r.get("tagline"), bio=r.get("bio") or r.get("about"),
        cover=cover_set(settings.s3_public_url, v.get(r.get("cover_media_id"), {})),  # type: ignore[arg-type]
        languages=list(r.get("languages") or []), city=_locale_name(r.get("city_name"), locale),
        public_address=r.get("public_address"),
        map={"lat": float(r["public_point_lat"]), "lng": float(r["public_point_lng"])}
        if r.get("public_point_lat") is not None and r.get("public_point_lng") is not None else None,
        opening_hours=r.get("opening_hours") or {}, open_now=open_now(r.get("opening_hours") or {}, datetime.now(tz)),
        social_links=social,
        contact={"chat": True, "phone": bool(r["show_phone"] and r["has_phone"]),
                 "whatsapp": bool(r["show_phone"] and r["has_whatsapp"])},
        license=lic, organization=org,
        stats=s.Stats(active_listings=int(r.get("active_listings") or 0), completed_deals=int(r.get("completed_deals") or 0),
                      review_count=int(r.get("review_count") or 0),
                      rating=float(r["rating"]) if r.get("rating") is not None else None,
                      response_rate=float(r["response_rate"]) if r.get("response_rate") is not None else None,
                      median_response_minutes=r.get("median_response_minutes"), member_since=r["created_at"]),
        specialties=list(r.get("specialties") or []),
        followers=int(r.get("followers") or 0),
    )


async def cards(conn: AsyncConnection, settings: Settings, account_ids: list[uuid.UUID]) -> dict[uuid.UUID, s.ProfileCard]:
    """Small "who is this" blocks for many accounts in two queries."""
    if not account_ids:
        return {}
    rows = await db.fetch_all(
        conn, "SELECT a.id, a.handle, a.display_name, a.kind, a.seller_type, a.avatar_media_id, o.logo_media_id, "
              "o.trade_name, o.verified_at AS org_verified_at, t.score AS trust_score, coalesce(t.badges, '{}') AS badges "
              "FROM identity.accounts a LEFT JOIN identity.organizations o ON o.id = a.organization_id "
              "LEFT JOIN trust.scores t ON t.account_id = a.id WHERE a.id = ANY(:ids)", {"ids": list(set(account_ids))})
    v = await _variants(conn, [_picture_id(r) for r in rows])  # type: ignore[misc]
    return {r["id"]: s.ProfileCard(
        id=r["id"], handle=r["handle"], name=_name(r), kind=r["kind"], seller_type=r["seller_type"],
        avatar=image_set(settings.s3_public_url, v.get(_picture_id(r), {})),  # type: ignore[arg-type]
        trust_score=r["trust_score"], badges=list(r["badges"]), verified=_verified(r)) for r in rows}


async def get_profile(settings: Settings, ctx: RequestContext, handle_or_id: str) -> s.Profile:
    try:
        key, where = uuid.UUID(handle_or_id), "a.id = :k"
    except ValueError:
        key, where = handle_or_id.lower(), "a.handle = :k"  # type: ignore[assignment]
    async with db.transaction(ctx) as conn:
        r = await db.fetch_one(conn, PROFILE_SQL + f" WHERE {where}", {"k": key})
        own = r is not None and r["id"] == ctx.actor.account_id
        if r is None or r["status"] == "closed" or (not r["is_public"] and not own and not ctx.actor.is_staff):
            raise NotFound("profile not found")
        v = await _variants(conn, [_picture_id(r), r.get("cover_media_id")])  # type: ignore[list-item]
        hint = await phone_hint(conn, r["id"])
        counts = {c["sector_key"]: int(c["n"]) for c in await db.fetch_all(conn, LISTING_COUNTS_SQL, {"a": r["id"]})}
    return _to_profile(settings, r, v, ctx.actor.locale).model_copy(update={"phone_hint": hint, "listing_counts": counts})


async def profile_listings(ctx: RequestContext, handle_or_id: str, *, sector: str | None, cursor: str | None,
                           limit: int, agent: uuid.UUID | None = None,
                           exclude_sector: str | None = None) -> dict[str, Any]:
    off = _offset(cursor)
    async with db.transaction(ctx) as conn:
        account_id = await db.fetch_val(
            conn, "SELECT id FROM identity.accounts WHERE (handle = :h OR id::text = :h) AND status <> 'closed'",
            {"h": handle_or_id.lower()})
        if account_id is None:
            raise NotFound("profile not found")
        rows = await db.fetch_all(
            conn, "SELECT d.card FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id "
                  "WHERE l.account_id = :a AND (CAST(:sec AS text) IS NULL OR d.sector_key = :sec) "
                  "AND (CAST(:nsec AS text) IS NULL OR d.sector_key <> :nsec) "
                  # An agent's listings, only for someone who chose to appear on the agency's page.
                  "AND (CAST(:ag AS uuid) IS NULL OR (coalesce(l.agent_user_id, l.created_by_user_id) = CAST(:ag AS uuid) "
                  "     AND EXISTS (SELECT 1 FROM identity.accounts oa JOIN identity.organization_members m "
                  "                 ON m.organization_id = oa.organization_id WHERE oa.id = l.account_id "
                  "                 AND m.user_id = CAST(:ag AS uuid) AND m.removed_at IS NULL AND m.show_on_profile))) "
                  "ORDER BY d.promotion_level DESC, d.published_at DESC NULLS LAST LIMIT :lim OFFSET :off",
            {"a": account_id, "sec": sector, "nsec": exclude_sector, "ag": agent, "lim": limit + 1, "off": off})
    items = [r["card"] for r in rows[:limit]]
    return {"items": items, "next_cursor": _cursor(off + limit) if len(rows) > limit else None}


JOB_LABEL_KEYS = ("employment_type", "work_mode", "experience_level", "work_authorization")
JOB_OPTIONS_SQL = """
SELECT d.key, o.value_key, o.label_i18n
  FROM catalog.attribute_options o JOIN catalog.attribute_definitions d ON d.id = o.attribute_id
 WHERE d.key = ANY(:keys) AND o.parent_option_id IS NULL
"""


def _as_list(v: Any) -> list[str]:
    if v is None or v == "":
        return []
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]


def job_row(card: dict[str, Any], labels: dict[tuple[str, str], dict[str, str]], locale: str) -> s.JobRow:
    """A search card of a job post, turned into the line the Jobs tab shows."""
    attrs = card.get("attributes") or {}

    def label(key: str, value: str) -> str:
        return _locale_name(labels.get((key, value)), locale) or value.replace("_", " ")

    price = card.get("price") or {}
    auth = _as_list(attrs.get("work_authorization"))
    level = _as_list(attrs.get("experience_level"))
    return s.JobRow(
        id=card["id"], code=card["code"], title=card["title"], category=card.get("category_name"),
        location=(card.get("location") or {}).get("name"), published_at=card.get("published_at"),
        salary={"amount": price["amount"], "currency": price.get("currency"), "period": price.get("period")}
        if price.get("amount") is not None else None,
        employment_type=[label("employment_type", v) for v in _as_list(attrs.get("employment_type"))],
        work_mode=[label("work_mode", v) for v in _as_list(attrs.get("work_mode"))],
        experience_level=label("experience_level", level[0]) if level else None,
        visa_sponsorship="visa_sponsorship" in auth, work_permit_support="work_permit_support" in auth,
        promoted=bool(card.get("promotion_level")))


async def profile_jobs(ctx: RequestContext, handle_or_id: str, *, cursor: str | None, limit: int) -> s.JobsPage:
    """A company's open positions for its Jobs tab: newest first, promoted ones on top."""
    off = _offset(cursor)
    async with db.transaction(ctx) as conn:
        account_id = await db.fetch_val(
            conn, "SELECT id FROM identity.accounts WHERE (handle = :h OR id::text = :h) AND status <> 'closed'",
            {"h": handle_or_id.lower()})
        if account_id is None:
            raise NotFound("profile not found")
        rows = await db.fetch_all(
            conn, "SELECT d.card FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id "
                  "WHERE l.account_id = :a AND d.sector_key = 'jobs' "
                  "ORDER BY d.promotion_level DESC, d.published_at DESC NULLS LAST LIMIT :lim OFFSET :off",
            {"a": account_id, "lim": limit + 1, "off": off})
        labels = {(r["key"], r["value_key"]): r["label_i18n"]
                  for r in await db.fetch_all(conn, JOB_OPTIONS_SQL, {"keys": list(JOB_LABEL_KEYS)})} if rows else {}
    return s.JobsPage(items=[job_row(r["card"], labels, ctx.actor.locale) for r in rows[:limit]],
                      next_cursor=_cursor(off + limit) if len(rows) > limit else None)


async def directory(settings: Settings, ctx: RequestContext, *, seller_type: str | None, location_id: uuid.UUID | None,
                    q: str | None, verified_only: bool, cursor: str | None, limit: int) -> s.DirectoryPage:
    """Brokers, agencies, dealerships, stores of the current country — trusted and active first."""
    off = _offset(cursor)
    async with db.transaction(ctx) as conn:
        rows = await db.fetch_all(
            conn, PROFILE_SQL + """
             WHERE a.country_code = :cc AND a.status = 'active' AND a.is_public AND a.seller_type <> 'private'
               AND (CAST(:st AS text) IS NULL OR a.seller_type = :st)
               AND (CAST(:loc AS uuid) IS NULL OR EXISTS (
                     SELECT 1 FROM geo.locations want JOIN geo.locations home ON home.id = a.home_location_id
                      WHERE want.id = :loc AND home.path <@ want.path)
                    OR :loc = ANY(coalesce(bp.areas_covered, '{}')))
               AND (CAST(:q AS text) IS NULL OR a.display_name ILIKE '%' || :q || '%' OR o.trade_name ILIKE '%' || :q || '%')
               AND (NOT :vo OR o.verified_at IS NOT NULL OR bp.license_status IN ('verified_manual','verified_registry'))
             ORDER BY (SELECT count(*) FROM listing.listings l WHERE l.account_id = a.id AND l.status = 'active') > 0 DESC,
                      t.score DESC NULLS LAST, a.created_at
             LIMIT :lim OFFSET :off""",
            {"cc": ctx.country, "st": seller_type, "loc": location_id, "q": (q or "").strip() or None,
             "vo": verified_only, "lim": limit + 1, "off": off})
        v = await _variants(conn, [i for r in rows for i in (_picture_id(r), r.get("cover_media_id")) if i])
    return s.DirectoryPage(items=[_to_profile(settings, r, v, ctx.actor.locale) for r in rows[:limit]],
                           next_cursor=_cursor(off + limit) if len(rows) > limit else None)


def mask_phone(e164: str) -> str:
    """'+355691234567' → '+35569 ••• ••67': enough to recognise the operator, not enough to call."""
    digits = e164.lstrip("+")
    if len(digits) < 8:
        return "+" + "•" * len(digits)
    head, tail = digits[: len(digits) - 7], digits[-2:]
    return f"+{head} ••• ••{tail}"


async def _number(conn: AsyncConnection, account_id: uuid.UUID, user_id: uuid.UUID | None, channel: str) -> str | None:
    value = await db.fetch_val(
        conn, "SELECT value FROM identity.contact_channels WHERE account_id = :a AND kind = :k AND verified_at IS NOT NULL "
              "ORDER BY created_at LIMIT 1", {"a": account_id, "k": channel})
    if value is None and user_id:
        value = await db.fetch_val(conn, "SELECT phone_e164 FROM identity.users WHERE id = :u AND phone_verified_at "
                                         "IS NOT NULL", {"u": user_id})
    return str(value) if value else None


async def phone_hint(conn: AsyncConnection, account_id: uuid.UUID) -> str | None:
    """Masked number shown to everyone; the full one needs a signed-in visitor (see reveal_phone)."""
    r = await db.fetch_one(conn, "SELECT id, show_phone, user_id FROM identity.accounts WHERE id = :a", {"a": account_id})
    if r is None or not r["show_phone"]:
        return None
    value = await _number(conn, r["id"], r["user_id"], "phone") or await _number(conn, r["id"], r["user_id"], "whatsapp")
    return mask_phone(value) if value else None


async def reveal_phone(ctx: RequestContext, handle_or_id: str, channel: str) -> dict[str, str]:
    from vendii.core.redis import rate_limit

    await rate_limit(f"phone-reveal:{ctx.actor.user_id}", limit=30, window_s=86_400)
    async with db.transaction(ctx) as conn:
        r = await db.fetch_one(
            conn, "SELECT a.id, a.show_phone, a.user_id FROM identity.accounts a WHERE (a.handle = :h OR a.id::text = :h) "
                  "AND a.status = 'active'", {"h": handle_or_id.lower()})
        if r is None or not r["show_phone"]:
            raise NotFound("this seller prefers chat")
        value = await _number(conn, r["id"], r["user_id"], channel)
        if value is None:
            raise NotFound("no verified number")
        await emit(conn, ctx, event_type="profile.phone_revealed", aggregate_type="account", aggregate_id=r["id"],
                   payload={"channel": channel})
    return {"channel": channel, "value": value,
            "link": f"https://wa.me/{value.lstrip('+')}" if channel == "whatsapp" else f"tel:{value}"}


# --- editing your own profile -------------------------------------------------------------------------------

async def _managed_account(conn: AsyncConnection, ctx: RequestContext) -> dict[str, Any]:
    account_id = ctx.actor.require_account()
    a = await db.fetch_one(conn, "SELECT a.*, o.kind AS org_kind, o.trade_name AS org_trade_name, o.verified_at AS org_verified_at, "
                                 "o.domain_verified_at AS org_domain_verified_at, o.email_domain AS org_email_domain "
                                 "FROM identity.accounts a LEFT JOIN identity.organizations o "
                                 "ON o.id = a.organization_id WHERE a.id = :a FOR UPDATE OF a", {"a": account_id})
    if a is None:
        raise NotFound("account not found")
    if a["kind"] == "organization":
        role = await db.fetch_val(conn, "SELECT role FROM identity.organization_members WHERE organization_id = :o "
                                        "AND user_id = :u AND removed_at IS NULL", {"o": a["organization_id"],
                                                                                   "u": ctx.actor.user_id})
        if role not in MANAGER_ROLES:
            raise Forbidden("only owners, admins and managers can edit the business profile")
    elif a["user_id"] != ctx.actor.user_id:
        raise Forbidden("not your profile")
    return a


async def _check_asset(conn: AsyncConnection, asset_id: uuid.UUID, account_id: uuid.UUID, purposes: set[str]) -> None:
    a = await db.fetch_one(conn, "SELECT owner_account_id, purpose, status, kind FROM media.assets WHERE id = :id",
                           {"id": asset_id})
    if a is None or a["owner_account_id"] != account_id:
        raise ValidationFailed("upload the image first", code="bad_media")
    if a["kind"] != "image" or a["purpose"] not in purposes:
        raise ValidationFailed(f"upload this image with purpose {' or '.join(sorted(purposes))}", code="bad_media_purpose")
    if a["status"] not in {"processing", "ready"}:
        raise ValidationFailed("this image was rejected — try another one", code="media_rejected")


async def my_profile(settings: Settings, ctx: RequestContext) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        a = await _managed_account(conn, ctx)
        r = await db.fetch_one(conn, PROFILE_SQL + " WHERE a.id = :a", {"a": a["id"]})
        assert r is not None
        u = await db.fetch_one(conn, "SELECT phone_verified_at IS NOT NULL AS pv, email_verified_at IS NOT NULL AS ev "
                                     "FROM identity.users WHERE id = :u", {"u": ctx.actor.user_id})
        v = await _variants(conn, [_picture_id(r), r.get("cover_media_id")])  # type: ignore[list-item]
    profile = _to_profile(settings, r, v, ctx.actor.locale)
    facts = {**r, "avatar_media_id": _picture_id(r), "phone_verified": u and u["pv"], "email_verified": u and u["ev"],
             "business_verified": bool(r.get("org_verified_at"))}
    return {"profile": profile, "completeness": completeness(facts), "show_phone": r["show_phone"],
            "is_public": r["is_public"]}


async def update_my_profile(settings: Settings, ctx: RequestContext, body: s.ProfilePatch) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    async with db.transaction(ctx) as conn:
        a = await _managed_account(conn, ctx)
        is_org = a["kind"] == "organization"
        sets: dict[str, Any] = {}

        if "handle" in patch and patch["handle"] != a["handle"]:
            h = patch["handle"]
            if h in RESERVED_HANDLES:
                raise ValidationFailed("this name is reserved", code="handle_reserved")
            if await db.fetch_val(conn, "SELECT 1 FROM identity.accounts WHERE handle = :h AND id <> :a", {"h": h, "a": a["id"]}):
                raise Conflict("this name is taken", code="handle_taken")
            sets["handle"] = h
        for f in ("display_name", "tagline", "bio", "public_address", "show_phone", "is_public", "home_location_id"):
            if f in patch:
                sets[f] = patch[f]
        if "languages" in patch:
            sets["languages"] = patch["languages"] or []
        if "public_lat" in patch or "public_lng" in patch:
            if (patch.get("public_lat") is None) != (patch.get("public_lng") is None):
                raise ValidationFailed("send both latitude and longitude", code="bad_point")
            sets["public_point_lat"], sets["public_point_lng"] = patch.get("public_lat"), patch.get("public_lng")
        if "opening_hours" in patch:
            sets["opening_hours"] = db.jsonb(patch["opening_hours"] or {})
        if "social_links" in patch:
            sets["social_links"] = db.jsonb({k: str(v) for k, v in (patch["social_links"] or {}).items()})
        if patch.get("remove_cover"):
            sets["cover_media_id"] = None
        elif patch.get("cover_media_id"):
            await _check_asset(conn, patch["cover_media_id"], a["id"], {"cover"})
            sets["cover_media_id"] = patch["cover_media_id"]

        picture: Any = ... if not (patch.get("remove_avatar") or patch.get("avatar_media_id")) else None
        if patch.get("avatar_media_id"):
            await _check_asset(conn, patch["avatar_media_id"], a["id"], {"logo", "avatar"} if is_org else {"avatar"})
            picture = patch["avatar_media_id"]
        if picture is not ...:
            if is_org:
                await db.execute(conn, "UPDATE identity.organizations SET logo_media_id = :m WHERE id = :o",
                                 {"m": picture, "o": a["organization_id"]})
            else:
                sets["avatar_media_id"] = picture

        if "seller_type" in patch:
            if is_org:
                raise ValidationFailed("a business's type follows what kind of business it is", code="seller_type_fixed")
            sets["seller_type"] = patch["seller_type"]
        becomes_broker = (patch.get("seller_type") or a["seller_type"]) == "broker"
        if becomes_broker and any(k in patch for k in ("license_number", "license_authority", "specialties", "seller_type")):
            cur = await db.fetch_one(conn, "SELECT license_number, license_status FROM identity.broker_profiles "
                                           "WHERE account_id = :a", {"a": a["id"]})
            new_number = patch.get("license_number", cur and cur["license_number"])
            status = "pending" if new_number and (cur is None or cur["license_number"] != new_number) \
                else (cur["license_status"] if cur else "unverified")
            await db.execute(
                conn, "INSERT INTO identity.broker_profiles (account_id, broker_type, license_number, license_authority, "
                      "license_country, license_status, specialties) VALUES (:a, 'individual_broker', :n, :auth, :cc, :st, "
                      "coalesce(CAST(:sp AS text[]), '{}')) ON CONFLICT (account_id) DO UPDATE SET "
                      "license_number = EXCLUDED.license_number, license_authority = coalesce(EXCLUDED.license_authority, "
                      "identity.broker_profiles.license_authority), license_status = EXCLUDED.license_status, "
                      "specialties = coalesce(CAST(:sp AS text[]), identity.broker_profiles.specialties)",
                {"a": a["id"], "n": new_number, "auth": patch.get("license_authority"), "cc": a["country_code"],
                 "st": status, "sp": patch.get("specialties")})
            if status == "pending":
                await emit(conn, ctx, event_type="identity.broker_license_submitted", aggregate_type="account",
                           aggregate_id=a["id"], payload={"license_number": new_number})

        if is_org:
            org_sets: dict[str, Any] = {k: (str(patch[k]) if k == "website" and patch[k] else patch[k])
                        for k in ("trade_name", "website", "founded_year", "employees_range") if k in patch}
            if "bio" in patch:
                org_sets["about"] = patch["bio"]
            if org_sets:
                cols = ", ".join(f"{k} = :{k}" for k in org_sets)
                await db.execute(conn, f"UPDATE identity.organizations SET {cols} WHERE id = :oid",
                                 {**org_sets, "oid": a["organization_id"]})
            # A website on another domain voids an earlier domain check, the same as on the business settings page.
            if "website" in org_sets and a["org_domain_verified_at"] is not None:
                from vendii.modules.identity.business import domain_matches, website_domain

                if not domain_matches(a["org_email_domain"] or "", website_domain(org_sets["website"])):
                    await db.execute(conn, "UPDATE identity.organizations SET domain_verified_at = NULL WHERE id = :o",
                                     {"o": a["organization_id"]})
            # Staff verified the business under its name: a new public name needs a new check, the same rule as
            # the business settings page, or the verified badge would follow the business to any name it picks.
            renamed = [k for k, old in (("trade_name", a["org_trade_name"]), ("display_name", a["display_name"]))
                       if k in patch and (patch[k] or "").strip() != (old or "").strip()]
            if renamed and a["org_verified_at"] is not None:
                await db.execute(conn, "UPDATE identity.organizations SET verified_at = NULL WHERE id = :o",
                                 {"o": a["organization_id"]})
                await audit(conn, ctx, action="organization.verification_reset", target_type="organization",
                            target_id=a["organization_id"], after={"changed": renamed})
        if sets:
            cols = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k in {"opening_hours", "social_links"} else f"{k} = :{k}"
                             for k in sets)
            await db.execute(conn, f"UPDATE identity.accounts SET {cols} WHERE id = :aid", {**sets, "aid": a["id"]})
        await audit(conn, ctx, action="profile.update", target_type="account", target_id=a["id"],
                    after={k: v for k, v in body.model_dump(mode="json", exclude_unset=True).items() if k != "license_number"})
        await emit(conn, ctx, event_type="identity.profile_updated", aggregate_type="account", aggregate_id=a["id"])
    return await my_profile(settings, ctx)
