"""Launch a country from the dashboard.

readiness(code)  — checklist of what the country still needs, each item linking to where to fix it.
launch(code, copy_from, sectors, go_live) — copies market setup from an existing country:
    sectors' launched countries, category availability, commission rules, promotion prices
    (converted with the latest exchange rate), country-specific homepage sections and feature-flag
    country lists; then marks the country ready or live.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, NotFound, ValidationFailed
from vendii.core.outbox import audit, emit


def _item(key: str, ok: bool, severity: str, fix: str | None, **params: Any) -> dict[str, Any]:
    return {"key": key, "ok": ok, "severity": severity, "fix": fix, "params": params}


async def readiness(conn: AsyncConnection, code: str) -> dict[str, Any]:
    c = await db.fetch_one(conn, "SELECT * FROM geo.countries WHERE code = :c", {"c": code})
    if c is None:
        raise NotFound("country not found")
    rate_ok = c["default_currency"] == "EUR" or bool(await db.fetch_val(
        conn, "SELECT 1 FROM geo.fx_rates WHERE base = :cur AND quote = 'EUR' AND as_of > current_date - 7",
        {"cur": c["default_currency"]}))
    locales = [c["default_locale"], *(c["supported_locales"] or [])]
    inactive_langs = [r["code"] for r in await db.fetch_all(
        conn, "SELECT code FROM i18n.languages WHERE code = ANY(:l) AND NOT is_active", {"l": list(dict.fromkeys(locales))})]
    regions = await db.fetch_val(conn, "SELECT count(*) FROM geo.locations WHERE country_code = :c AND level = 'region'", {"c": code})
    cities = await db.fetch_val(conn, "SELECT count(*) FROM geo.locations WHERE country_code = :c AND level = 'city'", {"c": code})
    sectors = await db.fetch_val(conn, "SELECT count(*) FROM catalog.sectors WHERE is_active AND :c = ANY(launched_countries)",
                                 {"c": code})
    commission = await db.fetch_val(conn, "SELECT count(*) FROM payment.commission_rules WHERE country_code = :c "
                                          "OR country_code IS NULL", {"c": code})
    prices = await db.fetch_val(conn, "SELECT count(*) FROM ads.package_prices WHERE country_code = :c", {"c": code})
    staff = await db.fetch_val(conn, "SELECT count(*) FROM admin.staff_members WHERE country_scope IS NULL "
                                     "OR :c = ANY(country_scope)", {"c": code})
    items = [
        _item("currency_rate", rate_ok, "blocker", "fx_rates", currency=c["default_currency"]),
        _item("languages_active", not inactive_langs, "blocker", "languages", missing=inactive_langs),
        _item("locations", regions > 0 and cities > 0, "blocker", "locations", regions=regions, cities=cities),
        _item("sectors", sectors > 0, "blocker", "sectors", count=sectors),
        _item("phone_prefix", bool(c["phone_prefix"]), "blocker", "countries"),
        _item("commission_rules", commission > 0, "warning", "commission_rules", count=commission),
        _item("promotion_prices", prices > 0, "warning", "ad_package_prices", count=prices),
        _item("whatsapp_locale", bool(c["whatsapp_locale"]), "warning", "countries"),
        _item("domain", bool(c["domain"]), "warning", "countries"),
        _item("staff", staff > 0, "warning", "staff_members", count=staff),
    ]
    blockers = [i["key"] for i in items if not i["ok"] and i["severity"] == "blocker"]
    return {"code": code, "launch_status": c["launch_status"], "is_active": c["is_active"],
            "ready": not blockers, "blockers": blockers, "items": items}


def convert(amount: int | None, rate: Decimal | None) -> int | None:
    """Minor units in the source currency → target currency, rounded to a 'nice' number (pure)."""
    if amount is None or rate is None:
        return amount
    raw = Decimal(amount) * rate
    step = Decimal(100) if raw >= 10_000 else Decimal(10) if raw >= 1_000 else Decimal(1)
    return int((raw / step).quantize(Decimal(1)) * step)


async def _rate(conn: AsyncConnection, src: str, dst: str) -> Decimal | None:
    """src → dst through EUR using the latest known rates (EUR→X stored as base EUR? both directions handled)."""
    if src == dst:
        return Decimal(1)

    async def to_eur(cur: str) -> Decimal | None:
        if cur == "EUR":
            return Decimal(1)
        v = await db.fetch_val(conn, "SELECT rate FROM geo.fx_rates WHERE base = :c AND quote = 'EUR' "
                                     "ORDER BY as_of DESC LIMIT 1", {"c": cur})
        return Decimal(str(v)) if v is not None else None

    a, b = await to_eur(src), await to_eur(dst)
    return a / b if a is not None and b else None


async def launch(conn: AsyncConnection, ctx: RequestContext, code: str, *, copy_from: str | None,
                 sectors: list[str] | None, go_live: bool) -> dict[str, Any]:
    target = await db.fetch_one(conn, "SELECT * FROM geo.countries WHERE code = :c FOR UPDATE", {"c": code})
    if target is None:
        raise NotFound("country not found")
    copied: dict[str, int] = {}
    if copy_from:
        if copy_from == code:
            raise ValidationFailed("choose a different country to copy from", code="same_country")
        src = await db.fetch_one(conn, "SELECT * FROM geo.countries WHERE code = :c", {"c": copy_from})
        if src is None:
            raise NotFound("source country not found")
        rate = await _rate(conn, src["default_currency"], target["default_currency"])

        copied["sectors"] = await db.execute(
            conn, "UPDATE catalog.sectors SET launched_countries = array_append(launched_countries, CAST(:c AS bpchar)) "
                  "WHERE :src = ANY(launched_countries) AND NOT (:c = ANY(launched_countries)) "
                  "AND (CAST(:only AS text[]) IS NULL OR key = ANY(CAST(:only AS text[])))",
            {"c": code, "src": copy_from, "only": sectors})
        copied["categories"] = await db.execute(
            conn, "UPDATE catalog.categories SET allowed_countries = array_append(allowed_countries, CAST(:c AS bpchar)) "
                  "WHERE allowed_countries IS NOT NULL AND :src = ANY(allowed_countries) AND NOT (:c = ANY(allowed_countries))",
            {"c": code, "src": copy_from})
        rules = await db.fetch_all(conn, "SELECT * FROM payment.commission_rules WHERE country_code = :src "
                                         "AND (active_to IS NULL OR active_to > now())", {"src": copy_from})
        exists = await db.fetch_val(conn, "SELECT count(*) FROM payment.commission_rules WHERE country_code = :c", {"c": code})
        if not exists:
            for r in rules:
                await db.execute(
                    conn, "INSERT INTO payment.commission_rules (country_code, sector_key, transaction_type, rate_bps, "
                          "fixed_amount, min_amount, max_amount, currency, payer) VALUES (:c, :s, :t, :bps, :fx, :mn, :mx, :cur, :p)",
                    {"c": code, "s": r["sector_key"], "t": r["transaction_type"], "bps": r["rate_bps"],
                     "fx": convert(r["fixed_amount"], rate) or 0, "mn": convert(r["min_amount"], rate),
                     "mx": convert(r["max_amount"], rate), "cur": target["default_currency"], "p": r["payer"]})
            copied["commission_rules"] = len(rules)
        prices = await db.fetch_all(conn, "SELECT * FROM ads.package_prices WHERE country_code = :src "
                                          "AND location_id IS NULL AND (active_to IS NULL OR active_to > now())", {"src": copy_from})
        if not await db.fetch_val(conn, "SELECT count(*) FROM ads.package_prices WHERE country_code = :c", {"c": code}):
            for p in prices:
                await db.execute(conn, "INSERT INTO ads.package_prices (package_id, country_code, sector_key, category_id, "
                                       "amount, currency) VALUES (:pk, :c, :s, :cat, :a, :cur)",
                                 {"pk": p["package_id"], "c": code, "s": p["sector_key"], "cat": p["category_id"],
                                  "a": convert(p["amount"], rate), "cur": target["default_currency"]})
            copied["promotion_prices"] = len(prices)
        copied["homepage_sections"] = await db.execute(
            conn, "INSERT INTO admin.homepage_sections (key, kind, config, country_code, locale, audience, sort_order, is_active) "
                  "SELECT key, kind, config, :c, locale, audience, sort_order, is_active FROM admin.homepage_sections "
                  "WHERE country_code = :src ON CONFLICT DO NOTHING", {"c": code, "src": copy_from})
        copied["feature_flags"] = await db.execute(
            conn, "UPDATE admin.feature_flags SET rules = jsonb_set(rules, '{countries}', (rules->'countries') || "
                  "to_jsonb(CAST(:c AS text))) WHERE rules ? 'countries' AND rules->'countries' ? :src "
                  "AND NOT (rules->'countries' ? :c)", {"c": code, "src": copy_from})
        if rate is None and src["default_currency"] != target["default_currency"]:
            copied["warning_no_rate"] = 1
    elif sectors:
        copied["sectors"] = await db.execute(
            conn, "UPDATE catalog.sectors SET launched_countries = array_append(launched_countries, CAST(:c AS bpchar)) "
                  "WHERE key = ANY(CAST(:only AS text[])) AND NOT (:c = ANY(launched_countries))", {"c": code, "only": sectors})

    # Activate the country's languages so its users can read the site.
    await db.execute(conn, "UPDATE i18n.languages SET is_active = true WHERE code = ANY(:l)",
                     {"l": list(dict.fromkeys([target["default_locale"], *(target["supported_locales"] or [])]))})
    state = await readiness(conn, code)
    if go_live:
        if not state["ready"]:
            raise Conflict("this country is not ready yet", code="not_ready", details={"blockers": state["blockers"]})
        await db.execute(conn, "UPDATE geo.countries SET is_active = true, launch_status = 'live', "
                               "launched_at = coalesce(launched_at, now()) WHERE code = :c", {"c": code})
    else:
        await db.execute(conn, "UPDATE geo.countries SET launch_status = CASE WHEN :r THEN 'ready' ELSE 'draft' END "
                               "WHERE code = :c AND launch_status <> 'live'", {"c": code, "r": state["ready"]})
    await audit(conn, ctx, action="admin.countries.launch", target_type="countries", target_id=None,
                after={"code": code, "copy_from": copy_from, "go_live": go_live, "copied": copied})
    await emit(conn, ctx, event_type="geo.country_launched" if go_live else "geo.country_prepared",
               aggregate_type="country", aggregate_id=await db.fetch_val(conn, "SELECT core.uuid_v7()"),
               payload={"code": code, "copied": copied})
    from vendii.core.country import invalidate

    invalidate()
    return {"copied": copied, "readiness": await readiness(conn, code),
            "launch_status": await db.fetch_val(conn, "SELECT launch_status FROM geo.countries WHERE code = :c", {"c": code})}
