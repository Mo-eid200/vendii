"""Verified listings (real estate and vehicles).

The owner of a property or vehicle listing, or the broker who manages it, asks for a check: either sends proof (the
ownership papers, a power of attorney, a recent utility bill in their name; for a vehicle its registration and
ownership papers) or asks for a visit. Staff look at the proof or
visit, then approve or reject with a reason. An approved listing shows a "Verified" badge on its page and its search
card, and buyers can filter on it. The badge lasts a set time (admin setting) and falls away on its own when what was
checked changes: where it is, what kind it is, its size (a property) or its identity (a vehicle's VIN, make, model and
year), or who offers it (a database trigger does that).

The proof stays private: the files are uploaded with purpose 'verification', only their uploader can open them, and
staff get short-lived links that are written to the audit log each time. Checking is free; whether to charge for it
is a business decision for later, not built here.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int

Method = Literal["documents", "visit"]
MAX_DOCS = 5
MAX_REJECTIONS = 3            # rejected requests per listing in REJECTION_WINDOW before it has to wait
REJECTION_WINDOW = timedelta(days=30)
REQUESTABLE = ("draft", "pending_review", "active", "paused", "reserved", "under_offer")
DOC_URL_TTL_S = 300
VERIFIABLE = ("real_estate", "vehicles")   # sectors whose listings can carry the "Verified" badge

LISTING_SQL = """
SELECT l.id, l.public_code, l.title, l.account_id, l.managed_by_account_id, l.status, l.sector_key, l.country_code
  FROM listing.listings l WHERE l.id = :id AND l.deleted_at IS NULL
"""

ROW_SQL = """
SELECT v.id, v.listing_id, v.method, v.status, v.document_asset_ids, v.note, v.reason, v.decided_at, v.expires_at,
       v.expired_reason, v.created_at
  FROM listing.verifications v
"""


def public(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {"id": row["id"], "method": row["method"], "status": row["status"], "note": row["note"],
            "reason": row["reason"], "decided_at": row["decided_at"], "expires_at": row["expires_at"],
            "expired_reason": row["expired_reason"], "created_at": row["created_at"],
            "documents": len(row["document_asset_ids"] or [])}


def is_live(row: dict[str, Any] | None, now: datetime | None = None) -> bool:
    """Pure: does this row give the listing its badge right now."""
    if row is None or row["status"] != "verified" or row["expires_at"] is None:
        return False
    return bool(row["expires_at"] > (now or datetime.now(UTC)))


async def badge(conn: AsyncConnection, listing_id: uuid.UUID) -> bool:
    return bool(await db.fetch_val(
        conn, "SELECT 1 FROM listing.verifications WHERE listing_id = :id AND status = 'verified' "
              "AND expires_at > now()", {"id": listing_id}))


async def _listing(conn: AsyncConnection, listing_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, LISTING_SQL + (" FOR UPDATE OF l" if lock else ""), {"id": listing_id})
    if row is None:
        raise NotFound("listing not found")
    return row


def _people(listing: dict[str, Any], *extra: uuid.UUID | None) -> list[uuid.UUID]:
    out: list[uuid.UUID] = []
    for acc in (listing["account_id"], listing["managed_by_account_id"], *extra):
        if acc is not None and acc not in out:
            out.append(acc)
    return out


async def _current(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any] | None:
    """The request that matters to the owner: the live badge or the one in review, else the latest decision."""
    return await db.fetch_one(conn, ROW_SQL + """
         WHERE v.listing_id = :id
         ORDER BY (v.status IN ('verified','pending')) DESC, v.created_at DESC, v.id DESC LIMIT 1""", {"id": listing_id})


async def _documents(conn: AsyncConnection, settings: Settings, ids: list[uuid.UUID], *,
                     ttl_s: int = DOC_URL_TTL_S) -> list[dict[str, Any]]:
    """Short-lived links to the proof: a clean large copy for photos (no location data), the file itself otherwise."""
    from vendii.modules.media.service import signed_url

    if not ids:
        return []
    rows = await db.fetch_all(conn, """
        SELECT a.id, a.kind, a.mime_type, a.status, a.storage_key,
               (SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.id AND v.variant = 'full_1600') AS large,
               (SELECT v.storage_key FROM media.variants v WHERE v.asset_id = a.id AND v.variant = 'thumb_320') AS thumb
          FROM media.assets a WHERE a.id = ANY(:ids) AND a.status <> 'deleted'""", {"ids": ids})
    by_id = {r["id"]: r for r in rows}
    out = []
    for aid in ids:
        r = by_id.get(aid)
        if r is None:
            continue
        main = r["large"] if r["kind"] == "image" and r["large"] else r["storage_key"]
        out.append({"asset_id": r["id"], "kind": r["kind"], "mime_type": r["mime_type"], "status": r["status"],
                    "url": signed_url(settings, main, ttl_s),
                    "thumb": signed_url(settings, r["thumb"], ttl_s) if r["thumb"] else None})
    return out


# --- owner side -------------------------------------------------------------------------------------------------

async def get(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    from vendii.modules.listing.service import _role

    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        await _role(conn, ctx, listing, "edit_listing")
        cur = await _current(conn, listing_id)
        docs = await _documents(conn, settings, list(cur["document_asset_ids"] or [])) if cur else []
        rejected = await _recent_rejections(conn, listing_id)
    return {"listing_id": listing_id, "eligible": listing["sector_key"] in VERIFIABLE,
            "verified": is_live(cur), "current": public(cur), "files": docs,
            "attempts_left": max(0, MAX_REJECTIONS - rejected)}


async def _recent_rejections(conn: AsyncConnection, listing_id: uuid.UUID) -> int:
    return int(await db.fetch_val(
        conn, "SELECT count(*) FROM listing.verifications WHERE listing_id = :id AND status = 'rejected' "
              "AND decided_at > now() - make_interval(days => :d)",
        {"id": listing_id, "d": REJECTION_WINDOW.days}) or 0)


async def request(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, *, method: Method,
                  document_asset_ids: list[uuid.UUID], note: str | None) -> dict[str, Any]:
    from vendii.modules.listing.service import _role

    note = (note or "").strip() or None
    if note and len(note) > 1000:
        raise ValidationFailed("the note is too long", code="too_long",
                               details={"fields": [{"field": "note", "code": "too_long"}]})
    ids = list(dict.fromkeys(document_asset_ids))
    if len(ids) > MAX_DOCS:
        raise ValidationFailed(f"up to {MAX_DOCS} files", code="too_many_files",
                               details={"fields": [{"field": "document_asset_ids", "code": "too_many_files"}]})
    if method == "documents" and not ids:
        raise ValidationFailed("add at least one document", code="documents_required",
                               details={"fields": [{"field": "document_asset_ids", "code": "documents_required"}]})
    account_id = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id, lock=True)
        await _role(conn, ctx, listing, "edit_listing")
        if listing["sector_key"] not in VERIFIABLE:
            # The code keeps its old name: clients already map it to "not available for this listing".
            raise NotAvailable("verification is for property and vehicle listings", code="verification_real_estate_only")
        if listing["status"] not in REQUESTABLE:
            raise NotAvailable("this listing is closed", code="listing_closed")
        live = await db.fetch_one(conn, "SELECT status FROM listing.verifications WHERE listing_id = :id "
                                        "AND status IN ('pending','verified') LIMIT 1", {"id": listing_id})
        if live is not None:
            if live["status"] == "pending":
                raise Conflict("a check is already in review", code="verification_pending")
            raise Conflict("this listing is already verified", code="already_verified")
        if await _recent_rejections(conn, listing_id) >= MAX_REJECTIONS:
            raise Conflict("too many checks were turned down recently; try again later", code="too_many_attempts")
        if ids:
            ok = await db.fetch_all(
                conn, "SELECT id FROM media.assets WHERE id = ANY(:ids) AND purpose = 'verification' "
                      "AND kind IN ('image','document') AND status IN ('processing','ready') "
                      "AND owner_account_id IN (:a, :o)",
                {"ids": ids, "a": account_id, "o": listing["account_id"]})
            if len(ok) != len(ids):
                raise ValidationFailed("some files are missing, not yours, or not uploaded", code="bad_media",
                                       details={"fields": [{"field": "document_asset_ids", "code": "bad_media"}]})
        try:
            async with conn.begin_nested():
                vid = await db.fetch_val(conn, """
                    INSERT INTO listing.verifications (listing_id, requested_by_account_id, requested_by_user_id,
                                                       method, document_asset_ids, note)
                    VALUES (:l, :a, :u, :m, CAST(:docs AS uuid[]), :n) RETURNING id""",
                    {"l": listing_id, "a": account_id, "u": ctx.actor.user_id, "m": method, "docs": ids, "n": note})
        except DBAPIError as exc:  # two requests at once: the unique index lets one through
            orig = getattr(exc, "orig", None)
            state = (getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
                     or getattr(getattr(orig, "__cause__", None), "sqlstate", None))
            if state != "23505":
                raise
            raise Conflict("a check is already in review", code="verification_pending") from None
        await audit(conn, ctx, action="listing.verification.request", target_type="listing", target_id=listing_id,
                    after={"verification_id": str(vid), "method": method, "documents": len(ids)})
        cur = await db.fetch_one(conn, ROW_SQL + " WHERE v.id = :id", {"id": vid})
    return {"listing_id": listing_id, "eligible": True, "verified": False, "current": public(cur),
            "files": [], "attempts_left": None}


async def withdraw(ctx: RequestContext, listing_id: uuid.UUID) -> None:
    """Withdraw a check in review. A live badge is not withdrawn here: it goes when the listing changes or expires."""
    from vendii.modules.listing.service import _role

    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id)
        await _role(conn, ctx, listing, "edit_listing")
        vid = await db.fetch_val(conn, "UPDATE listing.verifications SET status = 'withdrawn' "
                                       "WHERE listing_id = :id AND status = 'pending' RETURNING id", {"id": listing_id})
        if vid is None:
            raise NotFound("no check in review", code="no_pending_verification")
        await audit(conn, ctx, action="listing.verification.withdraw", target_type="listing", target_id=listing_id,
                    after={"verification_id": str(vid)})


# --- staff side -------------------------------------------------------------------------------------------------

def _require(ctx: RequestContext, perm: str) -> None:
    if not ctx.actor.has_staff(perm):
        raise Forbidden("you do not have access to this section", code="staff_permission", details={"permission": perm})


def _scope(ctx: RequestContext) -> list[str] | None:
    return sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None


def _in_scope(ctx: RequestContext, country: str | None) -> None:
    scope = ctx.actor.staff_countries
    if scope is not None and (country is None or str(country).strip() not in scope):
        raise Forbidden("this listing is outside your countries", code="out_of_scope")


QUEUE_SQL = """
SELECT v.id, v.listing_id, v.method, v.status, v.note, v.reason, v.created_at, v.decided_at, v.expires_at,
       v.expired_reason, cardinality(v.document_asset_ids) AS documents,
       l.public_code, l.title, l.status AS listing_status, l.country_code, l.transaction_type,
       c.name_i18n AS category_name, loc.name_i18n AS location_name,
       a.display_name AS requester_name, o.display_name AS owner_name, l.account_id AS owner_account_id,
       (SELECT v2.storage_key FROM listing.listing_media lm JOIN media.variants v2
           ON v2.asset_id = lm.asset_id AND v2.variant = 'card_640'
         WHERE lm.listing_id = l.id ORDER BY lm.is_cover DESC, lm.position LIMIT 1) AS cover_key
  FROM listing.verifications v
  JOIN listing.listings l ON l.id = v.listing_id
  JOIN catalog.categories c ON c.id = l.category_id
  JOIN identity.accounts a ON a.id = v.requested_by_account_id
  JOIN identity.accounts o ON o.id = l.account_id
  LEFT JOIN geo.locations loc ON loc.id = l.location_id
"""


async def queue(settings: Settings, ctx: RequestContext, *, status: str, q: str | None,
                limit: int) -> list[dict[str, Any]]:
    from vendii.modules.media.service import public_url

    _require(ctx, "listings.read")
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, QUEUE_SQL + """
             WHERE v.status = :st
               AND (CAST(:scope AS text[]) IS NULL OR l.country_code::text = ANY(CAST(:scope AS text[])))
               AND (CAST(:q AS text) IS NULL OR l.public_code = upper(:q) OR l.title ILIKE '%' || :q || '%')
             ORDER BY CASE WHEN :st = 'pending' THEN v.created_at END ASC,
                      coalesce(v.decided_at, v.updated_at) DESC, v.id DESC
             LIMIT :lim""",
            {"st": status, "scope": _scope(ctx), "q": (q or "").strip() or None, "lim": limit})
    return [{**{k: v for k, v in r.items() if k != "cover_key"},
             "cover": public_url(settings, r["cover_key"]) if r["cover_key"] else None} for r in rows]


async def detail(settings: Settings, ctx: RequestContext, verification_id: uuid.UUID) -> dict[str, Any]:
    from vendii.modules.media.service import public_url

    _require(ctx, "listings.read")
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(conn, QUEUE_SQL.replace("cardinality(v.document_asset_ids) AS documents",
                                                         "v.document_asset_ids") + " WHERE v.id = :id",
                                 {"id": verification_id})
        if row is None:
            raise NotFound("verification not found")
        _in_scope(ctx, row["country_code"])
        files = await _documents(conn, settings, list(row["document_asset_ids"] or []))
        if files:
            # Every look at someone's private papers leaves a trace.
            await audit(conn, ctx, action="listing.verification.view_documents", target_type="listing",
                        target_id=row["listing_id"], after={"verification_id": str(verification_id),
                                                            "files": len(files)})
        history = await db.fetch_all(conn, """
            SELECT id, method, status, reason, created_at, decided_at, expired_reason FROM listing.verifications
             WHERE listing_id = :l AND id <> :id ORDER BY created_at DESC, id DESC LIMIT 10""",
            {"l": row["listing_id"], "id": verification_id})
    out = {k: v for k, v in row.items() if k not in {"cover_key", "document_asset_ids"}}
    return {**out, "documents": len(files), "files": files, "history": history,
            "cover": public_url(settings, row["cover_key"]) if row["cover_key"] else None}


async def _decide(conn: AsyncConnection, ctx: RequestContext, verification_id: uuid.UUID) -> tuple[dict[str, Any],
                                                                                                   dict[str, Any]]:
    row = await db.fetch_one(conn, "SELECT id, listing_id, status, method, requested_by_account_id "
                                   "FROM listing.verifications WHERE id = :id FOR UPDATE", {"id": verification_id})
    if row is None:
        raise NotFound("verification not found")
    listing = await _listing(conn, row["listing_id"])
    _in_scope(ctx, listing["country_code"])
    if row["status"] != "pending":
        raise Conflict("this check was already decided or withdrawn", code="not_pending")
    return row, listing


async def approve(settings: Settings, ctx: RequestContext, verification_id: uuid.UUID,
                  note: str | None = None) -> dict[str, Any]:
    from vendii.modules.listing.service import show_in_search
    from vendii.modules.notify.service import notify

    _require(ctx, "listings.write")
    async with db.transaction(ctx) as conn:
        row, listing = await _decide(conn, ctx, verification_id)
        if listing["status"] not in REQUESTABLE:
            raise NotAvailable("this listing is closed", code="listing_closed")
        days = await setting_int(conn, "listing_verification.valid_days", 365, lo=30, hi=1095)
        expires = await db.fetch_val(conn, """
            UPDATE listing.verifications SET status = 'verified', reviewed_by = :u, decided_at = now(),
                   expires_at = now() + make_interval(days => :d), reason = :r
             WHERE id = :id RETURNING expires_at""",
            {"u": ctx.actor.user_id, "d": days, "r": (note or "").strip()[:500] or None, "id": verification_id})
        await audit(conn, ctx, action="listing.verification.approve", target_type="listing",
                    target_id=listing["id"], after={"verification_id": str(verification_id), "days": days})
        for acc in _people(listing, row["requested_by_account_id"]):
            await notify(conn, account_id=acc, kind="listing_verified", title_key="notify.listing_verified",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/listings/{listing['id']}/verify")
        await _email(conn, _people(listing, row["requested_by_account_id"]), "listing_verified", listing, None)
        await show_in_search(conn, listing["id"])
    return {"id": verification_id, "status": "verified", "expires_at": expires}


async def reject(ctx: RequestContext, verification_id: uuid.UUID, reason: str) -> dict[str, Any]:
    from vendii.modules.notify.service import notify

    _require(ctx, "listings.write")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationFailed("say why, so the owner can fix it", code="reason_required",
                               details={"fields": [{"field": "reason", "code": "required"}]})
    async with db.transaction(ctx) as conn:
        row, listing = await _decide(conn, ctx, verification_id)
        await db.execute(conn, "UPDATE listing.verifications SET status = 'rejected', reviewed_by = :u, "
                               "decided_at = now(), reason = :r WHERE id = :id",
                         {"u": ctx.actor.user_id, "r": reason[:500], "id": verification_id})
        await audit(conn, ctx, action="listing.verification.reject", target_type="listing",
                    target_id=listing["id"], after={"verification_id": str(verification_id)})
        for acc in _people(listing, row["requested_by_account_id"]):
            await notify(conn, account_id=acc, kind="listing_verification_rejected",
                         title_key="notify.listing_verification_rejected",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/listings/{listing['id']}/verify")
        await _email(conn, _people(listing, row["requested_by_account_id"]), "listing_verification_rejected",
                     listing, reason[:500])
    return {"id": verification_id, "status": "rejected"}


async def _email(conn: AsyncConnection, accounts: list[uuid.UUID], template: str, listing: dict[str, Any],
                 reason: str | None) -> None:
    """Best effort: the notification is already stored, a mail that cannot go out never undoes the decision."""
    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.notify.service import email_account

    for acc in accounts:
        try:
            async with conn.begin_nested():
                await email_account(conn, get_settings(), acc, template,
                                    {"title": listing["title"], "code": listing["public_code"],
                                     "reason": reason or ""}, f"/account/listings/{listing['id']}/verify")
        except Exception as exc:
            log.warning("verification_email_failed", template=template, error=str(exc)[:200])


async def tick(conn: AsyncConnection) -> int:
    """Badges whose time is up: mark them expired, tell the owner, and take the badge off the search card."""
    from vendii.modules.listing.service import show_in_search
    from vendii.modules.notify.service import notify

    due = await db.fetch_all(conn, """
        UPDATE listing.verifications SET status = 'expired', expired_reason = 'time'
         WHERE status = 'verified' AND expires_at <= now()
        RETURNING id, listing_id""")
    for r in due:
        listing = await db.fetch_one(conn, LISTING_SQL, {"id": r["listing_id"]})
        if listing is None:
            continue
        for acc in _people(listing):
            await notify(conn, account_id=acc, kind="listing_verification_expired",
                         title_key="notify.listing_verification_expired",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/listings/{listing['id']}/verify")
        await _email(conn, _people(listing), "listing_verification_expired", listing, None)
        await show_in_search(conn, r["listing_id"])
    return len(due)
