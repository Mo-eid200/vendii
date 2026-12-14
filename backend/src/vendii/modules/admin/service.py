"""Owner Dashboard use-cases: generic CRUD over the registry, row actions, metadata, KPIs.

Every write: permission check → coerce input → before-hook → SQL → after-hook → audit log,
all in one transaction. Catalog edits then re-publish affected category schemas so the website
forms and filters change immediately (errors are reported, never block the edit).
"""

from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.modules.admin import hooks, sqlgen
from vendii.modules.admin.model import (
    CoercionError,
    PayloadInvalid,
    Resource,
    coerce,
    coerce_payload,
    decode_key,
    encode_key,
)
from vendii.modules.admin.registry import RESOURCES, SECTIONS

CATALOG_AREA = "catalog"


def resource(key: str) -> Resource:
    res = RESOURCES.get(key)
    if res is None:
        raise NotFound(f"unknown section {key}")
    return res


def _require(ctx: RequestContext, perm: str) -> None:
    if not ctx.actor.has_staff(perm):
        raise Forbidden("you do not have access to this section", code="staff_permission", details={"permission": perm})


def check_scope(ctx: RequestContext, res: Resource, row: dict[str, Any], *, write: bool) -> None:
    """Country-scoped staff only touch their countries' rows; global rows (NULL) are read-only to them."""
    scope = ctx.actor.staff_countries
    if scope is None or not res.country_column:
        return
    value = row.get(res.country_column)
    if value is None:
        if write:
            raise Forbidden("this record applies to every country; ask an unrestricted admin", code="out_of_scope")
        return
    if str(value).strip() not in scope:
        raise NotFound("record not found")


def _key_of(res: Resource, row: dict[str, Any]) -> str:
    return encode_key([row[n] for n in res.pk])


def _decode(res: Resource, key: str) -> list[Any]:
    try:
        return decode_key(res, key)
    except CoercionError as exc:
        raise NotFound("record not found") from exc


def _db_error(exc: DBAPIError) -> DomainError:
    orig = exc.orig
    state = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None) or getattr(
        getattr(orig, "__cause__", None), "sqlstate", None)
    detail = str(getattr(getattr(orig, "__cause__", None), "detail", "") or "")
    if state == "23505":
        return Conflict("a record with these values already exists", code="duplicate", details={"db": detail})
    if state == "23503":
        if "is still referenced" in str(orig) or "still referenced" in detail:
            return Conflict("other records use this one — deactivate it instead of deleting", code="in_use",
                            details={"db": detail})
        return ValidationFailed("a linked record does not exist", code="bad_reference", details={"db": detail})
    if state in {"23514", "23502", "22P02", "22007", "22003", "22023", "42804"}:
        return ValidationFailed("the database rejected these values", code="constraint", details={"db": str(orig)[:300]})
    if state == "23P01":
        return Conflict("this overlaps an existing record", code="overlap")
    if state == "42501":
        return Forbidden("this record cannot be changed", code="immutable")
    raise exc


def _invalid(e: PayloadInvalid | CoercionError) -> ValidationFailed:
    if isinstance(e, CoercionError):
        e = PayloadInvalid([e])
    return ValidationFailed("some fields are invalid", details=e.as_details())


# --- metadata ------------------------------------------------------------------------------------------

def meta(ctx: RequestContext) -> dict[str, Any]:
    sections = []
    for key, title in SECTIONS:
        items = []
        for r in RESOURCES.values():
            if r.section != key or not ctx.actor.has_staff(r.read_perm):
                continue
            writable = ctx.actor.has_staff(r.write_perm)
            items.append({
                "key": r.key, "title": r.title, "description": r.description, "pk": list(r.pk),
                "default_sort": r.default_sort,
                "can_create": r.can_create and writable, "can_update": r.can_update and writable,
                "can_delete": r.can_delete and writable, "soft_delete": bool(r.soft_delete),
                "hide_deleted": r.hide_deleted,
                "actions": [{"key": a.key, "label": a.label, "confirm": a.confirm, "needs_reason": a.needs_reason,
                             "danger": a.danger} for a in r.actions] if writable else [],
                "fields": [{
                    "name": f.name, "kind": f.kind, "label": f.label, "required": f.required, "readonly": f.readonly,
                    "create_only": f.create_only, "list": f.list, "search": f.search, "filter": f.filter, "sort": f.sort,
                    "options": list(f.options), "ref": f.ref, "max_length": f.max_length, "min": f.min, "max": f.max,
                    "help": f.help, "detail_only": f.detail_only,
                } for f in r.fields],
            })
        if items:
            sections.append({"key": key, "title": title, "resources": items})
    return {"sections": sections, "permissions": sorted(ctx.actor.staff_permissions),
            "is_owner": ctx.actor.has_staff("*"),
            "countries": sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None}


# --- reads -----------------------------------------------------------------------------------------------

def _filters(res: Resource, raw: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in raw.items():
        try:
            f = res.field(name)
        except KeyError as exc:
            raise ValidationFailed(f"cannot filter by {name}", code="bad_filter") from exc
        if not f.filter:
            raise ValidationFailed(f"cannot filter by {name}", code="bad_filter")
        if value == "__null__":
            out[name] = None
            continue
        try:
            out[name] = value if f.kind == "tags" else coerce(f, value)
        except CoercionError as e:
            raise _invalid(e) from e
    return out


async def list_rows(ctx: RequestContext, key: str, *, q: str | None, filters: dict[str, str], sort: str | None,
                    page: int, page_size: int, include_deleted: bool) -> dict[str, Any]:
    res = resource(key)
    _require(ctx, res.read_perm)
    try:
        sql, count_sql, params = sqlgen.build_list(res, sqlgen.ListQuery(
            q=q, filters=_filters(res, filters), sort=sort, page=page, page_size=page_size,
            include_deleted=include_deleted,
            scope=sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None))
    except ValueError as exc:
        raise ValidationFailed(str(exc), code="bad_query") from exc
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, sql, params)
        total = await db.fetch_val(conn, count_sql, params)
    return {"items": [{**r, "_key": _key_of(res, r)} for r in rows], "total": total,
            "total_capped": total > sqlgen.COUNT_CAP, "page": page, "page_size": params["limit"]}


async def get_row(ctx: RequestContext, key: str, row_key: str) -> dict[str, Any]:
    res = resource(key)
    _require(ctx, res.read_perm)
    sql, params = sqlgen.build_get(res, _decode(res, row_key))
    async with db.read_only() as conn:
        row = hooks.ensure_found(await db.fetch_one(conn, sql, params))
    check_scope(ctx, res, row, write=False)
    return {**row, "_key": row_key}


async def lookup(ctx: RequestContext, key: str, q: str | None, ids: list[str] | None) -> list[dict[str, Any]]:
    res = resource(key)
    _require(ctx, res.read_perm)
    if len(res.pk) != 1:
        raise ValidationFailed("this section cannot be picked", code="no_lookup")
    scope = sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None
    sql, params = sqlgen.build_lookup(res, q, ids, scope=scope)
    async with db.read_only() as conn:
        return await db.fetch_all(conn, sql, params)


async def export_csv(ctx: RequestContext, key: str, q: str | None, filters: dict[str, str]) -> str:
    res = resource(key)
    _require(ctx, res.read_perm)
    sql, _, params = sqlgen.build_list(res, sqlgen.ListQuery(
        q=q, filters=_filters(res, filters), page_size=sqlgen.MAX_PAGE,
        scope=sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None))
    params["limit"] = 50_000
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, sql, params)
    buf = io.StringIO()
    cols = [f.name for f in res.fields if not f.detail_only]
    w = csv.writer(buf)
    w.writerow(cols)
    def cell(v: Any) -> str:
        import json

        s = "" if v is None else json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else str(v)
        # Prefix cells that spreadsheets would execute as formulas (CSV injection).
        return "'" + s if s and s[0] in "=+-@\t\r" else s

    for r in rows:
        w.writerow([cell(r.get(c)) for c in cols])
    return buf.getvalue()


# --- writes ------------------------------------------------------------------------------------------------

async def _load(conn: AsyncConnection, res: Resource, key_values: list[Any], lock: bool = True) -> dict[str, Any]:
    sql, params = sqlgen.build_get(res, key_values)
    return hooks.ensure_found(await db.fetch_one(conn, sql + (" FOR UPDATE OF t" if lock else ""), params))


async def _after_catalog_change(res: Resource, ctx: RequestContext) -> dict[str, Any] | None:
    if res.area != CATALOG_AREA or res.key == "category_schemas":
        return None
    from vendii.modules.catalog.service import publish_all_safe

    async with db.transaction(ctx) as conn:
        return await publish_all_safe(conn, ctx)


async def create_row(ctx: RequestContext, key: str, body: dict[str, Any]) -> dict[str, Any]:
    res = resource(key)
    _require(ctx, res.write_perm)
    if not res.can_create:
        raise Forbidden("records here cannot be created from the dashboard", code="not_creatable")
    try:
        data = coerce_payload(res, body, creating=True)
    except PayloadInvalid as e:
        raise _invalid(e) from e
    check_scope(ctx, res, data, write=True)
    try:
        async with db.transaction(ctx) as conn:
            system = await hooks.BEFORE[key](conn, ctx, "create", data, None) if key in hooks.BEFORE else {}
            sql, params = sqlgen.build_insert(res, data, system)
            pk_row = await db.fetch_one(conn, sql, params)
            assert pk_row is not None
            row = await _load(conn, res, [pk_row[n] for n in res.pk], lock=False)
            if key in hooks.AFTER:
                await hooks.AFTER[key](conn, ctx, "create", None, row)
            await audit(conn, ctx, action=f"admin.{key}.create", target_type=key, target_id=_uuid_or_none(row),
                        after=_jsonable(row))
    except DBAPIError as exc:
        raise _db_error(exc) from exc
    return {"row": {**row, "_key": _key_of(res, row)}, "catalog": await _after_catalog_change(res, ctx)}


async def update_row(ctx: RequestContext, key: str, row_key: str, body: dict[str, Any]) -> dict[str, Any]:
    res = resource(key)
    _require(ctx, res.write_perm)
    if not res.can_update:
        raise Forbidden("records here are read-only", code="read_only")
    try:
        data = coerce_payload(res, body, creating=False)
    except PayloadInvalid as e:
        raise _invalid(e) from e
    key_values = _decode(res, row_key)
    try:
        async with db.transaction(ctx) as conn:
            prev = await _load(conn, res, key_values)
            check_scope(ctx, res, prev, write=True)
            if res.country_column and res.country_column in data:
                check_scope(ctx, res, data, write=True)
            system = await hooks.BEFORE[key](conn, ctx, "update", data, prev) if key in hooks.BEFORE else {}
            built = sqlgen.build_update(res, key_values, data, system)
            if built:
                await db.fetch_one(conn, *built)
            row = await _load(conn, res, key_values, lock=False)
            if key in hooks.AFTER:
                await hooks.AFTER[key](conn, ctx, "update", prev, row)
            changed = {k: v for k, v in _jsonable(row).items() if _jsonable(prev).get(k) != v}
            if changed:
                await audit(conn, ctx, action=f"admin.{key}.update", target_type=key, target_id=_uuid_or_none(row),
                            before={k: _jsonable(prev).get(k) for k in changed}, after=changed)
    except DBAPIError as exc:
        raise _db_error(exc) from exc
    return {"row": {**row, "_key": row_key}, "catalog": await _after_catalog_change(res, ctx)}


async def delete_rows(ctx: RequestContext, key: str, row_keys: list[str]) -> dict[str, Any]:
    res = resource(key)
    _require(ctx, res.write_perm)
    if not res.can_delete:
        raise Forbidden("records here cannot be deleted", code="not_deletable")
    if not 1 <= len(row_keys) <= 200:
        raise ValidationFailed("delete 1–200 records at a time", code="bad_batch")
    try:
        async with db.transaction(ctx) as conn:
            for rk in row_keys:
                key_values = _decode(res, rk)
                prev = await _load(conn, res, key_values)
                check_scope(ctx, res, prev, write=True)
                if key in hooks.BEFORE:
                    await hooks.BEFORE[key](conn, ctx, "delete", {}, prev)
                await db.fetch_one(conn, *sqlgen.build_delete(res, key_values))
                if key in hooks.AFTER:
                    await hooks.AFTER[key](conn, ctx, "delete", prev, None)
                await audit(conn, ctx, action=f"admin.{key}.{'deactivate' if res.soft_delete else 'delete'}",
                            target_type=key, target_id=_uuid_or_none(prev), before=_jsonable(prev))
    except DBAPIError as exc:
        raise _db_error(exc) from exc
    return {"deleted": len(row_keys), "soft": bool(res.soft_delete), "catalog": await _after_catalog_change(res, ctx)}


async def run_action(ctx: RequestContext, key: str, row_key: str, action_key: str, reason: str | None) -> dict[str, Any]:
    res = resource(key)
    _require(ctx, res.write_perm)
    act = next((a for a in res.actions if a.key == action_key), None)
    fn = hooks.ACTIONS.get((key, action_key))
    if act is None or fn is None:
        raise NotFound("unknown action")
    if act.needs_reason and not (reason and reason.strip()):
        raise ValidationFailed("give a reason", code="reason_required")
    try:
        async with db.transaction(ctx) as conn:
            prev = await _load(conn, res, _decode(res, row_key))
            check_scope(ctx, res, prev, write=True)
            result = await fn(conn, ctx, prev, reason.strip() if reason else None)
            await audit(conn, ctx, action=f"admin.{key}.{action_key}", target_type=key, target_id=_uuid_or_none(prev),
                        after={"result": result, "reason": reason})
            row = await _load(conn, res, _decode(res, row_key), lock=False)
    except DBAPIError as exc:
        raise _db_error(exc) from exc
    return {"result": result, "row": {**row, "_key": row_key}}


def _uuid_or_none(row: dict[str, Any]) -> Any:
    v = row.get("id")
    return v if v is not None and hooks.is_uuid(v) else None


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    import json

    out: dict[str, Any] = json.loads(json.dumps(row, default=str))
    return out


# --- dashboard -----------------------------------------------------------------------------------------------

async def dashboard(ctx: RequestContext) -> dict[str, Any]:
    if not ctx.actor.is_staff:
        raise Forbidden("staff only")
    async with db.read_only() as conn:
        kpi = await db.fetch_one(conn, """
            SELECT
              (SELECT count(*) FROM identity.users WHERE deleted_at IS NULL)                         AS users,
              (SELECT count(*) FROM identity.users WHERE created_at > now() - interval '7 days')      AS users_7d,
              (SELECT count(*) FROM listing.listings WHERE status = 'active' AND deleted_at IS NULL)  AS listings_active,
              (SELECT count(*) FROM listing.listings WHERE created_at > now() - interval '7 days')    AS listings_7d,
              (SELECT count(*) FROM listing.listings WHERE status = 'pending_review')                 AS pending_review,
              (SELECT count(*) FROM trust.reports WHERE status = 'open')                              AS open_reports,
              (SELECT count(*) FROM trust.moderation_cases WHERE status <> 'resolved')                AS open_cases,
              (SELECT count(*) FROM identity.verifications WHERE status IN ('pending','in_review'))   AS pending_verifications,
              (SELECT count(*) FROM messaging.messages WHERE created_at > now() - interval '24 hours') AS messages_24h,
              (SELECT count(*) FROM negotiation.negotiations WHERE status = 'open')                   AS open_negotiations,
              (SELECT count(*) FROM deal.deals WHERE outcome IS NULL)                                  AS open_deals,
              (SELECT count(*) FROM deal.deals WHERE outcome = 'completed'
                 AND completed_at > now() - interval '30 days')                                       AS deals_completed_30d,
              (SELECT count(*) FROM core.outbox_events WHERE published_at IS NULL)                    AS events_backlog,
              (SELECT coalesce(sum(CASE WHEN direction = 'credit' THEN amount ELSE -amount END), 0)
                 FROM payment.ledger_entries e WHERE account_code LIKE 'revenue:%'
                 AND NOT EXISTS (SELECT 1 FROM payment.payments p WHERE p.id = e.payment_id AND p.provider = 'test')
                 AND occurred_at > now() - interval '30 days')                                        AS revenue_30d_minor
        """)
        by_status = await db.fetch_all(conn, "SELECT status, count(*) AS n FROM listing.listings WHERE deleted_at IS NULL "
                                             "GROUP BY status ORDER BY n DESC")
        by_category = await db.fetch_all(
            conn, "SELECT c.path::text AS path, c.name_i18n, count(l.id) AS n FROM catalog.categories c "
                  "LEFT JOIN listing.listings l ON l.category_id = c.id AND l.status = 'active' "
                  "WHERE c.is_leaf GROUP BY c.id ORDER BY n DESC, c.path LIMIT 12")
        daily = await db.fetch_all(
            conn, "SELECT d::date AS day, "
                  "(SELECT count(*) FROM listing.listings WHERE created_at::date = d::date) AS listings, "
                  "(SELECT count(*) FROM identity.users WHERE created_at::date = d::date) AS users "
                  "FROM generate_series(current_date - 29, current_date, interval '1 day') d ORDER BY d")
        recent = await db.fetch_all(conn, "SELECT occurred_at, actor_kind, action, target_type, target_id "
                                          "FROM core.audit_log ORDER BY occurred_at DESC LIMIT 15")
    return {"kpi": kpi, "listings_by_status": by_status, "listings_by_category": by_category, "daily": daily,
            "recent_activity": recent, "system": await system_health()}


async def reindex_search(ctx: RequestContext) -> dict[str, Any]:
    _require(ctx, "listings.write")
    from vendii.modules.search.indexer import reindex_all

    async with db.transaction(ctx) as conn:
        n = await reindex_all(conn)
        await audit(conn, ctx, action="search.reindex", target_type="search", target_id=None, after={"listings": n})
    return {"listings": n}


async def system_health() -> dict[str, Any]:
    """Is the background worker alive? (relay heartbeat, consumers, oldest waiting event, last delivery error)."""
    import time

    from vendii.core.redis import redis

    now = int(time.time())
    beats: dict[str, int | None] = {}
    try:
        from vendii.workers.consumers import GROUPS

        groups = list(GROUPS)
    except Exception:  # the worker's dependencies are missing here (tests): report what we can
        groups = []
    try:
        keys = ["vendii:hb:relay", *[f"vendii:hb:group:{g}" for g in groups]]
        vals = await redis().mget(keys)
        for k, v in zip(keys, vals, strict=True):
            beats[k.removeprefix("vendii:hb:")] = now - int(v) if v else None
        redis_ok = True
    except Exception:
        redis_ok = False
    async with db.read_only() as conn:
        backlog = await db.fetch_one(conn, """
            SELECT count(*) AS waiting, EXTRACT(EPOCH FROM now() - min(occurred_at))::int AS oldest_s,
                   max(attempts) AS attempts,
                   (SELECT last_error FROM core.outbox_events WHERE published_at IS NULL AND last_error IS NOT NULL
                     ORDER BY occurred_at DESC LIMIT 1) AS last_error
              FROM core.outbox_events WHERE published_at IS NULL""")
    from vendii.config import get_settings

    relay_age = beats.get("relay")
    stale = [g for g in groups if beats.get(f"group:{g}") is None]
    return {"embedded_worker": get_settings().embedded_worker, "redis_ok": redis_ok,
            "relay_alive": relay_age is not None and relay_age < 90, "relay_seen_s_ago": relay_age,
            "consumers_alive": len(groups) - len(stale), "consumers_total": len(groups), "consumers_down": stale,
            **dict(backlog or {})}


async def moderation_queue(ctx: RequestContext, limit: int) -> list[dict[str, Any]]:
    _require(ctx, "listings.read")
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, """
            SELECT l.id, l.public_code, l.title, l.description, l.status, l.created_at, l.price_amount, l.price_currency,
                   l.price_period, l.transaction_type, l.attributes, l.risk_level, l.quality_score,
                   c.path::text AS category_path, c.name_i18n AS category_name, loc.name_i18n AS location_name,
                   a.display_name AS seller_name, a.id AS seller_account_id, a.created_at AS seller_since,
                   (SELECT count(*) FROM listing.listings x WHERE x.account_id = l.account_id
                      AND x.status IN ('rejected')) AS seller_rejections,
                   (SELECT count(*) FROM trust.signals s WHERE s.subject_type = 'account' AND s.subject_id = a.id
                      AND s.polarity = 'negative') AS seller_negative_signals,
                   (SELECT jsonb_agg(v.storage_key ORDER BY lm.position) FROM listing.listing_media lm
                      JOIN media.variants v ON v.asset_id = lm.asset_id AND v.variant = 'card_640'
                     WHERE lm.listing_id = l.id) AS photos,
                   (SELECT count(*) FROM trust.reports r WHERE r.subject_type = 'listing' AND r.subject_id = l.id
                      AND r.status = 'open') AS open_reports
              FROM listing.listings l
              JOIN catalog.categories c ON c.id = l.category_id
              JOIN identity.accounts a ON a.id = l.account_id
              LEFT JOIN geo.locations loc ON loc.id = l.location_id
             WHERE (l.status = 'pending_review' OR (l.status = 'active' AND EXISTS (
                     SELECT 1 FROM trust.reports r WHERE r.subject_type = 'listing' AND r.subject_id = l.id
                       AND r.status = 'open')))
               AND (CAST(:scope AS text[]) IS NULL OR l.country_code::text = ANY(CAST(:scope AS text[])))
             ORDER BY (l.status = 'pending_review') DESC, l.created_at
             LIMIT :lim
        """, {"lim": limit, "scope": sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None})
    return [{**r, "_key": encode_key([r["id"]])} for r in rows]


async def catalog_tree(ctx: RequestContext) -> list[dict[str, Any]]:
    _require(ctx, "catalog.read")
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, """
            SELECT c.id, c.sector_key, c.parent_id, c.slug, c.path::text AS path, c.depth, c.name_i18n, c.icon,
                   c.is_active, c.is_leaf, c.sort_order, c.current_schema_version,
                   (SELECT count(*) FROM catalog.category_attributes ca WHERE ca.category_id = c.id) AS own_attributes,
                   (SELECT count(*) FROM listing.listings l WHERE l.category_id = c.id AND l.status = 'active') AS active_listings,
                   coalesce((SELECT array_agg(t.transaction_type ORDER BY t.transaction_type)
                               FROM catalog.category_transaction_types t WHERE t.category_id = c.id), '{}') AS transaction_types
              FROM catalog.categories c ORDER BY c.path""")
    return [{**r, "_key": encode_key([r["id"]])} for r in rows]


async def catalog_preview(ctx: RequestContext, category_id: Any) -> dict[str, Any]:
    """Compile without saving: what the form and filters WOULD look like, or why it cannot compile."""
    from vendii.modules.catalog.compiler import CompileError, compile_category
    from vendii.modules.catalog.service import load_compile_input

    _require(ctx, "catalog.read")
    async with db.read_only() as conn:
        try:
            compiled = compile_category(await load_compile_input(conn, category_id, 0))
        except CompileError as exc:
            return {"ok": False, "error": str(exc)}
    return {"ok": True, "json_schema": compiled.json_schema, "ui_schema": compiled.ui_schema}
