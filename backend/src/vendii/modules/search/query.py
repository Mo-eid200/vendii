"""Search query builder over search.listing_documents (+ listing attribute projections).

Turns a validated `SearchQuery` into one parameterised SQL statement. Pure: the catalog lookup
(attribute key → id/type) is passed in, so this can be unit-tested and reused by the
saved-search matcher (same query, restricted to one listing id).

Every dynamic piece of SQL comes from a whitelist below; user values are always bind params.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from vendii.core.errors import ValidationFailed

Sort = Literal["relevance", "newest", "price_asc", "price_desc", "distance"]
SELLER_ROLES = ("owner", "broker", "company")
MAX_PAGE_SIZE = 60
MAX_OFFSET = 2400          # deepest row reachable by offset (100 pages of 24)


@dataclass(frozen=True)
class AttrRange:
    min: Decimal | None = None
    max: Decimal | None = None


@dataclass(frozen=True)
class SearchQuery:
    country: str
    q: str | None = None
    sector: str | None = None
    category_path: str | None = None
    transaction_type: str | None = None
    location_path: str | None = None
    price_min_eur: int | None = None       # minor units, EUR-normalised
    price_max_eur: int | None = None
    near: tuple[float, float, int] | None = None          # lat, lng, radius_m
    bbox: tuple[float, float, float, float] | None = None  # west, south, east, north
    ranges: Mapping[str, AttrRange] = field(default_factory=dict)
    options: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    flags: Mapping[str, bool] = field(default_factory=dict)
    sort: Sort = "relevance"
    limit: int = 24
    cursor: str | None = None
    min_promotion: int | None = None      # 4 = Halo spotlight, 3 = Top and above
    page: int | None = None               # numbered pages (1-based); ignores keyset and uses an offset
    only_listing_id: str | None = None    # saved-search matcher
    verified: bool = False                # only listings staff verified (property and vehicles)
    seller: tuple[str, ...] = ()          # owner / broker / company: who is offering it


@dataclass(frozen=True)
class AttrInfo:
    id: str
    data_type: str


@dataclass(frozen=True)
class BuiltQuery:
    sql: str
    params: dict[str, Any]
    count_sql: str
    keyset: bool


LTREE_LABELS = r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*$"


def _ltree(value: str, name: str) -> str:
    import re

    if not re.fullmatch(LTREE_LABELS, value) or len(value) > 255:
        raise ValidationFailed(f"bad {name}", code="bad_filter", details={"field": name})
    return value


def encode_cursor(values: list[Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(values, default=str).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> list[Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value = json.loads(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValidationFailed("bad cursor", code="bad_cursor") from exc
    if not isinstance(value, list):
        raise ValidationFailed("bad cursor", code="bad_cursor")
    return value


def seller_param(raw: str | None) -> tuple[str, ...]:
    """'owner,broker' → ('owner', 'broker'); build() rejects anything else."""
    return tuple(x.strip().lower() for x in (raw or "").split(",") if x.strip())[:3]


def build(query: SearchQuery, attrs: Mapping[str, AttrInfo]) -> BuiltQuery:
    if not 1 <= query.limit <= MAX_PAGE_SIZE:
        raise ValidationFailed(f"limit must be 1..{MAX_PAGE_SIZE}", code="bad_filter")
    p: dict[str, Any] = {"country": query.country}
    where = ["d.country_code = :country", "d.status = 'active'"]
    select_extra: list[str] = []
    rank_expr = "0"

    if query.only_listing_id:
        where.append("d.listing_id = CAST(:only_id AS uuid)")
        p["only_id"] = query.only_listing_id
    else:
        where.append("d.group_lead")  # the same item offered by several businesses shows once
    if query.min_promotion:
        where.append("d.promotion_level >= :minpromo")
        p["minpromo"] = int(query.min_promotion)
    if query.verified:
        where.append("EXISTS (SELECT 1 FROM listing.verifications lv WHERE lv.listing_id = d.listing_id "
                     "AND lv.status = 'verified' AND lv.expires_at > now())")
    if query.seller:
        roles = tuple(r for r in dict.fromkeys(query.seller) if r in SELLER_ROLES)
        if roles != tuple(dict.fromkeys(query.seller)):
            raise ValidationFailed("seller must be owner, broker or company", code="bad_filter", details={"field": "seller"})
        if len(roles) < len(SELLER_ROLES):
            where.append("d.seller_role = ANY(:seller_roles)")
            p["seller_roles"] = list(roles)
    if query.sector:
        where.append("d.sector_key = :sector")
        p["sector"] = query.sector
    if query.category_path:
        where.append("d.category_path <@ CAST(:cat AS ltree)")
        p["cat"] = _ltree(query.category_path, "category")
    if query.transaction_type:
        where.append("d.transaction_type = :tx")
        p["tx"] = query.transaction_type
    elif query.sector == "vehicles":
        # Cars by the day live in the rental search (/rent), which knows dates and free cars; the vehicles search
        # is for buying and long-term renting, so they don't show twice.
        where.append("d.transaction_type <> 'rent_short'")
    elif query.sector == "real_estate":
        # Places booked by the night through Stays (VENDII Go) are found there, with dates and free rooms; a home let
        # by the night that has no rooms set up yet still shows here.
        where.append("NOT (d.transaction_type = 'rent_short' AND EXISTS (SELECT 1 FROM booking.stay_room_types rt "
                     "WHERE rt.listing_id = d.listing_id AND rt.active))")
    if query.location_path:
        where.append("d.location_path <@ CAST(:loc AS ltree)")
        p["loc"] = _ltree(query.location_path, "location")
    if query.price_min_eur is not None:
        where.append("d.price_eur_minor >= :pmin")
        p["pmin"] = query.price_min_eur
    if query.price_max_eur is not None:
        where.append("d.price_eur_minor <= :pmax")
        p["pmax"] = query.price_max_eur

    if query.q and query.q.strip():
        text = query.q.strip()[:200]
        p["q"] = text
        # Full-text over all locales ('simple' + unaccent) OR word-level trigram for typos ("appartament").
        where.append(
            "(d.tsv @@ websearch_to_tsquery('simple', core.immutable_unaccent(:q))"
            " OR core.immutable_unaccent(lower(:q)) <% d.search_text)"   # word_similarity: typo-tolerant
        )
        rank_expr = (
            "(ts_rank_cd(d.tsv, websearch_to_tsquery('simple', core.immutable_unaccent(:q)))"
            " + 0.5 * word_similarity(core.immutable_unaccent(lower(:q)), d.search_text))"
        )

    if query.near:
        lat, lng, radius = query.near
        if not (-90 <= lat <= 90 and -180 <= lng <= 180 and 0 < radius <= 200_000):
            raise ValidationFailed("bad 'near' filter", code="bad_filter")
        p.update(near_lat=lat, near_lng=lng, near_r=radius)
        point = "ST_SetSRID(ST_MakePoint(:near_lng, :near_lat), 4326)::geography"
        where.append(f"ST_DWithin(d.public_point, {point}, :near_r)")
        select_extra.append(f"ST_Distance(d.public_point, {point}) AS distance_m")
    elif query.sort == "distance":
        raise ValidationFailed("sort=distance needs a 'near' filter", code="bad_filter")

    if query.bbox:
        w, s, e, n = query.bbox
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            raise ValidationFailed("bad bbox", code="bad_filter")
        p.update(bw=w, bs=s, be=e, bn=n)
        where.append("d.public_point && ST_MakeEnvelope(:bw, :bs, :be, :bn, 4326)::geography")

    # Attribute filters through the typed projections (listing.attr_numeric / attr_option).
    for i, (key, rng) in enumerate(sorted(query.ranges.items())):
        info = _attr(attrs, key, {"integer", "decimal", "year", "measure"})
        cond = [f"n{i}.listing_id = d.listing_id", f"n{i}.attribute_id = CAST(:ra{i} AS uuid)"]
        p[f"ra{i}"] = info.id
        if rng.min is not None:
            cond.append(f"n{i}.value >= :rmin{i}")
            p[f"rmin{i}"] = rng.min
        if rng.max is not None:
            cond.append(f"n{i}.value <= :rmax{i}")
            p[f"rmax{i}"] = rng.max
        where.append(f"EXISTS (SELECT 1 FROM listing.attr_numeric n{i} WHERE {' AND '.join(cond)})")
    for i, (key, values) in enumerate(sorted(query.flags.items())):
        info = _attr(attrs, key, {"boolean"})
        p[f"fa{i}"] = info.id
        p[f"fv{i}"] = 1 if values else 0
        where.append(
            f"EXISTS (SELECT 1 FROM listing.attr_numeric b{i} WHERE b{i}.listing_id = d.listing_id"
            f" AND b{i}.attribute_id = CAST(:fa{i} AS uuid) AND b{i}.value = :fv{i})"
        )
    for i, (key, opts) in enumerate(sorted(query.options.items())):
        info = _attr(attrs, key, {"enum", "multi_enum"})
        if not opts or len(opts) > 50:
            raise ValidationFailed(f"filter {key} needs 1..50 values", code="bad_filter")
        p[f"oa{i}"] = info.id
        p[f"ov{i}"] = list(opts)
        where.append(
            f"EXISTS (SELECT 1 FROM listing.attr_option o{i} WHERE o{i}.listing_id = d.listing_id"
            f" AND o{i}.attribute_id = CAST(:oa{i} AS uuid) AND o{i}.option_key = ANY(:ov{i}))"
        )

    # Ordering. Promotions lift ranking inside relevance/newest but never break price sorts.
    order_cols: list[tuple[str, str]]   # (expression, direction)
    if query.sort == "relevance":
        order_cols = [("(CASE WHEN d.promotion_level >= 3 THEN d.promotion_level ELSE 0 END)", "DESC"),  # Top, Halo pinned
                      (f"(d.promotion_level * 0.15 + coalesce(d.trust_score, 50) * 0.002 + {rank_expr})", "DESC"),
                      ("d.published_at", "DESC")]
    elif query.sort == "newest":
        order_cols = [("d.promotion_level", "DESC"), ("d.published_at", "DESC")]
    elif query.sort == "price_asc":
        where.append("d.price_eur_minor IS NOT NULL")
        order_cols = [("d.price_eur_minor", "ASC")]
    elif query.sort == "price_desc":
        where.append("d.price_eur_minor IS NOT NULL")
        order_cols = [("d.price_eur_minor", "DESC")]
    else:  # distance
        order_cols = [("distance_m", "ASC")]
    order_cols.append(("d.listing_id", "DESC" if order_cols[-1][1] == "DESC" else "ASC"))

    # Keyset pagination for deterministic sorts; bounded offset for relevance/distance.
    keyset = query.sort in {"newest", "price_asc", "price_desc"} and not query.page
    paging = ""
    if query.page and not query.cursor:
        offset = (query.page - 1) * query.limit
        if not 0 <= offset <= MAX_OFFSET:
            raise ValidationFailed("page out of range", code="bad_page")
        paging = f" OFFSET {int(offset)}" if offset else ""
    elif query.cursor:
        cursor_values = decode_cursor(query.cursor)
        if keyset:
            if len(cursor_values) != len(order_cols):
                raise ValidationFailed("bad cursor", code="bad_cursor")
            where.append(_keyset_condition(order_cols, p))
            for i, v in enumerate(cursor_values):
                p[f"k{i}"] = v
        else:
            offset = cursor_values[0] if cursor_values and isinstance(cursor_values[0], int) else -1
            if not 0 <= offset <= MAX_OFFSET:
                raise ValidationFailed("bad cursor", code="bad_cursor")
            paging = f" OFFSET {int(offset)}"

    columns = ["d.listing_id", "d.card", "d.price_eur_minor", "d.published_at", "d.promotion_level",
               *select_extra]
    if not keyset:
        columns.append(f"{rank_expr} AS rank")
    for i, (expr, _) in enumerate(order_cols):
        columns.append(f"{expr} AS _k{i}")
    order_sql = ", ".join(f"{e} {d} NULLS LAST" for e, d in order_cols)
    where_sql = " AND ".join(where)
    p["limit"] = query.limit + 1  # one extra row tells us whether there is a next page
    sql = (f"SELECT {', '.join(columns)} FROM search.listing_documents d WHERE {where_sql}"
           f" ORDER BY {order_sql} LIMIT :limit{paging}")
    count_sql = f"SELECT count(*) FROM (SELECT 1 FROM search.listing_documents d WHERE {where_sql} LIMIT 10001) c"
    return BuiltQuery(sql=sql, params=p, count_sql=count_sql, keyset=keyset)


def _keyset_condition(order_cols: list[tuple[str, str]], p: dict[str, Any]) -> str:
    """Row-value comparison expanded for mixed directions: (a,b) after (k0,k1)."""
    ors = []
    for i in range(len(order_cols)):
        ands = [f"{order_cols[j][0]} = CAST(:k{j} AS {_cast(order_cols[j][0])})" for j in range(i)]
        expr, direction = order_cols[i]
        op = "<" if direction == "DESC" else ">"
        ands.append(f"{expr} {op} CAST(:k{i} AS {_cast(expr)})")
        ors.append("(" + " AND ".join(ands) + ")")
    return "(" + " OR ".join(ors) + ")"


def _cast(expr: str) -> str:
    if expr.endswith("listing_id"):
        return "uuid"
    if expr.endswith("published_at"):
        return "timestamptz"
    return "bigint"


def next_cursor(rows: Sequence[Mapping[str, Any]], built: BuiltQuery, query: SearchQuery) -> str | None:
    if len(rows) <= query.limit:
        return None
    last = rows[query.limit - 1]
    if built.keyset:
        keys = sorted(k for k in last if k.startswith("_k"))
        return encode_cursor([last[k] for k in keys])
    if query.page:
        current = (query.page - 1) * query.limit
    else:
        current = decode_cursor(query.cursor)[0] if query.cursor else 0
    nxt = int(current) + query.limit
    return encode_cursor([nxt]) if nxt <= MAX_OFFSET else None


def _attr(attrs: Mapping[str, AttrInfo], key: str, types: set[str]) -> AttrInfo:
    info = attrs.get(key)
    if info is None or info.data_type not in types:
        raise ValidationFailed(f"cannot filter by {key}", code="bad_filter", details={"field": key})
    return info


def parse_attr_params(params: Mapping[str, str]) -> tuple[dict[str, AttrRange], dict[str, tuple[str, ...]], dict[str, bool]]:
    """Query-string syntax:  a.bedrooms=2..4  a.area_m2=60..  a.furnishing=semi_furnished,fully_furnished
    a.has_elevator=true"""
    ranges: dict[str, AttrRange] = {}
    options: dict[str, tuple[str, ...]] = {}
    flags: dict[str, bool] = {}
    for raw_key, raw in params.items():
        if not raw_key.startswith("a."):
            continue
        key = raw_key[2:]
        if not key.replace("_", "").isalnum():
            raise ValidationFailed(f"bad filter {raw_key}", code="bad_filter")
        if ".." in raw:
            lo, _, hi = raw.partition("..")
            try:
                ranges[key] = AttrRange(Decimal(lo) if lo else None, Decimal(hi) if hi else None)
            except ArithmeticError as exc:
                raise ValidationFailed(f"bad range for {key}", code="bad_filter") from exc
        elif raw.lower() in {"true", "false"}:
            flags[key] = raw.lower() == "true"
        else:
            options[key] = tuple(v for v in raw.split(",") if v)
    return ranges, options, flags
