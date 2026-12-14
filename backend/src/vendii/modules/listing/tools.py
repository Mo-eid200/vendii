"""Seller tools: import a listing from a link or pasted text, the listing assistant, price insight,
similar listings. Database glue around the pure modules `importer` and `assistant`."""

from __future__ import annotations

import uuid
from decimal import Decimal
from statistics import median
from typing import TYPE_CHECKING, Any

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.ids import uuid7
from vendii.core.money import minor_units
from vendii.core.outbox import emit
from vendii.modules.ai.query_parser import fold
from vendii.modules.listing import assistant, importer
from vendii.modules.site.flags import flag_on

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

    from vendii.config import Settings

MIN_COMPS = 5


# --- helpers ------------------------------------------------------------------------------------------------

def _i18n(v: dict[str, str] | None, locale: str) -> str:
    v = v or {}
    return v.get(locale) or v.get("en") or next(iter(v.values()), "")


async def _category(conn: AsyncConnection, *, category_id: uuid.UUID | None, path: str | None) -> dict[str, Any] | None:
    p: dict[str, Any]
    if category_id:
        where, p = "c.id = :v", {"v": category_id}
    elif path:
        where, p = "c.path = CAST(:v AS ltree)", {"v": path}
    else:
        return None
    return await db.fetch_one(conn, "SELECT c.id, c.path::text AS path, c.sector_key, c.name_i18n, c.current_schema_version "
                                    f"FROM catalog.categories c WHERE {where} AND c.is_active AND c.is_leaf", p)


async def _ui_for(conn: AsyncConnection, category_id: uuid.UUID, tx: str | None) -> tuple[str, dict[str, Any]]:
    from vendii.modules.catalog import service as catalog

    schema = await catalog.get_schema(conn, category_id)
    by_tx = schema["ui_schema"]["by_transaction_type"]
    chosen: str = tx if tx and tx in by_tx else next(iter(by_tx))
    return chosen, dict(by_tx[chosen])


async def _guess_location(conn: AsyncConnection, country: str, *texts: str | None) -> dict[str, Any] | None:
    """Most specific location whose name appears in the address/title/description."""
    from vendii.modules.search.vocab import vocabulary

    hay = " " + fold(" ".join(t for t in texts if t)) + " "
    best: tuple[int, int, str] | None = None
    for loc in (await vocabulary(conn, country))["locations"]:
        for n in loc["names"]:
            if (len(n) >= 3 and f" {n} " in hay) or (len(n) >= 4 and f" {n}," in hay):
                depth = loc["path"].count(".")
                if best is None or (depth, len(n)) > (best[0], best[1]):
                    best = (depth, len(n), loc["path"])
    if not best:
        return None
    return await db.fetch_one(conn, "SELECT id, path::text AS path, name_i18n FROM geo.locations WHERE country_code = :c "
                                    "AND path = CAST(:p AS ltree)", {"c": country, "p": best[2]})


# --- import -------------------------------------------------------------------------------------------------

async def import_preview(settings: Settings, ctx: RequestContext, *, url: str | None, text: str | None,
                         attested: bool, category_id: uuid.UUID | None) -> dict[str, Any]:
    from vendii.core.redis import rate_limit

    if not url and not text:
        raise ValidationFailed("paste a link or the text of your ad", code="import_empty")
    if url and not attested:
        raise ValidationFailed("confirm this ad is yours before importing it", code="import_not_attested")
    async with db.transaction(ctx) as conn:
        if not await flag_on(conn, "listing_import", country=ctx.country, account_id=ctx.actor.account_id, default=True):
            raise NotAvailable("importing is switched off right now", code="import_disabled")
    await rate_limit(f"import:{ctx.actor.user_id}", limit=30, window_s=3600)

    if url:
        importer.check_url(url)
        final, ctype, body = await importer.safe_get(url, max_bytes=importer.MAX_PAGE_BYTES,
                                                     accept="text/html,application/xhtml+xml",
                                                     proxy=settings.import_proxy_url or None)
        if ctype not in {"text/html", "application/xhtml+xml"}:
            raise ValidationFailed("that link is not a web page", code="import_not_html")
        ex = importer.extract(body.decode("utf-8", errors="replace"), final)
    else:
        ex = importer.mine_text((text or "")[:20_000])

    warnings: list[str] = []
    tx: str | None
    ui: dict[str, Any]
    async with db.transaction(ctx) as conn:
        cat = await _category(conn, category_id=category_id, path=ex.category_path)
        if cat is None:
            warnings.append("choose_category")
            fitted = assistant.Fitted(unmatched=dict(ex.attributes))
            tx, ui = ex.transaction_type, {}
        else:
            tx, ui = await _ui_for(conn, cat["id"], ex.transaction_type)
            fitted = assistant.fit_to_schema(ex.attributes, ui, sector=cat["sector_key"], locale=ctx.actor.locale)
        loc = await _guess_location(conn, ctx.country, ex.address, ex.title, ex.description)
    if not ex.images:
        warnings.append("no_photos_found")
    if ex.price is None:
        warnings.append("no_price_found")
    currency = ex.currency if ex.currency and len(ex.currency) == 3 else None
    price_minor = int(Decimal(str(ex.price)) * 10 ** minor_units(currency or "EUR")) if ex.price else None

    suggested_title = suggested_description = None
    if cat is not None:
        place = _i18n(loc["name_i18n"], ctx.actor.locale) if loc else None
        suggested_title = assistant.suggest_title(sector=cat["sector_key"], locale=ctx.actor.locale,
                                                  category_name=_i18n(cat["name_i18n"], ctx.actor.locale), tx=tx or "sale",
                                                  attrs=fitted.attributes, place=place, ui_tx=ui)
        suggested_description = assistant.suggest_description(sector=cat["sector_key"], locale=ctx.actor.locale,
                                                              attrs=fitted.attributes, ui_tx=ui)
    return {
        "source": {"url": ex.source_url, "site": ex.site, "found": ex.found} if url else {"text": True, "found": ex.found},
        "category": {"id": cat["id"], "path": cat["path"], "sector": cat["sector_key"],
                     "name": _i18n(cat["name_i18n"], ctx.actor.locale)} if cat else None,
        "transaction_type": tx,
        "title": ex.title, "description": ex.description,
        "suggested_title": suggested_title, "suggested_description": suggested_description,
        "price": {"amount_minor": price_minor, "currency": currency or "EUR"} if price_minor else None,
        "attributes": fitted.attributes,
        "unmatched": {k: v for k, v in fitted.unmatched.items() if isinstance(v, (str, int, float, bool))},
        "missing_required": fitted.missing_required,
        "missing_recommended": fitted.missing_recommended[:8],
        "location": {"id": loc["id"], "path": loc["path"], "name": _i18n(loc["name_i18n"], ctx.actor.locale)} if loc else None,
        "point": {"lat": ex.lat, "lng": ex.lng} if ex.lat is not None and ex.lng is not None else None,
        "images": ex.images,
        "warnings": warnings,
        "attestation_required": bool(url),
    }


async def import_images(settings: Settings, ctx: RequestContext, urls: list[str]) -> list[dict[str, Any]]:
    """Queue copies of the seller's photos. The media-importer worker downloads them (SSRF-safe), then
    the usual pipeline runs: EXIF strip, variants, hashes, reused-photo detection."""
    account_id = ctx.actor.require_account()
    if not urls:
        return []
    max_images = 30
    clean = importer.clean_images(urls, limit=max_images)
    for u in clean:
        importer.check_url(u)
    out = []
    from vendii.modules.media.service import original_key

    async with db.transaction(ctx) as conn:
        max_images = int(await db.fetch_val(conn, "SELECT (value #>> '{}')::int FROM admin.settings "
                                                  "WHERE key = 'import.max_images'") or 30)
        for u in clean[:max_images]:
            asset_id = uuid7()
            await db.execute(
                conn, "INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, "
                      "bytes, sha256, status, analysis) VALUES (:id, :a, :u, 'image', 'listing', :key, 'application/octet-stream', "
                      "0, 'pending', 'uploaded', CAST(:an AS jsonb))",
                {"id": asset_id, "a": account_id, "u": ctx.actor.user_id, "key": original_key("listing", asset_id),
                 "an": db.jsonb({"import_source": u})})
            await emit(conn, ctx, event_type="media.import_requested", aggregate_type="media", aggregate_id=asset_id,
                       payload={"url": u})
            out.append({"asset_id": asset_id, "source": u, "status": "uploaded"})
    return out


# --- assistant ----------------------------------------------------------------------------------------------

async def assist(settings: Settings, ctx: RequestContext, *, listing_id: uuid.UUID | None = None,
                 draft: dict[str, Any] | None = None) -> dict[str, Any]:
    """Suggestions for a saved listing (by id) or for a draft being typed (same fields as create)."""
    async with db.transaction(ctx) as conn:
        if listing_id:
            row = await db.fetch_one(conn, "SELECT l.*, (SELECT count(*) FROM listing.listing_media m WHERE m.listing_id = l.id) "
                                           "AS photos FROM listing.listings l WHERE l.id = :id AND l.deleted_at IS NULL",
                                     {"id": listing_id})
            if row is None:
                raise NotFound("listing not found")
            if row["account_id"] != ctx.actor.account_id and not ctx.actor.has_staff("listings.read"):
                raise Forbidden("not your listing")
        else:
            row = dict(draft or {})
            row.setdefault("photos", 0)
        cat = await _category(conn, category_id=row.get("category_id"), path=None)
        if cat is None:
            raise ValidationFailed("choose a category first", code="category_required")
        tx, ui = await _ui_for(conn, cat["id"], row.get("transaction_type"))
        fitted = assistant.fit_to_schema(row.get("attributes") or {}, ui, sector=cat["sector_key"], locale=ctx.actor.locale)
        loc = None
        if row.get("location_id"):
            loc = await db.fetch_one(conn, "SELECT path::text AS path, name_i18n FROM geo.locations WHERE id = :id",
                                     {"id": row["location_id"]})
        insight = None
        if row.get("price_amount"):
            insight = await price_insight_for(conn, country=row.get("country_code") or ctx.country, category_path=cat["path"],
                                              tx=tx, sector=cat["sector_key"], location_path=loc["path"] if loc else None,
                                              attributes=fitted.attributes,
                                              price_eur_minor=await _to_eur_minor(conn, row["price_amount"],
                                                                                  row.get("price_currency") or "EUR"),
                                              exclude=listing_id)
        acct = await db.fetch_one(conn, "SELECT a.seller_type, bp.license_number FROM identity.accounts a LEFT JOIN "
                                        "identity.broker_profiles bp ON bp.account_id = a.id WHERE a.id = :a",
                                  {"a": ctx.actor.account_id})
    tips = assistant.review(sector=cat["sector_key"], locale=ctx.actor.locale, title=row.get("title"),
                            description=row.get("description"), photos=int(row.get("photos") or 0), fitted=fitted,
                            price_position=insight["position"] if insight else None,
                            seller_type=acct["seller_type"] if acct else None,
                            has_license=bool(acct and acct["license_number"]))
    place = _i18n(loc["name_i18n"], ctx.actor.locale) if loc else None
    return {
        "quality": assistant.quality_preview(tips),
        "tips": tips,
        "suggested_title": assistant.suggest_title(sector=cat["sector_key"], locale=ctx.actor.locale,
                                                   category_name=_i18n(cat["name_i18n"], ctx.actor.locale), tx=tx,
                                                   attrs=fitted.attributes, place=place, ui_tx=ui),
        "suggested_description": assistant.suggest_description(sector=cat["sector_key"], locale=ctx.actor.locale,
                                                               attrs=fitted.attributes, ui_tx=ui),
        "photo_checklist": assistant.PHOTO_CHECKLIST.get(cat["sector_key"], []),
        "price_insight": insight,
    }


# --- price insight & similar listings ----------------------------------------------------------------------

async def _to_eur_minor(conn: AsyncConnection, amount_minor: int, currency: str) -> int | None:
    if currency == "EUR":
        return int(amount_minor)
    rate = await db.fetch_val(conn, "SELECT rate FROM geo.fx_rates WHERE base = :c AND quote = 'EUR' "
                                    "ORDER BY as_of DESC LIMIT 1", {"c": currency})
    if rate is None:
        return None
    scale = Decimal(10) ** (minor_units("EUR") - minor_units(currency))
    return int(Decimal(amount_minor) * Decimal(str(rate)) * scale)


def position_of(value: float, p25: float, p75: float) -> str:
    """Below the 25th percentile → low, above the 75th → high, otherwise fair."""
    return "low" if value < p25 else "high" if value > p75 else "fair"


def percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        raise ValueError("empty")
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


COMPS_SQL = """
SELECT d.price_eur_minor::float8 AS price,
       nullif(d.card->'attributes'->>'area_m2', '')::float8 AS area,
       d.card->'attributes'->>'bedrooms' AS bedrooms,
       d.card->'attributes'->>'make' AS make, d.card->'attributes'->>'model' AS model,
       nullif(d.card->'attributes'->>'year', '')::int AS year
  FROM search.listing_documents d
 WHERE d.country_code = :cc AND d.category_path = CAST(:cat AS ltree) AND d.transaction_type = :tx
   AND d.price_eur_minor > 0 AND d.status = 'active'
   AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
   AND (CAST(:ex AS uuid) IS NULL OR d.listing_id <> :ex)
 ORDER BY d.published_at DESC NULLS LAST
 LIMIT 400
"""


def comps_stats(rows: list[dict[str, Any]], *, sector: str, attrs: dict[str, Any]) -> dict[str, Any] | None:
    """Pure: from raw comparables to {basis, median, p25, p75, count}. Real estate compares price per m²
    (same bedroom count ±1 when known); vehicles compare price for the same make/model, year ±2."""
    vals: list[float] = []
    basis = "price"
    if sector == "real_estate" and attrs.get("area_m2"):
        basis = "per_m2"
        b = attrs.get("bedrooms")
        for r in rows:
            if not r.get("area") or r["area"] <= 0:
                continue
            if b is not None and r.get("bedrooms") not in (None, "") and abs(int(r["bedrooms"]) - int(b)) > 1:
                continue
            vals.append(r["price"] / r["area"])
    elif sector == "vehicles" and attrs.get("make"):
        y = attrs.get("year")
        for r in rows:
            if r.get("make") != attrs["make"] or (attrs.get("model") and r.get("model") != attrs["model"]):
                continue
            if y and r.get("year") and abs(int(r["year"]) - int(y)) > 2:
                continue
            vals.append(r["price"])
    else:
        vals = [r["price"] for r in rows]
    if len(vals) < MIN_COMPS:
        return None
    vals.sort()
    # trim the extreme 5% each side so one typo listing does not move the band
    cut = len(vals) // 20
    core = vals[cut: len(vals) - cut] if cut else vals
    return {"basis": basis, "median": median(core), "p25": percentile(core, 0.25), "p75": percentile(core, 0.75),
            "count": len(vals)}


async def price_insight_for(conn: AsyncConnection, *, country: str, category_path: str, tx: str, sector: str,
                            location_path: str | None, attributes: dict[str, Any], price_eur_minor: int | None,
                            exclude: uuid.UUID | None = None) -> dict[str, Any] | None:
    """Widen the area step by step (district → city → region → country) until there are enough comparables."""
    scopes: list[str | None] = []
    if location_path:
        parts = location_path.split(".")
        scopes = [".".join(parts[:i]) for i in range(len(parts), 1, -1)]
    scopes.append(None)
    for scope in scopes:
        rows = await db.fetch_all(conn, COMPS_SQL, {"cc": country, "cat": category_path, "tx": tx, "loc": scope, "ex": exclude})
        stats = comps_stats(rows, sector=sector, attrs=attributes)
        if stats is None:
            continue
        out: dict[str, Any] = {**{k: round(v) if isinstance(v, float) else v for k, v in stats.items()},
                               "currency": "EUR", "unit": "minor", "area": scope}
        if price_eur_minor:
            mine = price_eur_minor / float(attributes["area_m2"]) if stats["basis"] == "per_m2" else float(price_eur_minor)
            out["position"] = position_of(mine, stats["p25"], stats["p75"])
            out["difference_pct"] = round(100 * (mine - stats["median"]) / stats["median"])
        if stats["basis"] == "per_m2":
            area = float(attributes["area_m2"])
            out["estimate"] = {"low": round(stats["p25"] * area), "mid": round(stats["median"] * area),
                               "high": round(stats["p75"] * area)}
        return out
    return None


async def price_estimate(ctx: RequestContext, *, category_id: uuid.UUID, tx: str, location_id: uuid.UUID | None,
                         attributes: dict[str, Any], price_amount: int | None, currency: str) -> dict[str, Any] | None:
    """The usual price range for this kind of listing in this area, before anything is saved."""
    async with db.transaction(ctx) as conn:
        cat = await db.fetch_one(conn, "SELECT path::text AS path, sector_key FROM catalog.categories WHERE id = :id",
                                 {"id": category_id})
        if cat is None:
            raise NotFound("category not found")
        loc = None
        if location_id:
            loc = await db.fetch_val(conn, "SELECT path::text FROM geo.locations WHERE id = :id", {"id": location_id})
        return await price_insight_for(
            conn, country=ctx.country, category_path=cat["path"], tx=tx, sector=cat["sector_key"], location_path=loc,
            attributes=attributes,
            price_eur_minor=await _to_eur_minor(conn, price_amount, currency) if price_amount else None)


async def price_insight(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any] | None:
    async with db.transaction(ctx) as conn:
        r = await db.fetch_one(
            conn, "SELECT l.id, l.country_code, l.transaction_type, l.attributes, l.price_eur_minor, l.sector_key, "
                  "c.path::text AS cat, loc.path::text AS loc FROM listing.listings l JOIN catalog.categories c "
                  "ON c.id = l.category_id LEFT JOIN geo.locations loc ON loc.id = l.location_id "
                  "WHERE l.id = :id AND l.deleted_at IS NULL AND (l.status IN ('active','reserved','under_offer') "
                  "OR (l.status IN ('draft','paused') AND l.account_id = :me))",
            {"id": listing_id, "me": ctx.actor.account_id})
        if r is None:
            raise NotFound("listing not found")
        return await price_insight_for(conn, country=r["country_code"], category_path=r["cat"], tx=r["transaction_type"],
                                       sector=r["sector_key"], location_path=r["loc"], attributes=r["attributes"] or {},
                                       price_eur_minor=r["price_eur_minor"], exclude=r["id"])


async def similar(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, limit: int = 8) -> list[dict[str, Any]]:
    async with db.transaction(ctx) as conn:
        r = await db.fetch_one(conn, "SELECT category_path, transaction_type, location_path, price_eur_minor, country_code "
                                     "FROM search.listing_documents WHERE listing_id = :id", {"id": listing_id})
        if r is None:
            return []
        area = ".".join(str(r["location_path"]).split(".")[:2]) if r["location_path"] else None
        rows = await db.fetch_all(
            conn, "SELECT card FROM search.listing_documents d WHERE d.country_code = :cc AND d.listing_id <> :id AND d.group_lead "
                  "AND d.category_path = CAST(:cat AS ltree) AND d.transaction_type = :tx AND d.status = 'active' "
                  "AND (CAST(:area AS text) IS NULL OR d.location_path <@ CAST(:area AS ltree)) "
                  "ORDER BY abs(coalesce(d.price_eur_minor, 0) - coalesce(CAST(:p AS bigint), 0)), d.trust_score DESC NULLS LAST "
                  "LIMIT :lim",
            {"cc": r["country_code"], "id": listing_id, "cat": str(r["category_path"]), "tx": r["transaction_type"],
             "area": area, "p": r["price_eur_minor"], "lim": limit})
    return [x["card"] for x in rows]
