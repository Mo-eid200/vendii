"""Ad slots: house banners chosen by weight and targeting, or Google AdSense, per placement."""

from __future__ import annotations

import random
import uuid
from typing import Any

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import NotFound


def _loc(v: dict[str, str] | None, locale: str) -> str:
    v = v or {}
    return v.get(locale) or v.get("en") or next(iter(v.values()), "")


def pick_weighted(rows: list[dict[str, Any]], k: int, rnd: random.Random | None = None) -> list[dict[str, Any]]:
    """Weighted sampling without replacement (higher weight → shown more often)."""
    rnd = rnd or random.SystemRandom()
    pool = list(rows)
    out: list[dict[str, Any]] = []
    while pool and len(out) < k:
        total = sum(max(1, int(r["weight"])) for r in pool)
        x = rnd.uniform(0, total)
        acc = 0.0
        for i, r in enumerate(pool):
            acc += max(1, int(r["weight"]))
            if x <= acc:
                out.append(pool.pop(i))
                break
    return out


async def slots(ctx: RequestContext, page: str, sector: str | None) -> list[dict[str, Any]]:
    locale = ctx.actor.locale
    async with db.read_only() as conn:
        places = await db.fetch_all(
            conn, "SELECT key, format, sizes, max_items, every_n, source, google_client, google_slot FROM ads.placements "
                  "WHERE is_active AND page = :p AND source <> 'off' AND (sector_key IS NULL OR sector_key = :s) "
                  "AND (countries = '{}' OR :c = ANY(countries)) ORDER BY key", {"p": page, "s": sector, "c": ctx.country})
        out = []
        for pl in places:
            banners: list[dict[str, Any]] = []
            if pl["source"] in {"house", "house_then_google"}:
                rows = await db.fetch_all(
                    conn, "SELECT id, kind, title_i18n, body_i18n, cta_i18n, image_url, image_mobile_url, alt_text, link_url, tone, sponsor, weight "
                          "FROM ads.house_banners WHERE placement_key = :k AND is_active AND starts_at <= now() "
                          "AND (ends_at IS NULL OR ends_at > now()) AND (countries = '{}' OR :c = ANY(countries)) "
                          "AND (locales = '{}' OR :l = ANY(locales)) AND (sectors = '{}' OR :s = ANY(sectors))",
                    {"k": pl["key"], "c": ctx.country, "l": locale, "s": sector})
                banners = [{
                    "id": b["id"], "kind": b["kind"], "image_mobile_url": b["image_mobile_url"], "alt": b["alt_text"] or "",
                    "title": _loc(b["title_i18n"], locale), "body": _loc(b["body_i18n"], locale),
                    "cta": _loc(b["cta_i18n"], locale), "image_url": b["image_url"], "tone": b["tone"],
                    "sponsor": b["sponsor"], "href": f"/v1/ads/c/{b['id']}", "internal": b["link_url"].startswith("/"),
                } for b in pick_weighted(rows, int(pl["max_items"]))]
            google = None
            if pl["google_client"] and pl["google_slot"] and (
                    pl["source"] == "google" or (pl["source"] == "house_then_google" and not banners)):
                google = {"client": pl["google_client"], "slot": pl["google_slot"]}
            if banners or google:
                out.append({"key": pl["key"], "format": pl["format"], "every_n": pl["every_n"], "sizes": pl["sizes"],
                            "banners": banners, "google": google})
    return out


async def click(banner_id: uuid.UUID) -> str:
    async with db.engine().begin() as conn:
        url = await db.fetch_val(conn, "UPDATE ads.house_banners SET clicks = clicks + 1 WHERE id = :id AND is_active "
                                       "RETURNING link_url", {"id": banner_id})
    if not url:
        raise NotFound("this ad has ended")
    return str(url)


async def seen(ids: list[uuid.UUID]) -> None:
    if ids:
        async with db.engine().begin() as conn:
            await db.execute(conn, "UPDATE ads.house_banners SET impressions = impressions + 1 WHERE id = ANY(:ids)",
                             {"ids": ids[:10]})
