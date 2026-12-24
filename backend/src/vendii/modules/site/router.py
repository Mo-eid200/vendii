"""Public endpoints that make dashboard changes visible on the website without a deploy:
site config (languages, flags, public settings), homepage sections, and text overrides."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response

from vendii.core import db
from vendii.core.deps import Ctx, SettingsDep
from vendii.core.i18n import pick
from vendii.modules.site import landing as property_pages
from vendii.modules.site.flags import enabled

router = APIRouter(tags=["site"])

PUBLIC_SETTINGS = {"listing.max_images", "messaging.max_message_chars", "booking.hold_minutes",
                   "site.support_email", "site.support_phone", "site.social_links", "site.announcement",
                   "site.default_theme", "ads.label_sponsored", "promotions.max_ribbons",
                   "legal.company_name", "legal.company_nipt", "legal.company_address", "legal.privacy_email",
                   "legal.terms_version", "legal.updated_at"}


@router.get("/v1/site/config")
async def config(ctx: Ctx, response: Response) -> dict[str, Any]:
    country = ctx.country
    async with db.read_only() as conn:
        flags = await db.fetch_all(conn, "SELECT key, enabled, rules FROM admin.feature_flags")
        settings = await db.fetch_all(conn, "SELECT key, value FROM admin.settings WHERE key = ANY(:k)",
                                      {"k": sorted(PUBLIC_SETTINGS)})
        languages = await db.fetch_all(conn, "SELECT code, name_native, direction, is_default FROM i18n.languages "
                                             "WHERE is_active ORDER BY sort_order")
        sectors = await db.fetch_all(conn, "SELECT key, name_i18n, icon FROM catalog.sectors WHERE is_active "
                                           "AND (launched_countries = '{}' OR :c = ANY(launched_countries)) ORDER BY sort_order",
                                     {"c": country})
        currency = await db.fetch_val(conn, "SELECT default_currency FROM geo.countries WHERE code = :c", {"c": country})
    acc = str(ctx.actor.account_id) if ctx.actor.account_id else None
    response.headers["Cache-Control"] = "private, max-age=30" if acc else "public, max-age=30"
    return {
        "country": country,
        "currency": currency,
        "flags": {f["key"]: enabled(f["key"], f["enabled"], f["rules"], country=country, account_id=acc) for f in flags},
        "settings": {s["key"]: s["value"] for s in settings},
        "languages": languages,
        "sectors": [{**s, "name": pick(s["name_i18n"], ctx.actor.locale)} for s in sectors],
    }


@router.get("/v1/i18n/{locale}/strings")
async def strings(locale: str, response: Response) -> dict[str, dict[str, str]]:
    """Approved text overrides from the dashboard, as {namespace: {key: value}}. Keys with dots
    nest further on the client (e.g. sort.newest)."""
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, "SELECT namespace, key, value FROM i18n.ui_strings WHERE locale = :l "
                                        "AND status = 'approved'", {"l": locale[:10]})
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        out.setdefault(r["namespace"], {})[r["key"]] = r["value"]
    response.headers["Cache-Control"] = "public, max-age=60"
    return out


@router.get("/v1/site/homepage")
async def homepage(request: Request, ctx: Ctx, settings: SettingsDep, response: Response) -> dict[str, Any]:
    country = ctx.country
    from vendii.modules.search.router import run_search

    locale = ctx.actor.locale
    now = datetime.now(UTC)
    async with db.read_only() as conn:
        sections = await db.fetch_all(
            conn,
            "SELECT id, key, kind, config, sort_order FROM admin.homepage_sections WHERE is_active "
            "AND (country_code IS NULL OR country_code = :c) AND (locale IS NULL OR locale = :l) "
            "AND (visible_from IS NULL OR visible_from <= :now) AND (visible_to IS NULL OR visible_to > :now) "
            "ORDER BY sort_order, key", {"c": country, "l": locale, "now": now})
        out = []
        for s in sections:
            cfg = s["config"] or {}
            block: dict[str, Any] = {"key": s["key"], "kind": s["kind"], "title": pick(cfg.get("title"), locale),
                                     "subtitle": pick(cfg.get("subtitle"), locale)}
            if s["kind"] == "listing_rail":
                params = {k: str(v) for k, v in (cfg.get("query") or {}).items()}
                result = await run_search(
                    settings, params, country=country, q=params.get("q"), sector=params.get("sector"),
                    category=params.get("category"), tx=params.get("tx"), location=params.get("location"),
                    price_min=params.get("price_min"), price_max=params.get("price_max"),
                    currency=params.get("currency", "EUR"), near=None, bbox=None,
                    sort=cfg.get("sort", "newest"), limit_=min(int(cfg.get("limit", 8)), 24), cursor=None)
                block.update(items=result["items"], more_query={**params, "sort": cfg.get("sort", "newest")})
            elif s["kind"] == "category_grid":
                rows = await db.fetch_all(
                    conn, "SELECT c.id, c.path::text AS path, c.name_i18n, c.icon, c.sector_key FROM catalog.categories c "
                          "JOIN catalog.sectors s ON s.key = c.sector_key AND s.is_active WHERE c.is_active "
                          "AND (CAST(:sector AS text) IS NULL OR c.sector_key = :sector) AND c.depth = :depth "
                          "ORDER BY c.sector_key, c.sort_order LIMIT 24",
                    {"sector": cfg.get("sector"), "depth": int(cfg.get("depth", 2))})
                block["categories"] = [{**r, "name": pick(r["name_i18n"], locale)} for r in rows]
            elif s["kind"] == "location_grid":
                rows = await db.fetch_all(
                    conn, "SELECT id, path::text AS path, name_i18n, level FROM geo.locations WHERE country_code = :c "
                          "AND is_active AND is_popular ORDER BY sort_order, path LIMIT :n",
                    {"c": country, "n": min(int(cfg.get("limit", 8)), 24)})
                block["locations"] = [{**r, "name": pick(r["name_i18n"], locale)} for r in rows]
            elif s["kind"] in {"hero", "banner_slot", "search_suggestions"}:
                block["config"] = {k: (pick(v, locale) if isinstance(v, dict) and "en" in v else v) for k, v in cfg.items()}
            out.append(block)
    response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=120"
    return {"sections": out}


@router.get("/v1/site/landing")
async def landing(ctx: Ctx, response: Response,
                  path: Annotated[str, Query(max_length=200, pattern=r"^[a-z0-9-]+(/[a-z0-9-]+){0,4}$",
                                             description="for-rent/apartments/tirana, or for vehicles "
                                                         "for-sale/cars/bmw/tirana")],
                  sector: Annotated[Literal["real_estate", "vehicles"], Query()] = "real_estate") -> dict[str, Any]:
    """A landing page of property or vehicles: deal, type (a vehicle also its make) and place from the URL, how
    many live listings, the usual price (property: also per m²), and links to the neighbouring pages. 404 for
    combinations that do not exist."""
    async with db.read_only() as conn:
        out = await property_pages.landing(conn, country=ctx.country, locale=ctx.actor.locale,
                                           segments=path.split("/"), sector=sector)
    response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=900"
    return out


@router.get("/v1/site/sitemap", include_in_schema=False)
async def sitemap(ctx: Ctx, response: Response) -> dict[str, Any]:
    """What search engines should find: every live listing (grouped items once), sellers with live listings,
    the sectors, and the property landing pages with enough listings. The website turns it into sitemap.xml
    with every language."""
    async with db.read_only() as conn:
        landings = await property_pages.sitemap_landings(conn, ctx.country)
        vehicle_landings = await property_pages.sitemap_landings(conn, ctx.country, "vehicles")
        listings = await db.fetch_all(conn, """
            SELECT l.public_code AS code, greatest(l.updated_at, l.published_at) AS updated_at
              FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id
             WHERE d.status = 'active' AND d.group_lead
             ORDER BY l.published_at DESC NULLS LAST LIMIT 40000""")
        sellers = await db.fetch_all(conn, """
            SELECT coalesce(a.handle, a.id::text) AS handle, max(l.updated_at) AS updated_at
              FROM identity.accounts a JOIN listing.listings l ON l.account_id = a.id
             WHERE l.status = 'active' AND l.deleted_at IS NULL AND a.status <> 'closed'
             GROUP BY a.id ORDER BY max(l.updated_at) DESC LIMIT 5000""")
        sectors = await db.fetch_all(conn, "SELECT key FROM catalog.sectors WHERE is_active ORDER BY sort_order")
        projects = await db.fetch_all(conn, """
            SELECT p.slug, p.updated_at FROM listing.projects p JOIN identity.accounts a ON a.id = p.account_id
             WHERE p.status = 'published' AND a.status = 'active' ORDER BY p.updated_at DESC LIMIT 5000""")
    response.headers["Cache-Control"] = "public, max-age=900"
    return {"listings": [dict(r) for r in listings], "sellers": [dict(r) for r in sellers],
            "sectors": [r["key"] for r in sectors], "landings": landings,
            "vehicle_landings": vehicle_landings, "projects": [dict(r) for r in projects]}
