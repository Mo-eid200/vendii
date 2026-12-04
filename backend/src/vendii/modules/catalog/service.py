"""Catalog: load rows → compile → publish immutable schema versions; serve schemas with a cache."""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import NotFound, ValidationFailed
from vendii.core.outbox import audit, emit
from vendii.modules.catalog.compiler import (
    AttributeDef,
    CategoryAttribute,
    CategoryNode,
    CompileInput,
    Option,
    compile_category,
)
from vendii.modules.search.query import AttrInfo

_CACHE_TTL = 60.0
_schema_cache: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}
_attr_cache: tuple[float, dict[str, AttrInfo]] | None = None


async def load_compile_input(conn: AsyncConnection, category_id: uuid.UUID, version: int) -> CompileInput:
    chain_rows = await db.fetch_all(
        conn,
        "SELECT c.id, c.path::text AS path, c.name_i18n FROM catalog.categories c "
        "WHERE c.path @> (SELECT path FROM catalog.categories WHERE id = :id) ORDER BY nlevel(c.path)",
        {"id": category_id},
    )
    if not chain_rows:
        raise NotFound("category not found")
    ids = [r["id"] for r in chain_rows]
    ca_rows = await db.fetch_all(conn, "SELECT * FROM catalog.category_attributes WHERE category_id = ANY(:ids)",
                                 {"ids": ids})
    attr_ids = list({r["attribute_id"] for r in ca_rows})
    defs = await db.fetch_all(conn, "SELECT * FROM catalog.attribute_definitions WHERE id = ANY(:ids) "
                                    "OR id IN (SELECT depends_on_attribute_id FROM catalog.attribute_definitions "
                                    "          WHERE id = ANY(:ids))", {"ids": attr_ids})
    opts = await db.fetch_all(conn, "SELECT * FROM catalog.attribute_options WHERE attribute_id = ANY(:ids)",
                              {"ids": [d["id"] for d in defs]})
    tx = await db.fetch_all(conn, "SELECT transaction_type FROM catalog.category_transaction_types "
                                  "WHERE category_id = :id ORDER BY transaction_type", {"id": category_id})

    options_by_attr: dict[str, list[Option]] = {}
    for o in opts:
        options_by_attr.setdefault(str(o["attribute_id"]), []).append(Option(
            id=str(o["id"]), value_key=o["value_key"], label_i18n=o["label_i18n"],
            parent_option_id=str(o["parent_option_id"]) if o["parent_option_id"] else None,
            sort_order=o["sort_order"], is_active=o["is_active"]))
    attributes = {
        str(d["id"]): AttributeDef(
            id=str(d["id"]), key=d["key"], data_type=d["data_type"], label_i18n=d["label_i18n"],
            validation=d["validation"] or {}, unit_kind=d["unit_kind"], canonical_unit=d["canonical_unit"],
            help_i18n=d["help_i18n"], is_pii=d["is_pii"],
            depends_on_attribute_id=str(d["depends_on_attribute_id"]) if d["depends_on_attribute_id"] else None,
            options=options_by_attr.get(str(d["id"]), []))
        for d in defs
    }
    by_cat: dict[str, list[CategoryAttribute]] = {}
    for r in ca_rows:
        by_cat.setdefault(str(r["category_id"]), []).append(CategoryAttribute(
            attribute_id=str(r["attribute_id"]), is_required=r["is_required"], is_filterable=r["is_filterable"],
            filter_widget=r["filter_widget"], is_searchable=r["is_searchable"], show_in_card=r["show_in_card"],
            form_group=r["form_group"], sort_order=r["sort_order"], validation_override=r["validation_override"],
            applies_to_transaction_types=r["applies_to_transaction_types"], is_inherited=r["is_inherited"]))
    chain = [CategoryNode(str(c["id"]), c["path"], c["name_i18n"], by_cat.get(str(c["id"]), [])) for c in chain_rows]
    return CompileInput(chain=chain, attributes=attributes, transaction_types=[t["transaction_type"] for t in tx],
                        version=version)


async def publish(conn: AsyncConnection, ctx: RequestContext | None, category_id: uuid.UUID) -> int:
    """Compile and store the next version. Returns the new version (or the current one if unchanged)."""
    leaf = await db.fetch_one(conn, "SELECT is_leaf, current_schema_version FROM catalog.categories WHERE id = :id "
                                    "FOR UPDATE", {"id": category_id})
    if leaf is None:
        raise NotFound("category not found")
    if not leaf["is_leaf"]:
        raise ValidationFailed("only leaf categories get schemas", code="not_leaf")
    current = leaf["current_schema_version"] or 0
    version = current + 1
    compiled = compile_category(await load_compile_input(conn, category_id, version))
    if current:
        prev = await db.fetch_one(conn, "SELECT json_schema, ui_schema FROM catalog.category_schemas "
                                        "WHERE category_id = :id AND version = :v", {"id": category_id, "v": current})
        if prev and _strip_version(prev["json_schema"]) == _strip_version(compiled.json_schema) \
                and _strip_version(prev["ui_schema"]) == _strip_version(compiled.ui_schema):
            return current
    await db.execute(
        conn,
        "INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema, published_by) "
        "VALUES (:id, :v, CAST(:js AS jsonb), CAST(:ui AS jsonb), :by)",
        {"id": category_id, "v": version, "js": db.jsonb(compiled.json_schema), "ui": db.jsonb(compiled.ui_schema),
         "by": ctx.actor.user_id if ctx else None},
    )
    await db.execute(conn, "UPDATE catalog.categories SET current_schema_version = :v WHERE id = :id",
                     {"v": version, "id": category_id})
    if ctx:
        await audit(conn, ctx, action="catalog.schema_publish", target_type="category", target_id=category_id,
                    after={"version": version})
    await emit(conn, ctx, event_type="catalog.schema_published", aggregate_type="category", aggregate_id=category_id,
               payload={"version": version})
    _schema_cache.clear()
    return version


def _strip_version(doc: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in doc.items() if k not in {"$id", "x-version", "version"}}
    return out


async def publish_all(conn: AsyncConnection, ctx: RequestContext | None) -> dict[str, int]:
    leaves = await db.fetch_all(conn, "SELECT id, path::text AS path FROM catalog.categories WHERE is_leaf AND is_active "
                                      "ORDER BY path")
    return {leaf["path"]: await publish(conn, ctx, leaf["id"]) for leaf in leaves}


async def publish_all_safe(conn: AsyncConnection, ctx: RequestContext | None) -> dict[str, Any]:
    """Publish every active leaf; one broken category never blocks the others (savepoint each)."""
    from vendii.modules.catalog.compiler import CompileError

    leaves = await db.fetch_all(conn, "SELECT id, path::text AS path, current_schema_version FROM catalog.categories "
                                      "WHERE is_leaf AND is_active ORDER BY path")
    published: dict[str, int] = {}
    errors: dict[str, str] = {}
    for leaf in leaves:
        try:
            async with conn.begin_nested():
                version = await publish(conn, ctx, leaf["id"])
            if version != (leaf["current_schema_version"] or 0):
                published[leaf["path"]] = version
        except (CompileError, ValidationFailed, NotFound) as exc:
            errors[leaf["path"]] = str(exc)
    return {"published": published, "errors": errors}


async def get_schema(conn: AsyncConnection, category_id: uuid.UUID, version: int | None = None) -> dict[str, Any]:
    if version is None:
        version = await db.fetch_val(conn, "SELECT current_schema_version FROM catalog.categories WHERE id = :id "
                                           "AND is_active AND is_leaf", {"id": category_id})
        if version is None:
            raise NotFound("this category has no published schema yet", code="schema_missing")
    key = (str(category_id), int(version))
    hit = _schema_cache.get(key)
    if hit and time.monotonic() - hit[0] < _CACHE_TTL:
        return hit[1]
    row = await db.fetch_one(conn, "SELECT version, json_schema, ui_schema FROM catalog.category_schemas "
                                   "WHERE category_id = :id AND version = :v", {"id": category_id, "v": version})
    if row is None:
        raise NotFound("schema version not found")
    _schema_cache[key] = (time.monotonic(), row)
    return row


async def filterable_attributes(conn: AsyncConnection) -> dict[str, AttrInfo]:
    global _attr_cache
    if _attr_cache and time.monotonic() - _attr_cache[0] < _CACHE_TTL:
        return _attr_cache[1]
    rows = await db.fetch_all(conn, "SELECT id, key, data_type FROM catalog.attribute_definitions")
    info = {r["key"]: AttrInfo(str(r["id"]), r["data_type"]) for r in rows}
    _attr_cache = (time.monotonic(), info)
    return info


async def category_tree(conn: AsyncConnection, sector: str | None, country: str | None = None) -> list[dict[str, Any]]:
    rows = await db.fetch_all(
        conn,
        "SELECT c.id, c.sector_key, c.parent_id, c.slug, c.path::text AS path, c.depth, c.name_i18n, c.icon, "
        "c.is_leaf, c.current_schema_version, "
        "coalesce((SELECT array_agg(t.transaction_type ORDER BY tt.sort_order) "
        "          FROM catalog.category_transaction_types t JOIN catalog.transaction_types tt ON tt.key = t.transaction_type "
        "          WHERE t.category_id = c.id), '{}') AS transaction_types "
        "FROM catalog.categories c JOIN catalog.sectors s ON s.key = c.sector_key "
        "WHERE c.is_active AND s.is_active AND (CAST(:sector AS text) IS NULL OR c.sector_key = :sector) "
        "AND (CAST(:cc AS text) IS NULL OR ((s.launched_countries = '{}' OR :cc = ANY(s.launched_countries)) "
        "     AND (c.allowed_countries IS NULL OR :cc = ANY(c.allowed_countries)))) "
        "ORDER BY c.sector_key, c.depth, c.sort_order",
        {"sector": sector, "cc": country},
    )
    return rows
