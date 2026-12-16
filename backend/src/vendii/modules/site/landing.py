"""Property landing pages: /property/{deal}[/{type}][/{city}[/{area}]] (e.g. /property/for-rent/apartments/tirana).

Every combination of deal, property type and place that has live listings gets a stable, indexable page with
its own figures (how many, the usual price and price per m²) and links to the neighbouring pages. The URL uses
the slugs the catalog and the location tree already have, with hyphens instead of underscores.

The pure functions (`segment`, `landing_paths`, `listing_crumbs_from`) carry the rules; the SQL only counts.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from vendii.core import db
from vendii.core.errors import NotFound
from vendii.core.i18n import pick

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

SECTOR = "real_estate"
DEALS: dict[str, str] = {"for-sale": "sale", "for-rent": "rent_long", "short-stay": "rent_short"}
TX_DEAL = {v: k for k, v in DEALS.items()}
# The price figures only mix like with like: a sale price, a monthly rent, a nightly rate.
PERIODS: dict[str, tuple[str | None, ...]] = {"sale": (None, "once"), "rent_long": ("month",), "rent_short": ("night",)}
MIN_INDEXABLE = 3      # fewer live listings than this: the page still works but asks search engines not to index it
MIN_STATS = 5          # fewer priced listings than this: no price figures (one listing is not "the usual price")
MAX_SITEMAP = 5000


def segment(slug: str) -> str:
    """Catalog and location slugs use underscores; URLs use hyphens."""
    return slug.replace("_", "-")


def unsegment(seg: str) -> str:
    return seg.lower().replace("-", "_")


# --- reference data ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Cat:
    path: str
    slug: str
    depth: int
    names: Mapping[str, str]
    txs: frozenset[str]          # transaction types this category (or any category under it) allows
    leaf: bool = True            # a group such as "residential" is not a leaf


@dataclass(frozen=True)
class Place:
    path: str
    slug: str
    level: str                   # "city" or the level of a place directly under a city
    names: Mapping[str, str]
    city_path: str | None        # for a place under a city


CATS_SQL = """
SELECT c.path::text AS path, c.slug, c.depth, c.name_i18n, c.is_leaf,
       coalesce((SELECT array_agg(DISTINCT t.transaction_type) FROM catalog.categories d
                   JOIN catalog.category_transaction_types t ON t.category_id = d.id
                  WHERE d.path <@ c.path AND d.is_active), '{}') AS txs
  FROM catalog.categories c
 WHERE c.sector_key = :sector AND c.is_active AND c.depth BETWEEN 2 AND 3
 ORDER BY c.depth, c.sort_order, c.slug
"""

PLACES_SQL = """
SELECT l.path::text AS path, l.slug, l.level, l.name_i18n, NULL::text AS city_path, l.sort_order
  FROM geo.locations l
 WHERE l.country_code = :cc AND l.is_active AND l.level = 'city'
UNION ALL
SELECT ch.path::text, ch.slug, ch.level, ch.name_i18n, p.path::text, ch.sort_order
  FROM geo.locations ch JOIN geo.locations p ON p.id = ch.parent_id AND p.level = 'city'
 WHERE ch.country_code = :cc AND ch.is_active AND p.is_active
 ORDER BY 6, 1
"""


async def reference(conn: AsyncConnection, country: str) -> tuple[list[Cat], list[Place]]:
    cats = [Cat(r["path"], r["slug"], r["depth"], r["name_i18n"] or {}, frozenset(r["txs"] or ()), bool(r["is_leaf"]))
            for r in await db.fetch_all(conn, CATS_SQL, {"sector": SECTOR})]
    places = [Place(r["path"], r["slug"], r["level"], r["name_i18n"] or {}, r["city_path"])
              for r in await db.fetch_all(conn, PLACES_SQL, {"cc": country})]
    return cats, places


# --- resolving a URL ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Resolved:
    deal: str
    tx: str
    cat: Cat | None
    city: Place | None
    area: Place | None

    @property
    def place(self) -> Place | None:
        return self.area or self.city

    @property
    def category_path(self) -> str:
        return self.cat.path if self.cat else SECTOR

    @property
    def location_path(self) -> str | None:
        return self.place.path if self.place else None

    @property
    def path(self) -> str:
        return build_path(self.deal, self.cat, self.city, self.area)


def build_path(deal: str, cat: Cat | None, city: Place | None, area: Place | None) -> str:
    parts = [deal]
    if cat:
        parts.append(segment(cat.slug))
    if city:
        parts.append(segment(city.slug))
        if area:
            parts.append(segment(area.slug))
    return "/".join(parts)


def resolve(segments: list[str], cats: Iterable[Cat], places: Iterable[Place]) -> Resolved:
    """deal / [type] / [city [/ area]] → what it means. Anything unknown, out of order, or a type that does
    not offer this deal is a 404, so a page exists only for combinations the catalog allows."""
    segs = [s for s in segments if s]
    if not segs or len(segs) > 4 or segs[0] not in DEALS:
        raise NotFound("page not found")
    deal, tx = segs[0], DEALS[segs[0]]
    by_slug = {c.slug: c for c in cats}
    cities = {p.slug: p for p in places if p.city_path is None}
    rest = [unsegment(s) for s in segs[1:]]
    cat = city = area = None
    if rest and rest[0] in by_slug:
        cat = by_slug[rest.pop(0)]
        if tx not in cat.txs:
            raise NotFound("page not found")
    if rest:
        city = cities.get(rest.pop(0))
        if city is None:
            raise NotFound("page not found")
    if rest:
        slug = rest.pop(0)
        area = next((p for p in places if p.city_path == city.path and p.slug == slug), None) if city else None
        if area is None:
            raise NotFound("page not found")
    if rest:
        raise NotFound("page not found")
    return Resolved(deal, tx, cat, city, area)


# --- figures -------------------------------------------------------------------------------------------------

SCOPE = """
  FROM search.listing_documents d
 WHERE d.status = 'active' AND d.group_lead AND d.country_code = :cc AND d.sector_key = 'real_estate'
"""

STATS_SQL = """
WITH s AS (
  SELECT d.price_eur_minor::float8 AS price,
         coalesce(nullif(d.card->'attributes'->>'area_m2', ''), nullif(d.card->'attributes'->>'land_area_m2', ''))::float8 AS area,
         d.price_period, d.updated_at
""" + SCOPE + """
   AND d.transaction_type = :tx AND d.category_path <@ CAST(:cat AS ltree)
   AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
), p AS (
  SELECT price, area FROM s
   WHERE price > 0 AND (price_period IS NULL OR price_period = ANY(string_to_array(:periods, ',')))
)
SELECT (SELECT count(*) FROM s) AS count, (SELECT max(updated_at) FROM s) AS updated_at,
       (SELECT count(*) FROM p) AS priced,
       (SELECT percentile_cont(ARRAY[0.25, 0.5, 0.75]) WITHIN GROUP (ORDER BY price) FROM p) AS price_q,
       (SELECT count(*) FROM p WHERE area > 0) AS with_area,
       (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY price / area) FROM p WHERE area > 0) AS per_m2
"""

# Places one level below the page's place (cities for the country, areas for a city; an area page lists its
# city's other areas), for this deal and type.
PLACES_COUNT_SQL = """
SELECT subpath(d.location_path, 0, :lvl)::text AS path, count(*) AS n
""" + SCOPE + """
   AND d.transaction_type = :tx AND d.category_path <@ CAST(:cat AS ltree)
   AND nlevel(d.location_path) >= :lvl
   AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
 GROUP BY 1
"""

TYPES_COUNT_SQL = """
SELECT d.category_path::text AS path, count(*) AS n
""" + SCOPE + """
   AND d.transaction_type = :tx
   AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
 GROUP BY 1
"""

DEALS_COUNT_SQL = """
SELECT d.transaction_type AS tx, count(*) AS n
""" + SCOPE + """
   AND d.category_path <@ CAST(:cat AS ltree)
   AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
 GROUP BY 1
"""


def price_stats(row: Mapping[str, Any] | None, tx: str) -> dict[str, Any] | None:
    """Pure: the stats row → what the page shows, or None when there are too few priced listings."""
    if not row or int(row.get("priced") or 0) < MIN_STATS or not row.get("price_q"):
        return None
    q25, q50, q75 = (round(float(x)) for x in row["price_q"])
    out: dict[str, Any] = {"currency": "EUR", "unit": "minor", "period": PERIODS[tx][-1], "count": int(row["priced"]),
                           "p25": q25, "median": q50, "p75": q75}
    if int(row.get("with_area") or 0) >= MIN_STATS and row.get("per_m2"):
        out["per_m2_median"] = round(float(row["per_m2"]))
    return out


def roll_up(counts: Iterable[Mapping[str, Any]], key: str = "path") -> dict[str, int]:
    out: dict[str, int] = {}
    for r in counts:
        out[r[key]] = out.get(r[key], 0) + int(r["n"])
    return out


def type_counts(rows: Iterable[Mapping[str, Any]], cats: Iterable[Cat]) -> dict[str, int]:
    """Leaf-level counts → counts for every listed category (a parent counts what is under it)."""
    leaf = roll_up(rows)
    return {c.path: sum(n for p, n in leaf.items() if p == c.path or p.startswith(c.path + ".")) for c in cats}


async def landing(conn: AsyncConnection, *, country: str, locale: str, segments: list[str]) -> dict[str, Any]:
    cats, places = await reference(conn, country)
    r = resolve(segments, cats, places)
    base = {"cc": country, "tx": r.tx, "cat": r.category_path, "loc": r.location_path}
    st = await db.fetch_one(conn, STATS_SQL, {**base, "periods": ",".join(p for p in PERIODS[r.tx] if p)})
    count = int((st or {}).get("count") or 0)

    # Neighbouring places: below the city (or the city's other areas), or the cities.
    if r.city is None:
        lvl, scope, options = 3, None, [p for p in places if p.city_path is None]
    else:
        lvl, scope, options = r.city.path.count(".") + 2, r.city.path, [p for p in places if p.city_path == r.city.path]
    by_place = roll_up(await db.fetch_all(conn, PLACES_COUNT_SQL, {**base, "loc": scope, "lvl": lvl}))
    place_links: list[dict[str, Any]] = [{"name": pick(p.names, locale), "slug": p.slug, "count": by_place.get(p.path, 0),
                    "path": build_path(r.deal, r.cat, r.city or p, p if r.city else None),
                    "current": r.place is not None and p.path == r.place.path}
                   for p in options if by_place.get(p.path, 0) > 0]
    place_links.sort(key=lambda x: (-x["count"], x["name"]))

    by_type = type_counts(await db.fetch_all(conn, TYPES_COUNT_SQL, base), cats)
    type_links = [{"name": pick(c.names, locale), "slug": c.slug, "depth": c.depth, "leaf": c.leaf,
                   "count": by_type.get(c.path, 0),
                   "path": build_path(r.deal, c, r.city, r.area), "current": r.cat is not None and c.path == r.cat.path}
                  for c in cats if r.tx in c.txs and by_type.get(c.path, 0) > 0]

    by_deal = roll_up(await db.fetch_all(conn, DEALS_COUNT_SQL, base), key="tx")
    deal_links = [{"deal": d, "tx": tx, "count": by_deal.get(tx, 0), "path": build_path(d, r.cat, r.city, r.area),
                   "current": d == r.deal}
                  for d, tx in DEALS.items() if (r.cat is None or tx in r.cat.txs) and (by_deal.get(tx, 0) > 0 or d == r.deal)]

    def ref(x: Cat | Place | None) -> dict[str, Any] | None:
        if x is None:
            return None
        out: dict[str, Any] = {"path": x.path, "slug": x.slug, "name": pick(x.names, locale)}
        if isinstance(x, Cat):
            out.update(depth=x.depth, leaf=x.leaf)
        return out

    return {
        "path": r.path,
        "deal": r.deal, "tx": r.tx,
        "category": ref(r.cat), "city": ref(r.city), "area": ref(r.area),
        "search": {k: v for k, v in {"sector": SECTOR, "tx": r.tx, "category": r.category_path if r.cat else None,
                                     "location": r.location_path}.items() if v},
        "count": count,
        "indexable": count >= MIN_INDEXABLE,
        "updated_at": (st or {}).get("updated_at"),
        "stats": price_stats(st, r.tx),
        "places": place_links, "types": type_links, "deals": deal_links,
        "breadcrumbs": crumbs(r, locale),
    }


def crumbs(r: Resolved, locale: str) -> list[dict[str, Any]]:
    """deal → type → city → area, each a landing page. The page itself is the last item."""
    out: list[dict[str, Any]] = [{"kind": "deal", "deal": r.deal, "path": build_path(r.deal, None, None, None)}]
    if r.cat:
        out.append({"kind": "type", "name": pick(r.cat.names, locale), "leaf": r.cat.leaf,
                    "path": build_path(r.deal, r.cat, None, None)})
    if r.city:
        out.append({"kind": "city", "name": pick(r.city.names, locale), "path": build_path(r.deal, r.cat, r.city, None)})
    if r.area:
        out.append({"kind": "area", "name": pick(r.area.names, locale), "path": r.path})
    return out


def listing_crumbs_from(*, tx: str, category_path: str, location_path: str | None, cats: Iterable[Cat],
                        places: Iterable[Place], locale: str) -> list[dict[str, Any]]:
    """Pure: the landing pages a listing belongs to, for its breadcrumb (the most specific type: the leaf)."""
    deal = TX_DEAL.get(tx)
    if deal is None or not category_path.startswith(SECTOR + "."):
        return []
    cat = next((c for c in cats if c.path == category_path), None)
    if cat is None:  # a deeper category than the pages go: use its nearest listed parent
        cat = max((c for c in cats if category_path.startswith(c.path + ".")), key=lambda c: c.depth, default=None)
    if cat is not None and tx not in cat.txs:
        cat = None
    plist = list(places)
    city = area = None
    if location_path:
        city = next((p for p in plist if p.city_path is None and (location_path == p.path
                                                                  or location_path.startswith(p.path + "."))), None)
        if city is not None:
            area = next((p for p in plist if p.city_path == city.path and (location_path == p.path
                                                                           or location_path.startswith(p.path + "."))),
                        None)
    return crumbs(Resolved(deal, tx, cat, city, area), locale)


async def listing_crumbs(conn: AsyncConnection, *, country: str, locale: str, tx: str, category_path: str,
                         location_path: str | None) -> list[dict[str, Any]]:
    if not category_path.startswith(SECTOR + "."):
        return []
    cats, places = await reference(conn, country)
    return listing_crumbs_from(tx=tx, category_path=category_path, location_path=location_path, cats=cats,
                               places=places, locale=locale)


# --- sitemap -------------------------------------------------------------------------------------------------

SITEMAP_SQL = """
SELECT d.transaction_type AS tx, d.category_path::text AS cat, d.location_path::text AS loc, count(*) AS n,
       max(d.updated_at) AS updated_at
""" + SCOPE + """
 GROUP BY 1, 2, 3
"""


def landing_paths(rows: Iterable[Mapping[str, Any]], cats: Iterable[Cat], places: Iterable[Place],
                  min_count: int = MIN_INDEXABLE) -> list[dict[str, Any]]:
    """Pure: live-listing counts per (deal, leaf category, leaf place) → every landing page with enough listings
    to be indexed, with when it last changed. A listing counts toward each of its ancestors' pages."""
    clist = list(cats)
    cities = [p for p in places if p.city_path is None]
    areas = [p for p in places if p.city_path is not None]
    acc: dict[str, tuple[int, datetime | None]] = {}

    def under(path: str | None, parent: str) -> bool:
        return path is not None and (path == parent or path.startswith(parent + "."))

    for r in rows:
        deal = TX_DEAL.get(r["tx"])
        if deal is None:
            continue
        cat_opts: list[Cat | None] = [None, *(c for c in clist if under(r["cat"], c.path) and r["tx"] in c.txs)]
        city = next((c for c in cities if under(r["loc"], c.path)), None)
        area = next((a for a in areas if city and a.city_path == city.path and under(r["loc"], a.path)), None)
        place_opts: list[tuple[Place | None, Place | None]] = [(None, None)]
        if city:
            place_opts.append((city, None))
            if area:
                place_opts.append((city, area))
        for c in cat_opts:
            for ci, ar in place_opts:
                key = build_path(deal, c, ci, ar)
                n, at = acc.get(key, (0, None))
                upd = r.get("updated_at")
                acc[key] = (n + int(r["n"]), max(at, upd) if at and upd else at or upd)
    out: list[dict[str, Any]] = [{"path": k, "count": n, "updated_at": at} for k, (n, at) in acc.items() if n >= min_count]
    out.sort(key=lambda x: (-x["count"], x["path"]))
    return out[:MAX_SITEMAP]


async def sitemap_landings(conn: AsyncConnection, country: str) -> list[dict[str, Any]]:
    cats, places = await reference(conn, country)
    rows = await db.fetch_all(conn, SITEMAP_SQL, {"cc": country})
    return landing_paths(rows, cats, places)
