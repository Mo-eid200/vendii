"""Listing feeds: an agency's own XML or CSV export, read on a schedule and kept in step with its VENDII listings.

Only the agency's managers (owner, admin, manager) connect feeds, and a feed only ever touches the listings it
created itself, which listing.feed_items remembers by the agency's own id for each listing. Each run:

  1. fetch the file through the importer's SSRF-safe client and parse it (feed_format);
  2. create the listings that are new, update the ones whose text changed, resume the ones the feed had paused;
  3. queue the photos with the media importer (they are attached, and the listing published, on a later tick once
     the copies are in);
  4. pause listings that left the file, unless the file shrank by more than half, which is almost always a broken
     export rather than a sell-off.

Every listing goes through the same create, update, publish and status code as a listing made by hand, so plan
limits, photo allowances, duplicate checks and moderation all apply. Problems are kept per listing and per run for
the feed page, and a feed that keeps failing tells the agency once.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pydantic
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings, get_settings
from vendii.core import db
from vendii.core.context import Actor, RequestContext
from vendii.core.errors import Conflict, DomainError, NotFound, QuotaExceeded, ValidationFailed
from vendii.core.logging import log
from vendii.core.money import minor_units
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int
from vendii.modules.listing import feed_format as ff
from vendii.modules.listing import schemas as s
from vendii.modules.listing.agency import require_manager

FAILING_AFTER = 3            # failed runs in a row before the agency is told
PHOTO_WAIT_HOURS = 2         # photos still not copied after this are dropped
SHRINK_GUARD = 0.5           # a file with fewer than half the listings it had pauses nothing
SHRINK_GUARD_MIN = 10
MANUAL_RUN_GAP_MIN = 10
RENEW_DAYS = 3             # a listing still in the file is renewed this close to its end
ACCEPT = "application/xml,text/xml,text/csv,text/plain;q=0.8,*/*;q=0.5"


class FeedIn(pydantic.BaseModel):
    name: str = pydantic.Field(min_length=1, max_length=80)
    url: str = pydantic.Field(max_length=1000, pattern=r"^https?://")
    format: str = pydantic.Field(default="auto", pattern=r"^(auto|xml|csv)$")
    interval_hours: int = pydantic.Field(default=12)
    auto_publish: bool = True
    on_missing: str = pydantic.Field(default="pause", pattern=r"^(pause|keep)$")

    @pydantic.field_validator("interval_hours")
    @classmethod
    def _interval(cls, v: int) -> int:
        if v not in (6, 12, 24):
            raise ValueError("every 6, 12 or 24 hours")
        return v


class FeedPatch(pydantic.BaseModel):
    name: str | None = pydantic.Field(default=None, min_length=1, max_length=80)
    format: str | None = pydantic.Field(default=None, pattern=r"^(auto|xml|csv)$")
    interval_hours: int | None = None
    auto_publish: bool | None = None
    on_missing: str | None = pydantic.Field(default=None, pattern=r"^(pause|keep)$")
    paused: bool | None = None

    @pydantic.field_validator("interval_hours")
    @classmethod
    def _interval(cls, v: int | None) -> int | None:
        if v is not None and v not in (6, 12, 24):
            raise ValueError("every 6, 12 or 24 hours")
        return v


FEED_COLUMNS = """
  f.id, f.name, f.url, f.format, f.status, f.interval_hours, f.auto_publish, f.on_missing, f.next_run_at,
  f.run_requested, f.last_run_at, f.last_ok_at, f.failures, f.last_error, f.created_at,
  (SELECT count(*) FROM listing.feed_items i WHERE i.feed_id = f.id AND i.listing_id IS NOT NULL)::int AS listings,
  (SELECT count(*) FROM listing.feed_items i WHERE i.feed_id = f.id AND i.error_code IS NOT NULL)::int AS problems,
  (SELECT row_to_json(r) FROM (SELECT status, started_at, finished_at, items, created, updated, unchanged, removed,
          failed, error FROM listing.feed_runs WHERE feed_id = f.id ORDER BY started_at DESC LIMIT 1) r) AS last_run
"""


def _safe_url(url: str) -> str:
    from vendii.modules.listing.importer import check_url

    check_url(url)
    return url.strip()


async def _feed(conn: AsyncConnection, account_id: uuid.UUID, feed_id: uuid.UUID) -> dict[str, Any]:
    row = await db.fetch_one(conn, f"SELECT {FEED_COLUMNS} FROM listing.feeds f WHERE f.id = :id AND f.account_id = :a",
                             {"id": feed_id, "a": account_id})
    if row is None:
        raise NotFound("feed not found")
    return row


# --- the agency's side ----------------------------------------------------------------------------------------

async def list_feeds(ctx: RequestContext) -> dict[str, Any]:
    async with db.read_only() as conn:
        account = await require_manager(conn, ctx)
        rows = await db.fetch_all(conn, f"SELECT {FEED_COLUMNS} FROM listing.feeds f WHERE f.account_id = :a "
                                        "ORDER BY f.created_at", {"a": account["id"]})
        limit = await setting_int(conn, "feeds.max_per_account", 3, lo=1, hi=20)
        max_items = await setting_int(conn, "feeds.max_items", 2000, lo=10, hi=10000)
    return {"feeds": rows, "limit": limit, "max_items": max_items}


async def create_feed(ctx: RequestContext, body: FeedIn) -> dict[str, Any]:
    url = _safe_url(body.url)
    async with db.transaction(ctx) as conn:
        account = await require_manager(conn, ctx)
        limit = await setting_int(conn, "feeds.max_per_account", 3, lo=1, hi=20)
        have = await db.fetch_val(conn, "SELECT count(*) FROM listing.feeds WHERE account_id = :a", {"a": account["id"]})
        if have >= limit:
            raise QuotaExceeded(f"up to {limit} feeds per agency", code="feed_limit", details={"limit": limit})
        if await db.fetch_val(conn, "SELECT 1 FROM listing.feeds WHERE account_id = :a AND url = :u",
                              {"a": account["id"], "u": url}):
            raise Conflict("this feed is already connected", code="feed_exists")
        feed_id = await db.fetch_val(conn, """
            INSERT INTO listing.feeds (account_id, created_by_user_id, name, url, format, interval_hours, auto_publish,
                                       on_missing, run_requested)
            VALUES (:a, :u, :n, :url, :f, :i, :p, :m, true) RETURNING id""",
            {"a": account["id"], "u": ctx.actor.user_id, "n": body.name.strip(), "url": url, "f": body.format,
             "i": body.interval_hours, "p": body.auto_publish, "m": body.on_missing})
        await audit(conn, ctx, action="feed.create", target_type="feed", target_id=feed_id,
                    after={"url": url, "format": body.format, "auto_publish": body.auto_publish})
        return await _feed(conn, account["id"], feed_id)


async def update_feed(ctx: RequestContext, feed_id: uuid.UUID, body: FeedPatch) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await require_manager(conn, ctx)
        cur = await _feed(conn, account["id"], feed_id)
        sets: dict[str, Any] = {k: v for k, v in body.model_dump(exclude_none=True).items() if k != "paused"}
        if "name" in sets:
            sets["name"] = sets["name"].strip()
        if body.paused is True:
            sets["status"] = "paused"
        elif body.paused is False and cur["status"] == "paused":
            sets.update(status="active", failures=0, next_run_at=datetime.now(UTC))
        if sets:
            assign = ", ".join(f"{k} = :{k}" for k in sets)
            await db.execute(conn, f"UPDATE listing.feeds SET {assign} WHERE id = :id", {**sets, "id": feed_id})
            await audit(conn, ctx, action="feed.update", target_type="feed", target_id=feed_id,
                        after={k: str(v) for k, v in sets.items()})
        return await _feed(conn, account["id"], feed_id)


async def delete_feed(ctx: RequestContext, feed_id: uuid.UUID) -> None:
    """The listings stay as they are; they just stop following the file."""
    async with db.transaction(ctx) as conn:
        account = await require_manager(conn, ctx)
        cur = await _feed(conn, account["id"], feed_id)
        await db.execute(conn, "DELETE FROM listing.feeds WHERE id = :id", {"id": feed_id})
        await audit(conn, ctx, action="feed.delete", target_type="feed", target_id=feed_id,
                    before={"url": cur["url"], "listings": cur["listings"]})


async def request_run(ctx: RequestContext, feed_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await require_manager(conn, ctx)
        cur = await _feed(conn, account["id"], feed_id)
        if cur["status"] == "paused":
            raise ValidationFailed("turn the feed back on first", code="feed_paused")
        recent = cur["last_run_at"] and (datetime.now(UTC) - cur["last_run_at"]).total_seconds() < MANUAL_RUN_GAP_MIN * 60
        if recent or cur["run_requested"]:
            raise Conflict(f"the feed was read less than {MANUAL_RUN_GAP_MIN} minutes ago", code="feed_run_too_soon")
        await db.execute(conn, "UPDATE listing.feeds SET run_requested = true, next_run_at = now() WHERE id = :id",
                         {"id": feed_id})
        return await _feed(conn, account["id"], feed_id)


async def runs(ctx: RequestContext, feed_id: uuid.UUID, limit: int = 20) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        account = await require_manager(conn, ctx)
        await _feed(conn, account["id"], feed_id)
        return await db.fetch_all(conn, "SELECT id, trigger, status, started_at, finished_at, items, created, updated, "
                                        "unchanged, removed, failed, error, errors FROM listing.feed_runs "
                                        "WHERE feed_id = :f ORDER BY started_at DESC LIMIT :n",
                                  {"f": feed_id, "n": min(max(limit, 1), 50)})


async def items(ctx: RequestContext, feed_id: uuid.UUID, *, problems_only: bool, limit: int = 200) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        account = await require_manager(conn, ctx)
        await _feed(conn, account["id"], feed_id)
        return await db.fetch_all(conn, f"""
            SELECT i.external_id, i.listing_id, i.error_code, i.error_detail, i.last_seen_at, i.removed_by_feed,
                   cardinality(i.pending_assets) AS photos_waiting, l.public_code, l.title, l.status
              FROM listing.feed_items i LEFT JOIN listing.listings l ON l.id = i.listing_id AND l.deleted_at IS NULL
             WHERE i.feed_id = :f {"AND i.error_code IS NOT NULL" if problems_only else ""}
             ORDER BY (i.error_code IS NULL), i.last_seen_at DESC, i.external_id LIMIT :n""",
            {"f": feed_id, "n": min(max(limit, 1), 500)})


# --- the worker -----------------------------------------------------------------------------------------------

async def _feed_ctx(feed: dict[str, Any]) -> RequestContext | None:
    """The feed acts as the manager who connected it, on behalf of the agency, while they are still a manager there."""
    async with db.read_only() as conn:
        ok = await db.fetch_one(conn, """
            SELECT u.id, coalesce(u.locale, 'en') AS locale FROM identity.accounts a
              JOIN identity.organization_members m ON m.organization_id = a.organization_id
              JOIN identity.users u ON u.id = m.user_id
             WHERE a.id = :a AND a.status = 'active' AND m.user_id = :u AND m.removed_at IS NULL
               AND m.role IN ('owner','admin','manager')""", {"a": feed["account_id"], "u": feed["created_by_user_id"]})
        country = await db.fetch_val(conn, "SELECT country_code FROM identity.accounts WHERE id = :a",
                                     {"a": feed["account_id"]})
    if ok is None:
        return None
    return RequestContext(actor=Actor(kind="user", user_id=ok["id"], account_id=feed["account_id"],
                                      locale=str(ok["locale"])[:2]),
                          trace_id=f"feed-{feed['id']}-{uuid.uuid4().hex[:8]}", country=(country or "AL").strip())


def _error_code(exc: BaseException) -> tuple[str, str]:
    if isinstance(exc, DomainError):
        detail = exc.message
        fields = exc.details.get("fields") if isinstance(exc.details, dict) else None
        if fields:
            detail += ": " + ", ".join(str(f.get("field")) for f in fields if isinstance(f, dict))[:200]
        return exc.code[:60], detail[:300]
    if isinstance(exc, pydantic.ValidationError):
        return "invalid", "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:3])[:300]
    log.exception("feed_item_failed")
    return "internal", "something went wrong on our side with this listing"


class _Skip(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code, self.detail = code, detail


async def _resolve(conn: AsyncConnection, ctx: RequestContext, item: ff.FeedItem) -> dict[str, Any]:
    """Category, transaction, location, price and attributes in VENDII's terms, or _Skip with the reason."""
    from vendii.modules.catalog import service as catalog
    from vendii.modules.listing import assistant
    from vendii.modules.listing.tools import _guess_location

    path = ff.category_path(item.category)
    if path is None:
        raise _Skip("bad_category", f"unknown property or vehicle type “{item.category[:40]}”")
    tx = ff.transaction(item.transaction)
    if tx is None:
        raise _Skip("bad_transaction", f"unknown transaction “{item.transaction[:40]}”")
    cat = await db.fetch_one(conn, "SELECT id, sector_key FROM catalog.categories WHERE path = CAST(:p AS ltree) "
                                   "AND is_active AND is_leaf", {"p": path})
    if cat is None:
        raise _Skip("bad_category", "this type is not open on VENDII")
    by_tx = (await catalog.get_schema(conn, cat["id"]))["ui_schema"]["by_transaction_type"]
    if tx not in by_tx:
        raise _Skip("bad_transaction", f"{path.rsplit('.', 1)[-1]} cannot be listed for {tx}")
    title = " ".join(item.title.split())
    if len(title) < 5:
        raise _Skip("title_too_short", "the title needs at least 5 characters")
    if len(title) > 120:
        title = title[:117].rsplit(" ", 1)[0] + "…"
    if not item.images:
        raise _Skip("no_photos", "add at least one photo link")

    loc: dict[str, Any] | None = None
    raw_loc = item.location.strip().lower()
    if raw_loc and "." in raw_loc and " " not in raw_loc:
        loc = await db.fetch_one(conn, "SELECT id, country_code FROM geo.locations WHERE path = CAST(:p AS ltree) "
                                       "AND is_active", {"p": raw_loc})
    if loc is None:
        guess = await _guess_location(conn, ctx.country, item.location_hint, item.location, item.address, item.title,
                                      item.description)
        if guess:
            loc = await db.fetch_one(conn, "SELECT id, country_code FROM geo.locations WHERE id = :i AND is_active",
                                     {"i": guess["id"]})
    if loc is None:
        raise _Skip("no_location", "give a VENDII location path or a city and area we know")

    currency = (item.currency or "EUR").strip().upper()
    if not currency.isalpha() or len(currency) != 3:
        raise _Skip("bad_currency", f"unknown currency “{item.currency[:10]}”")
    major = ff.price_major(item.price)
    amount = int(major * Decimal(10) ** minor_units(currency)) if major is not None else None
    lat, lng = ff.coordinate(item.lat, 90), ff.coordinate(item.lng, 180)
    if lat is None or lng is None:
        lat = lng = None
    fitted = assistant.fit_to_schema(item.attributes, dict(by_tx[tx]), sector=cat["sector_key"], locale=ctx.actor.locale)
    address = {"line": " ".join(item.address.split())[:200]} if item.address.strip() else {}
    return {
        "category_id": cat["id"], "tx": tx, "title": title,
        "description": item.description.strip()[:8000],
        "locale": ff.locale(item.language),
        "price": s.PriceIn(amount=amount, currency=currency, period=ff.period(item.period, tx, cat["sector_key"])),
        "location": s.LocationIn(location_id=loc["id"], lat=lat, lng=lng,
                                 precision="approximate" if lat is not None else "area", address=address),
        "attributes": fitted.attributes,
    }


async def _queue_photos(settings: Settings, ctx: RequestContext, account_id: uuid.UUID, urls: list[str]) -> list[uuid.UUID]:
    from vendii.modules.listing.service import photo_allowance
    from vendii.modules.listing.tools import import_images

    async with db.read_only() as conn:
        allowed = (await photo_allowance(conn, account_id))["limit"]
    queued = await import_images(settings, ctx, urls[:allowed])
    return [q["asset_id"] for q in queued]


async def _set_extras(ctx: RequestContext, listing_id: uuid.UUID, item: ff.FeedItem, account_id: uuid.UUID) -> None:
    """Video and 3D tour links (when they are from a provider we show) and the agent who handles the listing."""
    from vendii.modules.listing.showcase import parse_link

    links: dict[str, str | None] = {}
    for key, raw, kind in (("video_url", item.video_url, "video"), ("tour_url", item.tour_url, "tour")):
        try:
            links[key] = parse_link(raw, kind).url if raw.strip() else None  # type: ignore[arg-type]
        except ValueError:
            links[key] = None
    async with db.transaction(ctx) as conn:
        if links["video_url"] or links["tour_url"] or await db.fetch_val(
                conn, "SELECT 1 FROM listing.showcase WHERE listing_id = :l", {"l": listing_id}):
            await db.execute(conn, """
                INSERT INTO listing.showcase (listing_id, video_url, tour_url) VALUES (:l, :v, :t)
                ON CONFLICT (listing_id) DO UPDATE SET video_url = EXCLUDED.video_url, tour_url = EXCLUDED.tour_url""",
                {"l": listing_id, "v": links["video_url"], "t": links["tour_url"]})
        agent = None
        if item.agent_email.strip():
            agent = await db.fetch_val(conn, """
                SELECT m.user_id FROM identity.accounts a
                  JOIN identity.organization_members m ON m.organization_id = a.organization_id AND m.removed_at IS NULL
                  JOIN identity.users u ON u.id = m.user_id
                 WHERE a.id = :a AND u.email = CAST(:e AS citext)""", {"a": account_id, "e": item.agent_email.strip()})
        await db.execute(conn, "UPDATE listing.listings SET agent_user_id = :g WHERE id = :l "
                               "AND agent_user_id IS DISTINCT FROM :g", {"g": agent, "l": listing_id})


async def _record(feed_id: uuid.UUID, external_id: str, **cols: Any) -> None:
    sets = ", ".join(f"{k} = :{k}" for k in cols)
    async with db.transaction() as conn:
        await db.execute(conn, "INSERT INTO listing.feed_items (feed_id, external_id) VALUES (:f, :x) ON CONFLICT DO NOTHING",
                         {"f": feed_id, "x": external_id})
        if sets:
            await db.execute(conn, f"UPDATE listing.feed_items SET {sets} WHERE feed_id = :f AND external_id = :x",
                             {**cols, "f": feed_id, "x": external_id})


async def _try_publish(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID) -> tuple[str | None, str | None]:
    from vendii.modules.listing import service

    try:
        await service.publish(settings, ctx, listing_id, notify_owner=False)
    except (DomainError, pydantic.ValidationError) as exc:
        return _error_code(exc)
    return None, None


async def _process(settings: Settings, ctx: RequestContext, feed: dict[str, Any], item: ff.FeedItem,
                   known: dict[str, Any] | None) -> str:
    """One listing of the file. Returns created, updated, unchanged or failed."""
    from vendii.modules.listing import domain, service

    chash, ihash = ff.content_hash(item), ff.images_hash(item)
    listing = None
    if known and known["listing_id"]:
        async with db.read_only() as conn:
            listing = await db.fetch_one(conn, "SELECT id, status, expires_at FROM listing.listings "
                                               "WHERE id = :l AND deleted_at IS NULL", {"l": known["listing_id"]})
        if listing is None:   # deleted on VENDII by the agency: the feed does not bring it back
            await _record(feed["id"], item.external_id, error_code="deleted_on_vendii",
                          error_detail="this listing was deleted on VENDII; remove it from the file or ask support")
            return "failed"
        if listing["status"] not in domain.EDITABLE:   # sold, rented, archived, in review: left alone
            return "unchanged"
    try:
        async with db.read_only() as conn:
            r = await _resolve(conn, ctx, item)
        if listing is None:
            out = await service.create(settings, ctx, s.ListingCreate(
                category_id=r["category_id"], transaction_type=r["tx"], title=r["title"], description=r["description"],
                original_locale=r["locale"], seller_type="agency", price=r["price"], location=r["location"],
                attributes=r["attributes"]))
            await _record(feed["id"], item.external_id, listing_id=out.id, content_hash=chash, removed_by_feed=False)
            await _set_extras(ctx, out.id, item, feed["account_id"])
            assets = await _queue_photos(settings, ctx, feed["account_id"], item.images)
            await _record(feed["id"], item.external_id, pending_assets=assets, images_hash=ihash,
                          publish_wanted=feed["auto_publish"], error_code=None, error_detail=None)
            return "created"

        result = "unchanged"
        lid = listing["id"]
        if known and known["content_hash"] != chash:
            await service.update(settings, ctx, lid, s.ListingPatch(
                title=r["title"], description=r["description"], price=r["price"], location=r["location"],
                attributes=r["attributes"]))
            await _set_extras(ctx, lid, item, feed["account_id"])
            result = "updated"
        pending: list[uuid.UUID] = list(known["pending_assets"]) if known else []
        if known and known["images_hash"] != ihash:
            pending = await _queue_photos(settings, ctx, feed["account_id"], item.images)
            result = "updated"
        wants_live = feed["auto_publish"] and (
            listing["status"] in ("draft", "expired") or (listing["status"] == "paused" and known and known["removed_by_feed"]))
        await _record(feed["id"], item.external_id, content_hash=chash, images_hash=ihash, pending_assets=pending,
                      publish_wanted=bool(wants_live), error_code=None, error_detail=None)
        if listing["status"] == "paused" and known and known["removed_by_feed"]:
            # Back in the file: bring it back, if the agency has not paused it themselves since.
            await _record(feed["id"], item.external_id, removed_by_feed=False)
            if not pending and feed["auto_publish"]:
                await service.change_status(settings, ctx, lid, s.StatusChange(status="active"))
                await _record(feed["id"], item.external_id, publish_wanted=False)
            result = "updated"
        elif listing["status"] in ("draft", "expired") and wants_live and not pending:
            code, detail = await _try_publish(settings, ctx, lid)
            await _record(feed["id"], item.external_id, publish_wanted=False, error_code=code, error_detail=detail)
            if code:
                return "failed"
            result = "updated"
        elif (feed["auto_publish"] and listing["status"] == "active" and listing["expires_at"] is not None
              and listing["expires_at"] < datetime.now(UTC) + timedelta(days=RENEW_DAYS)):
            # Still in the agency's file: it keeps running for another term instead of ending.
            await service.renew(settings, ctx, lid)
            result = "updated"
        return result
    except _Skip as sk:
        await _record(feed["id"], item.external_id, error_code=sk.code, error_detail=sk.detail[:300])
        return "failed"
    except Exception as exc:
        code, detail = _error_code(exc)
        await _record(feed["id"], item.external_id, error_code=code, error_detail=detail)
        return "failed"


async def _finish_failed(feed: dict[str, Any], run_id: uuid.UUID, code: str, message: str) -> None:
    from vendii.modules.notify.service import notify

    async with db.transaction() as conn:
        await db.execute(conn, "UPDATE listing.feed_runs SET status = 'failed', finished_at = now(), error = :e "
                               "WHERE id = :id", {"e": f"{code}: {message}"[:300], "id": run_id})
        row = await db.fetch_one(conn, """
            UPDATE listing.feeds SET failures = failures + 1, last_run_at = now(), locked_until = NULL,
                   run_requested = false, last_error = :e,
                   status = CASE WHEN status = 'paused' THEN 'paused'
                                 WHEN failures + 1 >= :n THEN 'failing' ELSE status END,
                   next_run_at = now() + make_interval(hours => LEAST(interval_hours, power(2, failures)::int))
             WHERE id = :id RETURNING failures, status, name""",
            {"e": f"{code}: {message}"[:300], "n": FAILING_AFTER, "id": feed["id"]})
        if row and row["failures"] == FAILING_AFTER:
            await notify(conn, account_id=feed["account_id"], kind="feed_failing", title_key="notify.feed_failing",
                         params={"name": row["name"], "error": message[:120]}, link="/account/business/feeds")


async def run_feed(settings: Settings, feed: dict[str, Any]) -> dict[str, Any]:
    from vendii.modules.listing import service
    from vendii.modules.listing.importer import safe_get

    async with db.transaction() as conn:
        run_id = await db.fetch_val(conn, "INSERT INTO listing.feed_runs (feed_id, trigger) VALUES (:f, :t) RETURNING id",
                                    {"f": feed["id"], "t": "manual" if feed["run_requested"] else "schedule"})
        max_items = await setting_int(conn, "feeds.max_items", 2000, lo=10, hi=10000)
        max_bytes = await setting_int(conn, "feeds.max_bytes", 20 * 1024 * 1024, lo=1024 * 1024, hi=50 * 1024 * 1024)
    ctx = await _feed_ctx(feed)
    if ctx is None:
        async with db.transaction() as conn:
            await db.execute(conn, "UPDATE listing.feeds SET status = 'paused' WHERE id = :id", {"id": feed["id"]})
        await _finish_failed(feed, run_id, "feed_owner_left",
                             "the manager who connected this feed is no longer a manager of the agency")
        return {"status": "failed"}
    try:
        _safe_url(feed["url"])
        _, ctype, body = await safe_get(feed["url"], max_bytes=max_bytes, accept=ACCEPT,
                                        proxy=settings.import_proxy_url or None, timeout_s=30)
        parsed = ff.parse(body, content_type=ctype, fmt=feed["format"], max_items=max_items)
    except ff.FeedError as exc:
        await _finish_failed(feed, run_id, exc.code, exc.message)
        return {"status": "failed", "error": exc.code}
    except DomainError as exc:
        await _finish_failed(feed, run_id, exc.code, exc.message)
        return {"status": "failed", "error": exc.code}
    except Exception as exc:
        log.warning("feed_fetch_failed", feed_id=str(feed["id"]), error=str(exc)[:200])
        await _finish_failed(feed, run_id, "feed_unreachable", "the file could not be downloaded")
        return {"status": "failed", "error": "feed_unreachable"}

    ids = [i.external_id for i in parsed.items]
    async with db.transaction() as conn:
        before = await db.fetch_val(conn, "SELECT count(*) FROM listing.feed_items WHERE feed_id = :f "
                                          "AND listing_id IS NOT NULL AND NOT removed_by_feed", {"f": feed["id"]})
        # Everything in the file counts as seen, even a listing that fails below: a typo never pauses a listing.
        await db.execute(conn, "UPDATE listing.feed_items SET last_seen_at = now() WHERE feed_id = :f "
                               "AND external_id = ANY(:x)", {"f": feed["id"], "x": ids})
        known = {r["external_id"]: r for r in await db.fetch_all(
            conn, "SELECT external_id, listing_id, content_hash, images_hash, pending_assets, removed_by_feed "
                  "FROM listing.feed_items WHERE feed_id = :f", {"f": feed["id"]})}

    counts = {"created": 0, "updated": 0, "unchanged": 0, "failed": 0, "removed": 0}
    for item in parsed.items:
        counts[await _process(settings, ctx, feed, item, known.get(item.external_id))] += 1

    notes: list[dict[str, str]] = list(parsed.skipped[:20])
    if parsed.total > len(parsed.items) + len(parsed.skipped):
        notes.append({"ref": "file", "code": "over_limit", "detail": f"only the first {max_items} listings are read"})
    if feed["on_missing"] == "pause":
        if before >= SHRINK_GUARD_MIN and len(parsed.items) < before * SHRINK_GUARD:
            notes.append({"ref": "file", "code": "shrink_guard",
                          "detail": f"the file has {len(parsed.items)} listings, it had {before}: nothing was paused"})
        else:
            async with db.read_only() as conn:
                gone = await db.fetch_all(conn, """
                    SELECT i.external_id, i.listing_id FROM listing.feed_items i
                      JOIN listing.listings l ON l.id = i.listing_id AND l.deleted_at IS NULL
                     WHERE i.feed_id = :f AND NOT (i.external_id = ANY(:x)) AND NOT i.removed_by_feed
                       AND l.status = 'active'""",
                    {"f": feed["id"], "x": ids})
            for g in gone:
                try:
                    await service.change_status(settings, ctx, g["listing_id"],
                                                s.StatusChange(status="paused", reason="feed_removed"))
                    await _record(feed["id"], g["external_id"], removed_by_feed=True, publish_wanted=False)
                    counts["removed"] += 1
                except Exception as exc:
                    code, detail = _error_code(exc)
                    await _record(feed["id"], g["external_id"], error_code=code, error_detail=detail)

    async with db.transaction() as conn:
        problems = await db.fetch_all(conn, "SELECT external_id AS ref, error_code AS code FROM listing.feed_items "
                                            "WHERE feed_id = :f AND error_code IS NOT NULL ORDER BY external_id LIMIT 30",
                                      {"f": feed["id"]})
        status = "partial" if counts["failed"] or notes else "ok"
        await db.execute(conn, """
            UPDATE listing.feed_runs SET status = :st, finished_at = now(), items = :n, created = :c, updated = :u,
                   unchanged = :k, removed = :r, failed = :x, errors = CAST(:e AS jsonb) WHERE id = :id""",
            {"st": status, "n": parsed.total, "c": counts["created"], "u": counts["updated"], "k": counts["unchanged"],
             "r": counts["removed"], "x": counts["failed"], "e": db.jsonb(notes + problems), "id": run_id})
        await db.execute(conn, """
            UPDATE listing.feeds SET failures = 0, last_error = NULL, last_run_at = now(), last_ok_at = now(),
                   locked_until = NULL, run_requested = false,
                   status = CASE WHEN status = 'paused' THEN 'paused' ELSE 'active' END,
                   next_run_at = now() + make_interval(hours => interval_hours)
             WHERE id = :id""", {"id": feed["id"]})
        await db.execute(conn, "DELETE FROM listing.feed_runs WHERE feed_id = :f AND id NOT IN "
                               "(SELECT id FROM listing.feed_runs WHERE feed_id = :f ORDER BY started_at DESC LIMIT 50)",
                         {"f": feed["id"]})
    log.info("feed_run", feed_id=str(feed["id"]), status=status, **counts)
    return {"status": status, **counts, "items": parsed.total}


async def attach_ready_photos(settings: Settings, limit: int = 100) -> int:
    """Photos the media importer has copied go onto their listing; then the listing goes live if the feed asked."""
    from vendii.modules.listing import service

    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, """
            SELECT i.feed_id, i.external_id, i.listing_id, i.pending_assets, i.publish_wanted,
                   f.account_id, f.created_by_user_id, f.id, f.run_requested
              FROM listing.feed_items i JOIN listing.feeds f ON f.id = i.feed_id
             WHERE cardinality(i.pending_assets) > 0 AND i.listing_id IS NOT NULL
             ORDER BY i.last_seen_at LIMIT :n""", {"n": limit})
    done = 0
    for r in rows:
        async with db.read_only() as conn:
            assets = {a["id"]: a for a in await db.fetch_all(
                conn, "SELECT id, status, created_at, now() - created_at > make_interval(hours => :h) AS stale "
                      "FROM media.assets WHERE id = ANY(:ids)", {"ids": list(r["pending_assets"]), "h": PHOTO_WAIT_HOURS})}
            status = await db.fetch_val(conn, "SELECT status FROM listing.listings WHERE id = :l AND deleted_at IS NULL",
                                        {"l": r["listing_id"]})
        if any(a["status"] == "uploaded" and not a["stale"] for a in assets.values()):
            continue   # still copying
        ctx = await _feed_ctx(r)
        if ctx is None or status is None:
            await _record(r["feed_id"], r["external_id"], pending_assets=[], publish_wanted=False)
            continue
        good = [a for a in r["pending_assets"] if a in assets and assets[a]["status"] in ("processing", "ready")]
        code: str | None = None
        detail: str | None = None
        try:
            if not good:
                code, detail = "photos_failed", "none of the photo links could be downloaded"
            else:
                await service.attach_media(settings, ctx, r["listing_id"], s.MediaAttach(asset_ids=good))
                if r["publish_wanted"] and status in ("draft", "paused", "expired"):
                    if status == "paused":
                        await service.change_status(settings, ctx, r["listing_id"], s.StatusChange(status="active"))
                    else:
                        code, detail = await _try_publish(settings, ctx, r["listing_id"])
        except Exception as exc:
            code, detail = _error_code(exc)
        await _record(r["feed_id"], r["external_id"], pending_assets=[], publish_wanted=False,
                      error_code=code, error_detail=detail)
        done += 1
    return done


async def tick(conn: AsyncConnection) -> int:
    """Due feeds are claimed for an hour in their own committed transaction, so a crash only delays them."""
    settings = get_settings()
    async with db.transaction() as claim:
        feeds = await db.fetch_all(claim, """
            UPDATE listing.feeds SET locked_until = now() + interval '1 hour'
             WHERE id IN (SELECT id FROM listing.feeds
                           WHERE status IN ('active','failing') AND next_run_at <= now()
                             AND (locked_until IS NULL OR locked_until < now())
                           ORDER BY run_requested DESC, next_run_at LIMIT 3 FOR UPDATE SKIP LOCKED)
            RETURNING id, account_id, created_by_user_id, url, format, auto_publish, on_missing, run_requested""")
    for f in feeds:
        try:
            await run_feed(settings, f)
        except Exception:
            log.exception("feed_run_crashed", feed_id=str(f["id"]))
            async with db.transaction() as c:
                await db.execute(c, "UPDATE listing.feeds SET locked_until = NULL, next_run_at = now() + interval '1 hour' "
                                    "WHERE id = :id", {"id": f["id"]})
    await attach_ready_photos(settings)
    return len(feeds)

