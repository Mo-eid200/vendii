"""New projects (off-plan): a developer's or agency's building or compound, shown on its own page.

A project is a shop window, not a listing: it holds what buyers ask about a building that is not finished yet
(where, when it is handed over, how far construction is, how the payment is split, what is in the compound).
What is for sale stays ordinary listings linked to the project with ``listings.project_id``, so prices, photos,
chat, viewings, leads and verification work for every unit exactly as they do for any property.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal

import pydantic
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, QuotaExceeded, ValidationFailed
from vendii.core.i18n import pick
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int
from vendii.modules.listing.agency import require_manager
from vendii.modules.listing.showcase import link_out, parse_link

PROJECT_ORG_KINDS = ("developer", "real_estate_agency", "property_manager")
STAGES = ("planned", "under_construction", "completed")
AMENITIES = ("pool", "gym", "parking", "underground_parking", "elevator", "security", "concierge", "playground",
             "garden", "sea_view", "spa", "shops", "kindergarten", "generator", "smart_home", "ev_charging",
             "storage", "rooftop")
PUBLIC_UNIT = ("active", "reserved", "under_offer")
MIN_PHOTOS = 3
MAX_UNITS = 500

Stage = Literal["planned", "under_construction", "completed"]


# --- pure helpers (unit-tested) -------------------------------------------------------------------------------

def slugify(text: str) -> str:
    """A readable address from the name: Latin letters kept (ë becomes e), anything else dropped."""
    flat = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", flat).strip("-")
    return re.sub(r"-{2,}", "-", slug)[:60].strip("-")


def price_from(units: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The lowest asking price, in the currency most units use (a project rarely mixes currencies)."""
    priced = [u for u in units if u.get("price_amount") and u.get("price_currency")]
    if not priced:
        return None
    by_currency: dict[str, list[int]] = {}
    for u in priced:
        by_currency.setdefault(u["price_currency"], []).append(int(u["price_amount"]))
    currency = max(by_currency, key=lambda c: (len(by_currency[c]), c))
    return {"amount": min(by_currency[currency]), "currency": currency}


def bedroom_range(units: list[dict[str, Any]]) -> list[int] | None:
    rooms = sorted({int(u["bedrooms"]) for u in units if u.get("bedrooms") is not None})
    return [rooms[0], rooms[-1]] if rooms else None


def missing_for_publish(p: dict[str, Any]) -> list[str]:
    """What a project still needs before buyers can see it. Kept short: a buyer's first questions."""
    missing = []
    if not p.get("location_id"):
        missing.append("location")
    if len(p.get("photo_ids") or []) < MIN_PHOTOS:
        missing.append("photos")
    if len((p.get("summary") or "") + (p.get("description") or "")) < 40:
        missing.append("description")
    if p.get("stage") != "completed" and not p.get("handover_on"):
        missing.append("handover_on")
    return missing


# --- input ------------------------------------------------------------------------------------------------------

class PlanStep(pydantic.BaseModel):
    label: str = pydantic.Field(min_length=1, max_length=60)
    percent: int = pydantic.Field(ge=1, le=100)
    when: str | None = pydantic.Field(default=None, max_length=60)


def _check_plan(plan: list[PlanStep] | None) -> list[PlanStep] | None:
    if plan and sum(s.percent for s in plan) != 100:
        raise ValueError("the payment plan must add up to 100%")
    return plan


def _check_amenities(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    unknown = [a for a in v if a not in AMENITIES]
    if unknown:
        raise ValueError(f"unknown amenities: {', '.join(unknown)}")
    return sorted(set(v))


class ProjectFields(pydantic.BaseModel):
    summary: str | None = pydantic.Field(default=None, max_length=300)
    description: str | None = pydantic.Field(default=None, max_length=8000)
    original_locale: str | None = pydantic.Field(default=None, pattern=r"^(sq|en|it|ar)$")
    location_id: uuid.UUID | None = None
    address: str | None = pydantic.Field(default=None, max_length=200)
    lat: float | None = pydantic.Field(default=None, ge=-90, le=90)
    lng: float | None = pydantic.Field(default=None, ge=-180, le=180)
    stage: Stage | None = None
    progress: int | None = pydantic.Field(default=None, ge=0, le=100)
    starts_on: date | None = None
    handover_on: date | None = None
    units_total: int | None = pydantic.Field(default=None, ge=1, le=100000)
    floors: int | None = pydantic.Field(default=None, ge=1, le=200)
    amenities: list[str] | None = pydantic.Field(default=None, max_length=len(AMENITIES))
    payment_plan: list[PlanStep] | None = pydantic.Field(default=None, max_length=12)
    video_url: str | None = pydantic.Field(default=None, max_length=500)
    tour_url: str | None = pydantic.Field(default=None, max_length=500)
    cover_media_id: uuid.UUID | None = None
    photo_ids: list[uuid.UUID] | None = pydantic.Field(default=None, max_length=30)

    @pydantic.field_validator("payment_plan")
    @classmethod
    def _plan(cls, v: list[PlanStep] | None) -> list[PlanStep] | None:
        return _check_plan(v)

    @pydantic.field_validator("amenities")
    @classmethod
    def _amen(cls, v: list[str] | None) -> list[str] | None:
        return _check_amenities(v)

    @pydantic.model_validator(mode="after")
    def _pair(self) -> ProjectFields:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("send both latitude and longitude, or neither")
        if self.starts_on and self.handover_on and self.handover_on < self.starts_on:
            raise ValueError("the handover date is before the start date")
        return self


class ProjectIn(ProjectFields):
    name: str = pydantic.Field(min_length=3, max_length=120)


class ProjectPatch(ProjectFields):
    name: str | None = pydantic.Field(default=None, min_length=3, max_length=120)


class UnitsIn(pydantic.BaseModel):
    listing_ids: list[uuid.UUID] = pydantic.Field(max_length=MAX_UNITS)


class UpdateIn(pydantic.BaseModel):
    happened_on: date
    title: str = pydantic.Field(min_length=3, max_length=120)
    body: str | None = pydantic.Field(default=None, max_length=2000)
    progress: int | None = pydantic.Field(default=None, ge=0, le=100)
    photo_ids: list[uuid.UUID] = pydantic.Field(default_factory=list, max_length=10)

    @pydantic.field_validator("happened_on")
    @classmethod
    def _not_future(cls, v: date) -> date:
        if v > datetime.now(UTC).date():
            raise ValueError("an update describes something that already happened")
        return v


# --- the developer's side ---------------------------------------------------------------------------------------

async def _owner(conn: AsyncConnection, ctx: RequestContext) -> dict[str, Any]:
    account = await require_manager(conn, ctx)
    kind = await db.fetch_val(conn, "SELECT kind FROM identity.organizations WHERE id = :o",
                              {"o": account["organization_id"]})
    if kind not in PROJECT_ORG_KINDS:
        raise Forbidden("new projects are for developers and real estate agencies", code="projects_not_for_kind")
    return account


async def _own_project(conn: AsyncConnection, account_id: uuid.UUID, project_id: uuid.UUID,
                       *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT * FROM listing.projects WHERE id = :id AND account_id = :a"
                                   + (" FOR UPDATE" if lock else ""), {"id": project_id, "a": account_id})
    if row is None:
        raise NotFound("project not found")
    return row


async def _check_images(conn: AsyncConnection, account_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    if not ids:
        return
    rows = await db.fetch_all(conn, "SELECT id, owner_account_id, kind, purpose, status FROM media.assets "
                                    "WHERE id = ANY(:ids)", {"ids": ids})
    found = {r["id"]: r for r in rows}
    for i in ids:
        a = found.get(i)
        if a is None or a["owner_account_id"] != account_id:
            raise ValidationFailed("upload the photo first", code="bad_media")
        if a["kind"] != "image" or a["purpose"] != "listing":
            raise ValidationFailed("upload project photos the way listing photos are uploaded", code="bad_media_purpose")
        if a["status"] not in ("processing", "ready"):
            raise ValidationFailed("one of the photos was rejected: try another one", code="media_rejected")


def _clean_link(raw: str | None, kind: Literal["video", "tour"]) -> str | None:
    if raw is None or not raw.strip():
        return None
    try:
        return parse_link(raw, kind).url
    except ValueError as exc:
        raise ValidationFailed("use a YouTube or Vimeo video, or a Matterport or Kuula tour",
                               code="unsupported_link", details={"field": f"{kind}_url"}) from exc


async def _sets(conn: AsyncConnection, account: dict[str, Any], body: ProjectFields) -> dict[str, Any]:
    given = body.model_dump(exclude_unset=True)
    sets: dict[str, Any] = {}
    for key in ("summary", "description", "address"):
        if key in given:
            sets[key] = (given[key] or "").strip() or None
    for key in ("starts_on", "handover_on", "units_total", "floors", "lat", "lng"):
        if key in given:
            sets[key] = given[key]
    for key in ("original_locale", "stage", "progress"):  # never empty in the table
        if given.get(key) is not None:
            sets[key] = given[key]
    if "name" in given and given["name"] is not None:
        sets["name"] = given["name"].strip()
    if "location_id" in given:
        if given["location_id"] is not None:
            loc = await db.fetch_one(conn, "SELECT country_code FROM geo.locations WHERE id = :l AND is_active",
                                     {"l": given["location_id"]})
            if loc is None:
                raise ValidationFailed("pick a place from the list", code="bad_location")
            sets["country_code"] = loc["country_code"]
        sets["location_id"] = given["location_id"]
    if "amenities" in given:
        sets["amenities"] = given["amenities"] or []
    if "payment_plan" in given:
        sets["payment_plan"] = db.jsonb([s for s in (given["payment_plan"] or [])])
    if "video_url" in given:
        sets["video_url"] = _clean_link(given["video_url"], "video")
    if "tour_url" in given:
        sets["tour_url"] = _clean_link(given["tour_url"], "tour")
    if "photo_ids" in given:
        photos = list(dict.fromkeys(given["photo_ids"] or []))
        await _check_images(conn, account["id"], photos)
        sets["photo_ids"] = photos
    if "cover_media_id" in given:
        if given["cover_media_id"] is not None:
            await _check_images(conn, account["id"], [given["cover_media_id"]])
        sets["cover_media_id"] = given["cover_media_id"]
    if sets.get("stage") == "completed" and "progress" not in given:
        sets["progress"] = 100
    return sets


def _bind(key: str) -> str:
    return f"CAST(:{key} AS jsonb)" if key == "payment_plan" else f":{key}"


async def _unique_slug(conn: AsyncConnection, name: str) -> str:
    base = slugify(name)
    if len(base) < 3:
        base = "project"
    for n in range(0, 50):
        slug = base if n == 0 else f"{base}-{n + 1}"
        if not await db.fetch_val(conn, "SELECT 1 FROM listing.projects WHERE slug = :s", {"s": slug}):
            return slug
    return f"{base}-{uuid.uuid4().hex[:6]}"


OWN_LIST_SQL = """
SELECT p.id, p.slug, p.name, p.status, p.stage, p.progress, p.handover_on, p.published_at, p.updated_at,
       p.hidden_reason, cardinality(p.photo_ids) AS photos,
       (SELECT count(*) FROM listing.listings l WHERE l.project_id = p.id AND l.deleted_at IS NULL)::int AS units,
       (SELECT count(*) FROM listing.listings l WHERE l.project_id = p.id AND l.deleted_at IS NULL
           AND l.status IN ('active','reserved','under_offer'))::int AS units_public
  FROM listing.projects p
"""


async def my_projects(ctx: RequestContext) -> dict[str, Any]:
    async with db.read_only() as conn:
        account = await _owner(conn, ctx)
        rows = await db.fetch_all(conn, OWN_LIST_SQL + " WHERE p.account_id = :a ORDER BY p.updated_at DESC",
                                  {"a": account["id"]})
        limit = await setting_int(conn, "projects.max_per_account", 50, lo=1, hi=500)
    return {"items": rows, "limit": limit, "amenities": list(AMENITIES)}


async def create_project(ctx: RequestContext, body: ProjectIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        limit = await setting_int(conn, "projects.max_per_account", 50, lo=1, hi=500)
        have = await db.fetch_val(conn, "SELECT count(*) FROM listing.projects WHERE account_id = :a", {"a": account["id"]})
        if have >= limit:
            raise QuotaExceeded(f"up to {limit} projects per account", code="project_limit", details={"limit": limit})
        country = await db.fetch_val(conn, "SELECT country_code FROM identity.accounts WHERE id = :a", {"a": account["id"]})
        sets = await _sets(conn, account, body)
        sets.setdefault("country_code", country or "AL")
        sets["original_locale"] = sets.get("original_locale") or ctx.actor.locale or "sq"
        sets.update(account_id=account["id"], created_by_user_id=ctx.actor.user_id, slug=await _unique_slug(conn, body.name))
        cols = ", ".join(sets)
        vals = ", ".join(_bind(k) for k in sets)
        project_id = await db.fetch_val(conn, f"INSERT INTO listing.projects ({cols}) VALUES ({vals}) RETURNING id", sets)
        await audit(conn, ctx, action="project.create", target_type="project", target_id=project_id,
                    after={"name": sets["name"], "slug": sets["slug"]})
        return await _own_detail(conn, account["id"], project_id)


async def _own_detail(conn: AsyncConnection, account_id: uuid.UUID, project_id: uuid.UUID) -> dict[str, Any]:
    p = await _own_project(conn, account_id, project_id)
    units = await db.fetch_all(conn, """
        SELECT l.id, l.public_code, l.title, l.status FROM listing.listings l
         WHERE l.project_id = :p AND l.deleted_at IS NULL ORDER BY l.price_amount NULLS LAST, l.public_code""",
        {"p": project_id})
    updates = await _updates(conn, project_id, 50)
    photos = await _photo_sets(conn, list(p["photo_ids"]) + ([p["cover_media_id"]] if p["cover_media_id"] else []))
    location = await db.fetch_one(conn, "SELECT id, path::text AS path, name_i18n FROM geo.locations WHERE id = :l",
                                  {"l": p["location_id"]}) if p["location_id"] else None
    return {**{k: v for k, v in p.items() if k not in ("created_by_user_id",)}, "location": location,
            "units": units, "updates": updates, "photos": {str(k): v for k, v in photos.items()},
            "missing": missing_for_publish(p), "amenities_all": list(AMENITIES)}


async def get_my_project(ctx: RequestContext, project_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        account = await _owner(conn, ctx)
        return await _own_detail(conn, account["id"], project_id)


async def update_project(ctx: RequestContext, project_id: uuid.UUID, body: ProjectPatch) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        cur = await _own_project(conn, account["id"], project_id, lock=True)
        sets = await _sets(conn, account, body)
        if sets:
            merged = {**cur, **sets}
            if cur["status"] == "published" and missing_for_publish(merged):
                raise ValidationFailed("a published project can't lose what buyers need",
                                       code="project_incomplete", details={"missing": missing_for_publish(merged)})
            assign = ", ".join(f"{k} = {_bind(k)}" for k in sets)
            await db.execute(conn, f"UPDATE listing.projects SET {assign} WHERE id = :id", {**sets, "id": project_id})
            await audit(conn, ctx, action="project.update", target_type="project", target_id=project_id,
                        after={k: str(v)[:80] for k, v in sets.items()})
            if cur["status"] == "published" and {"name", "stage", "handover_on"} & set(sets):
                await reindex_units(conn, project_id)
        return await _own_detail(conn, account["id"], project_id)


async def reindex_units(conn: AsyncConnection, project_id: uuid.UUID) -> None:
    """The search cards of a project's units carry its name, so they follow the project's visibility."""
    from vendii.modules.listing.service import show_in_search

    for lid in await db.fetch_all(conn, "SELECT id FROM listing.listings WHERE project_id = :p AND deleted_at IS NULL "
                                        "AND status IN ('active','reserved','under_offer')", {"p": project_id}):
        await show_in_search(conn, lid["id"])


async def set_units(ctx: RequestContext, project_id: uuid.UUID, body: UnitsIn) -> dict[str, Any]:
    """Which of the account's own property listings belong to the project; the rest are let go."""
    wanted = list(dict.fromkeys(body.listing_ids))
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        await _own_project(conn, account["id"], project_id, lock=True)
        if wanted:
            ok = await db.fetch_all(conn, """
                SELECT id, project_id FROM listing.listings
                 WHERE id = ANY(:ids) AND account_id = :a AND sector_key = 'real_estate' AND deleted_at IS NULL
                   AND status <> 'archived'""", {"ids": wanted, "a": account["id"]})
            if len(ok) != len(wanted):
                raise ValidationFailed("pick your own property listings", code="bad_units")
            if any(r["project_id"] not in (None, project_id) for r in ok):
                raise Conflict("one of these listings belongs to another project", code="unit_in_other_project")
        changed = await db.fetch_all(conn, """
            UPDATE listing.listings SET project_id = CASE WHEN id = ANY(:ids) THEN CAST(:p AS uuid) END
             WHERE account_id = :a AND ((project_id = :p AND NOT (id = ANY(:ids))) OR (id = ANY(:ids) AND project_id IS NULL))
            RETURNING id""", {"ids": wanted, "p": project_id, "a": account["id"]})
        if changed:
            await audit(conn, ctx, action="project.units", target_type="project", target_id=project_id,
                        after={"units": len(wanted)})
            from vendii.modules.listing.service import show_in_search

            for r in changed:
                await show_in_search(conn, r["id"])
        return await _own_detail(conn, account["id"], project_id)


async def publish(ctx: RequestContext, project_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        cur = await _own_project(conn, account["id"], project_id, lock=True)
        if cur["status"] == "hidden":
            raise Forbidden("our team took this project down: contact support", code="project_hidden")
        missing = missing_for_publish(cur)
        if missing:
            raise ValidationFailed("the project isn't ready yet", code="project_incomplete", details={"missing": missing})
        if cur["status"] != "published":
            await db.execute(conn, "UPDATE listing.projects SET status = 'published', "
                                   "published_at = coalesce(published_at, now()) WHERE id = :id", {"id": project_id})
            await audit(conn, ctx, action="project.publish", target_type="project", target_id=project_id)
            await reindex_units(conn, project_id)
        return await _own_detail(conn, account["id"], project_id)


async def unpublish(ctx: RequestContext, project_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        cur = await _own_project(conn, account["id"], project_id, lock=True)
        if cur["status"] == "published":
            await db.execute(conn, "UPDATE listing.projects SET status = 'draft' WHERE id = :id", {"id": project_id})
            await audit(conn, ctx, action="project.unpublish", target_type="project", target_id=project_id)
            await reindex_units(conn, project_id)
        return await _own_detail(conn, account["id"], project_id)


async def delete_project(ctx: RequestContext, project_id: uuid.UUID) -> None:
    """The units stay as ordinary listings; only the project page goes."""
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        cur = await _own_project(conn, account["id"], project_id, lock=True)
        if cur["status"] == "hidden":
            raise Forbidden("our team took this project down: contact support", code="project_hidden")
        units = await db.fetch_all(conn, "SELECT id FROM listing.listings WHERE project_id = :p", {"p": project_id})
        await db.execute(conn, "DELETE FROM listing.projects WHERE id = :id", {"id": project_id})
        from vendii.modules.listing.service import show_in_search

        for u in units:
            await show_in_search(conn, u["id"])
        await audit(conn, ctx, action="project.delete", target_type="project", target_id=project_id,
                    before={"name": cur["name"], "slug": cur["slug"]})


async def add_update(ctx: RequestContext, project_id: uuid.UUID, body: UpdateIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        await _own_project(conn, account["id"], project_id, lock=True)
        photos = list(dict.fromkeys(body.photo_ids))
        await _check_images(conn, account["id"], photos)
        await db.execute(conn, """
            INSERT INTO listing.project_updates (project_id, created_by_user_id, happened_on, progress, title, body, photo_ids)
            VALUES (:p, :u, :d, :g, :t, :b, :ph)""",
            {"p": project_id, "u": ctx.actor.user_id, "d": body.happened_on, "g": body.progress, "t": body.title.strip(),
             "b": (body.body or "").strip() or None, "ph": photos})
        if body.progress is not None:
            # The newest update with a figure is the project's progress; an older one added later changes nothing.
            await db.execute(conn, """
                UPDATE listing.projects p SET progress = :g WHERE p.id = :p AND NOT EXISTS (
                  SELECT 1 FROM listing.project_updates u WHERE u.project_id = p.id AND u.progress IS NOT NULL
                     AND u.happened_on > :d)""", {"g": body.progress, "p": project_id, "d": body.happened_on})
        await audit(conn, ctx, action="project.update_post", target_type="project", target_id=project_id,
                    after={"title": body.title[:80]})
        return await _own_detail(conn, account["id"], project_id)


async def delete_update(ctx: RequestContext, project_id: uuid.UUID, update_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        account = await _owner(conn, ctx)
        await _own_project(conn, account["id"], project_id, lock=True)
        n = await db.fetch_val(conn, "DELETE FROM listing.project_updates WHERE id = :u AND project_id = :p RETURNING 1",
                               {"u": update_id, "p": project_id})
        if not n:
            raise NotFound("update not found")
        return await _own_detail(conn, account["id"], project_id)


async def unit_candidates(ctx: RequestContext) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        account = await _owner(conn, ctx)
        return await db.fetch_all(conn, """
            SELECT l.id, l.public_code, l.title, l.status, l.project_id, l.price_amount, l.price_currency,
                   l.attributes->>'bedrooms' AS bedrooms
              FROM listing.listings l
             WHERE l.account_id = :a AND l.sector_key = 'real_estate' AND l.deleted_at IS NULL AND l.status <> 'archived'
             ORDER BY l.updated_at DESC LIMIT 1000""", {"a": account["id"]})


# --- the public side ---------------------------------------------------------------------------------------------

async def _photo_sets(conn: AsyncConnection, ids: list[Any]) -> dict[uuid.UUID, dict[str, str | None]]:
    from vendii.config import get_settings

    ids = [i for i in ids if i]
    if not ids:
        return {}
    base = get_settings().s3_public_url.rstrip("/")
    out: dict[uuid.UUID, dict[str, str | None]] = {}
    for r in await db.fetch_all(conn, """
            SELECT v.asset_id, v.variant, v.storage_key FROM media.variants v JOIN media.assets a ON a.id = v.asset_id
             WHERE v.asset_id = ANY(:ids) AND a.status = 'ready' AND v.variant IN ('thumb_320', 'card_640', 'full_1600')""",
            {"ids": ids}):
        out.setdefault(r["asset_id"], {})[r["variant"]] = f"{base}/{r['storage_key']}"
    return {k: {"id": str(k), "thumb": v.get("thumb_320"), "card": v.get("card_640"), "full": v.get("full_1600")}
            for k, v in out.items()}


async def _updates(conn: AsyncConnection, project_id: uuid.UUID, n: int) -> list[dict[str, Any]]:
    rows = await db.fetch_all(conn, """
        SELECT id, happened_on, progress, title, body, photo_ids FROM listing.project_updates
         WHERE project_id = :p ORDER BY happened_on DESC, created_at DESC LIMIT :n""", {"p": project_id, "n": n})
    sets = await _photo_sets(conn, [i for r in rows for i in r["photo_ids"]])
    return [{**{k: v for k, v in r.items() if k != "photo_ids"},
             "photos": [sets[i] for i in r["photo_ids"] if i in sets]} for r in rows]


PUBLIC_SQL = """
SELECT p.id, p.slug, p.name, p.summary, p.stage, p.progress, p.handover_on, p.lat, p.lng, p.country_code,
       p.cover_media_id, p.photo_ids, p.published_at, p.account_id,
       loc.path::text AS location_path, loc.name_i18n AS location_name,
       coalesce(o.trade_name, a.display_name) AS developer_name, a.handle AS developer_handle, o.kind AS developer_kind,
       o.verified_at IS NOT NULL AS developer_verified, coalesce(o.logo_media_id, a.avatar_media_id) AS developer_logo
  FROM listing.projects p
  JOIN identity.accounts a ON a.id = p.account_id AND a.status = 'active'
  JOIN identity.organizations o ON o.id = a.organization_id
  LEFT JOIN geo.locations loc ON loc.id = p.location_id
 WHERE p.status = 'published'
"""

UNITS_SQL = """
SELECT l.id, l.project_id, l.public_code, l.title, l.status, l.transaction_type, l.price_amount, l.price_currency,
       l.price_period,
       CASE WHEN l.attributes->>'bedrooms' ~ '^[0-9]{1,2}$' THEN (l.attributes->>'bedrooms')::int END AS bedrooms,
       CASE WHEN l.attributes->>'area_m2' ~ '^[0-9]+(\\.[0-9]+)?$' THEN (l.attributes->>'area_m2')::numeric END AS area_m2,
       (SELECT m.asset_id FROM listing.listing_media m WHERE m.listing_id = l.id ORDER BY m.is_cover DESC, m.position LIMIT 1)
         AS photo_id
  FROM listing.listings l
 WHERE l.project_id = ANY(:ids) AND l.deleted_at IS NULL AND l.status IN ('active','reserved','under_offer')
"""


async def _card(conn: AsyncConnection, rows: list[dict[str, Any]], locale: str, *, detail: bool) -> list[dict[str, Any]]:
    from vendii.modules.profiles.service import picture_urls

    units = await db.fetch_all(conn, UNITS_SQL + " ORDER BY l.price_amount NULLS LAST, l.public_code",
                               {"ids": [r["id"] for r in rows]}) if rows else []
    by_project: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for u in units:
        by_project.setdefault(u["project_id"], []).append(u)
    covers = await _photo_sets(conn, [r["cover_media_id"] or (r["photo_ids"][0] if r["photo_ids"] else None) for r in rows])
    unit_photos = await _photo_sets(conn, [u["photo_id"] for u in units]) if detail else {}
    logos = await picture_urls(conn, [r["developer_logo"] for r in rows])
    out = []
    for r in rows:
        mine = by_project.get(r["id"], [])
        cover_id = r["cover_media_id"] or (r["photo_ids"][0] if r["photo_ids"] else None)
        card: dict[str, Any] = {
            "slug": r["slug"], "name": r["name"], "summary": r["summary"], "stage": r["stage"], "progress": r["progress"],
            "handover_on": r["handover_on"], "country_code": r["country_code"],
            "point": {"lat": float(r["lat"]), "lng": float(r["lng"])} if r["lat"] is not None else None,
            "location": {"path": r["location_path"], "name": pick(r["location_name"], locale)} if r["location_path"] else None,
            "cover": covers.get(cover_id) if cover_id else None,
            "developer": {"name": r["developer_name"], "handle": r["developer_handle"], "kind": r["developer_kind"],
                          "verified": r["developer_verified"],
                          "logo": logos.get(str(r["developer_logo"])) if r["developer_logo"] else None},
            "price_from": price_from(mine), "units_available": sum(1 for u in mine if u["status"] == "active"),
            "bedrooms": bedroom_range(mine),
        }
        if detail:
            card["units"] = [{"code": u["public_code"], "title": u["title"], "status": u["status"],
                              "transaction_type": u["transaction_type"],
                              "price": {"amount": u["price_amount"], "currency": u["price_currency"],
                                        "period": u["price_period"]} if u["price_amount"] else None,
                              "bedrooms": u["bedrooms"], "area_m2": float(u["area_m2"]) if u["area_m2"] is not None else None,
                              "photo": (unit_photos.get(u["photo_id"]) or {}).get("thumb") if u["photo_id"] else None}
                             for u in mine]
        out.append(card)
    return out


async def public_projects(ctx: RequestContext, *, country: str | None, location: str | None, stage: str | None,
                          handover_by: int | None, developer: str | None, limit: int, offset: int) -> dict[str, Any]:
    where: list[str] = []
    p: dict[str, Any] = {"n": limit, "o": offset}
    if country:
        where.append("p.country_code = :c")
        p["c"] = country.upper()[:2]
    if location:
        if not re.fullmatch(r"[a-z0-9_]+(\.[a-z0-9_]+)*", location):
            raise ValidationFailed("unknown place", code="bad_location")
        where.append("loc.path <@ CAST(:loc AS ltree)")
        p["loc"] = location
    if stage:
        if stage not in STAGES:
            raise ValidationFailed("unknown stage", code="bad_stage")
        where.append("p.stage = :st")
        p["st"] = stage
    if handover_by:
        where.append("(p.stage = 'completed' OR p.handover_on <= make_date(:hy, 12, 31))")
        p["hy"] = handover_by
    if developer:
        where.append("(a.handle = :dev OR a.id::text = :dev)")
        p["dev"] = developer.lower()
    sql = PUBLIC_SQL + "".join(f" AND {w}" for w in where)
    async with db.read_only() as conn:
        total = await db.fetch_val(conn, f"SELECT count(*) FROM ({sql}) x", p)
        rows = await db.fetch_all(conn, sql + " ORDER BY p.published_at DESC, p.id DESC LIMIT :n OFFSET :o", p)
        items = await _card(conn, rows, ctx.actor.locale, detail=False)
    return {"items": items, "total": total}


async def public_project(ctx: RequestContext, slug: str) -> dict[str, Any]:
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, PUBLIC_SQL + " AND p.slug = :s", {"s": slug.lower()[:80]})
        if row is None:
            raise NotFound("project not found")
        full = await db.fetch_one(conn, """
            SELECT description, original_locale, address, starts_on, units_total, floors, amenities, payment_plan,
                   video_url, tour_url FROM listing.projects WHERE id = :id""", {"id": row["id"]})
        assert full is not None
        card = (await _card(conn, [row], ctx.actor.locale, detail=True))[0]
        photos = await _photo_sets(conn, list(row["photo_ids"]))
        updates = await _updates(conn, row["id"], 30)
        others = await db.fetch_val(conn, "SELECT count(*) FROM listing.projects WHERE account_id = :a "
                                          "AND status = 'published' AND id <> :id", {"a": row["account_id"], "id": row["id"]})
        contact = await db.fetch_one(conn, """
            SELECT a.show_phone AND EXISTS (SELECT 1 FROM identity.contact_channels c WHERE c.account_id = a.id
                     AND c.kind = 'phone' AND c.verified_at IS NOT NULL) AS phone,
                   a.show_phone AND EXISTS (SELECT 1 FROM identity.contact_channels c WHERE c.account_id = a.id
                     AND c.kind = 'whatsapp' AND c.verified_at IS NOT NULL) AS whatsapp
              FROM identity.accounts a WHERE a.id = :a""", {"a": row["account_id"]})
    return {**card, **{k: v for k, v in full.items() if k not in ("video_url", "tour_url")},
            "video": link_out(full["video_url"], "video"), "tour": link_out(full["tour_url"], "tour"),
            "photos": [photos[i] for i in row["photo_ids"] if i in photos], "updates": updates,
            "developer": {**card["developer"], "other_projects": others,
                          "has_phone": bool(contact and contact["phone"]), "has_whatsapp": bool(contact and contact["whatsapp"])}}


async def project_of_listing(code: str) -> dict[str, Any] | None:
    """The project a unit belongs to, for the banner on the listing page; nothing when it isn't public."""
    async with db.read_only() as conn:
        return await db.fetch_one(conn, """
            SELECT p.slug, p.name, p.stage, p.progress, p.handover_on FROM listing.listings l
              JOIN listing.projects p ON p.id = l.project_id AND p.status = 'published'
             WHERE l.public_code = :c AND l.deleted_at IS NULL""", {"c": code.upper()[:20]})
