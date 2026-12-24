"""GET /v1/search, natural-language parsing, saved searches ("Smart Watch")."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from vendii.config import Settings
from vendii.core import db
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.errors import NotFound, ValidationFailed
from vendii.core.money import Money
from vendii.modules.catalog import service as catalog
from vendii.modules.media.service import public_url
from vendii.modules.search.query import (
    MAX_OFFSET,
    SearchQuery,
    build,
    next_cursor,
    parse_attr_params,
    seller_param,
)
from vendii.modules.search.vocab import parse_for

VOICE_MAX_BYTES = 4 * 1024 * 1024  # ~60 s of opus

router = APIRouter(tags=["search"])


async def _to_eur_minor(conn: Any, major: str | None, currency: str) -> int | None:
    if major is None:
        return None
    try:
        minor = Money.from_major(Decimal(major), currency).amount
    except ArithmeticError as exc:
        raise ValidationFailed("bad price", code="bad_filter") from exc
    if currency == "EUR":
        return minor
    rate = await db.fetch_val(conn, "SELECT rate FROM geo.fx_rates WHERE base = :c AND quote = 'EUR' "
                                    "ORDER BY as_of DESC LIMIT 1", {"c": currency})
    if rate is None:
        raise ValidationFailed(f"no exchange rate for {currency}", code="bad_currency")
    return int(minor * rate)


def _card(settings: Settings, row: dict[str, Any]) -> dict[str, Any]:
    card = dict(row["card"])
    cover = card.get("cover")
    if cover and cover.get("key"):
        card["cover"] = {**cover, "url": public_url(settings, cover["key"])}
    if "distance_m" in row:
        card["distance_m"] = round(row["distance_m"])
    return card


async def run_search(settings: Settings, request_params: dict[str, str], *, country: str, q: str | None,
                     sector: str | None, category: str | None, tx: str | None, location: str | None,
                     price_min: str | None, price_max: str | None, currency: str, near: str | None,
                     bbox: str | None, sort: str, limit_: int, cursor: str | None,
                     page: int | None = None, promoted: int | None = None,
                     verified: bool = False, seller: str | None = None) -> dict[str, Any]:
    ranges, options, flags = parse_attr_params(request_params)
    near_t = bbox_t = None
    try:
        if near:
            lat, lng, radius = near.split(",")
            near_t = (float(lat), float(lng), int(radius))
        if bbox:
            w, s_, e, n = (float(x) for x in bbox.split(","))
            bbox_t = (w, s_, e, n)
    except ValueError as exc:
        raise ValidationFailed("bad near/bbox", code="bad_filter") from exc
    async with db.read_only() as conn:
        attrs = await catalog.filterable_attributes(conn)
        query = SearchQuery(
            country=country, q=q, sector=sector, category_path=category, transaction_type=tx, location_path=location,
            price_min_eur=await _to_eur_minor(conn, price_min, currency),
            price_max_eur=await _to_eur_minor(conn, price_max, currency),
            near=near_t, bbox=bbox_t, ranges=ranges, options=options, flags=flags,
            sort=sort,  # type: ignore[arg-type]
            limit=limit_, cursor=cursor, page=page, min_promotion=promoted, verified=verified,
            seller=seller_param(seller))
        built = build(query, attrs)
        rows = await db.fetch_all(conn, built.sql, built.params)
        total = await db.fetch_val(conn, built.count_sql, built.params) if not cursor else None
    out: dict[str, Any] = {
        "items": [_card(settings, r) for r in rows[:limit_]],
        "next_cursor": next_cursor(rows, built, query),
        "total": total if total is None or total <= 10000 else "10000+",
    }
    if total is not None:
        out["page"] = page or 1
        out["pages"] = max(1, min(-(-int(total) // limit_), MAX_OFFSET // limit_ + 1))
    return out


@router.get("/v1/search", dependencies=[limit("search", per_ip=240, window_s=60)])
async def search(
    request: Request,
    response: Response,
    settings: SettingsDep,
    ctx: Ctx,
    country: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$", description="defaults to the request's country")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sector: str | None = None,
    category: Annotated[str | None, Query(description="category path, e.g. real_estate.residential")] = None,
    tx: str | None = None,
    location: Annotated[str | None, Query(description="location path, e.g. al.tirana.tirana")] = None,
    price_min: str | None = None,
    price_max: str | None = None,
    currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")] = "EUR",
    near: Annotated[str | None, Query(description="lat,lng,radius_m")] = None,
    bbox: Annotated[str | None, Query(description="west,south,east,north")] = None,
    sort: Literal["relevance", "newest", "price_asc", "price_desc", "distance"] = "relevance",
    limit_: Annotated[int, Query(alias="limit", ge=1, le=60)] = 24,
    cursor: str | None = None,
    page: Annotated[int | None, Query(ge=1, le=100)] = None,
    promoted: Annotated[int | None, Query(ge=1, le=4, description="minimum promotion level (4 = Halo)")] = None,
    verified: Annotated[bool, Query(description="only listings staff verified (property and vehicles)")] = False,
    seller: Annotated[str | None, Query(max_length=40, description="owner, broker, company (comma list)")] = None,
) -> dict[str, Any]:
    """Attribute filters: a.<key>=min..max | a.<key>=v1,v2 | a.<key>=true"""
    response.headers["Cache-Control"] = "public, max-age=15"
    return await run_search(settings, dict(request.query_params), country=ctx.country, q=q, sector=sector,
                            category=category, tx=tx, location=location, price_min=price_min, price_max=price_max,
                            currency=currency, near=near, bbox=bbox, sort=sort, limit_=limit_, cursor=cursor, page=page, promoted=promoted,
                            verified=verified, seller=seller)


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


@router.post("/v1/search/parse", dependencies=[limit("search_parse", per_ip=60, window_s=60)])
async def parse_query(body: ParseIn, ctx: Ctx) -> dict[str, Any]:
    """Free text → editable filter chips. Deterministic fallback; the LLM path plugs in here."""
    async with db.read_only() as conn:
        parsed = await parse_for(conn, ctx.country, body.text)
    return {"params": parsed.as_params(), "confidence": parsed.confidence, "engine": "rules"}


@router.post("/v1/search/voice", dependencies=[limit("search_voice", per_ip=20, window_s=60)])
async def voice_search(ctx: Ctx, settings: SettingsDep, audio: UploadFile = File(...),
                       lang: str | None = Form(default=None)) -> dict[str, Any]:
    """Server speech-to-text for browsers without the Web Speech API (Firefox, some in-app browsers).
    Browsers that have it transcribe locally and call /v1/search/parse — faster and nothing is uploaded."""
    from vendii.modules.search.voice import transcribe

    data = await audio.read(VOICE_MAX_BYTES + 1)
    transcript = await transcribe(settings, data, audio.content_type or "audio/webm", lang or ctx.actor.locale)
    async with db.read_only() as conn:
        parsed = await parse_for(conn, ctx.country, transcript)
    return {"transcript": transcript, "params": parsed.as_params(), "confidence": parsed.confidence, "engine": "rules"}


class SavedSearchIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    natural_query: str | None = Field(default=None, max_length=300)
    params: dict[str, str] = Field(description="the same query params /v1/search accepts")
    notify: Literal["off", "instant", "daily", "weekly"] = "instant"
    watch_events: list[Literal["new_listing", "price_drop", "better_match", "status_change"]] = ["new_listing", "price_drop"]


ALLOWED_PARAMS = {"country", "q", "sector", "category", "tx", "location", "price_min", "price_max", "currency",
                  "near", "bbox", "verified", "seller"}


@router.post("/v1/saved-searches", status_code=201)
async def create_saved(body: SavedSearchIn, ctx: UserCtx) -> dict[str, Any]:
    bad = [k for k in body.params if k not in ALLOWED_PARAMS and not k.startswith("a.")]
    if bad:
        raise ValidationFailed("unknown search parameters", code="bad_filter", details={"params": bad})
    account = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        n = await db.fetch_val(conn, "SELECT count(*) FROM search.saved_searches WHERE account_id = :a AND is_active",
                               {"a": account})
        if n >= 50:
            raise ValidationFailed("you can keep up to 50 saved searches", code="too_many")
        row = await db.fetch_one(
            conn,
            "INSERT INTO search.saved_searches (account_id, name, natural_query, structured_query, locale, notify, "
            "watch_events) VALUES (:a, :n, :nq, CAST(:sq AS jsonb), :l, :notify, :we) RETURNING id, created_at",
            {"a": account, "n": body.name, "nq": body.natural_query, "sq": db.jsonb(body.params),
             "l": ctx.actor.locale, "notify": body.notify, "we": body.watch_events})
    assert row is not None
    return {"id": row["id"], **body.model_dump(), "created_at": row["created_at"]}


@router.get("/v1/saved-searches")
async def list_saved(ctx: UserCtx) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        return await db.fetch_all(
            conn, "SELECT id, name, natural_query, structured_query AS params, notify, watch_events, last_match_at, "
                  "created_at FROM search.saved_searches WHERE account_id = :a AND is_active ORDER BY created_at DESC",
            {"a": ctx.actor.require_account()})


@router.delete("/v1/saved-searches/{saved_id}", status_code=204)
async def delete_saved(saved_id: uuid.UUID, ctx: UserCtx) -> None:
    async with db.transaction(ctx) as conn:
        n = await db.execute(conn, "UPDATE search.saved_searches SET is_active = false WHERE id = :id AND account_id = :a",
                             {"id": saved_id, "a": ctx.actor.require_account()})
    if not n:
        raise NotFound("saved search not found")


@router.get("/v1/me/saved-listings")
async def saved_listings(ctx: Ctx, settings: SettingsDep) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT d.card, s.created_at AS saved_at FROM listing.saved_listings s "
                  "JOIN search.listing_documents d ON d.listing_id = s.listing_id WHERE s.account_id = :a "
                  "ORDER BY s.created_at DESC LIMIT 200", {"a": ctx.actor.require_account()})
    return [{**_card(settings, r), "saved_at": r["saved_at"]} for r in rows]
