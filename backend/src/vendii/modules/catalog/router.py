from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Response

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.deps import Ctx, require_staff
from vendii.core.i18n import pick
from vendii.modules.catalog import service
from vendii.modules.catalog.validation import collect_errors

router = APIRouter(tags=["catalog"])


@router.get("/v1/catalog/sectors")
async def sectors(ctx: Ctx, response: Response) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, "SELECT key, name_i18n, icon, capabilities, launched_countries "
                                        "FROM catalog.sectors WHERE is_active AND (launched_countries = '{}' "
                                        "OR :cc = ANY(launched_countries)) ORDER BY sort_order", {"cc": ctx.country})
    response.headers["Cache-Control"] = "public, max-age=300"
    response.headers["Vary"] = "X-Country, Accept-Language"
    return [{**r, "name": pick(r["name_i18n"], ctx.actor.locale)} for r in rows]


@router.get("/v1/catalog/categories")
async def categories(ctx: Ctx, response: Response, sector: str | None = None) -> list[dict[str, Any]]:
    """Flat list ordered by depth; clients build the tree from parent_id."""
    async with db.read_only() as conn:
        rows = await service.category_tree(conn, sector, ctx.country)
    response.headers["Cache-Control"] = "public, max-age=300"
    response.headers["Vary"] = "X-Country, Accept-Language"
    return [{**r, "name": pick(r["name_i18n"], ctx.actor.locale)} for r in rows]


@router.get("/v1/catalog/categories/{category_id}/schema")
async def category_schema(category_id: uuid.UUID, response: Response, transaction_type: str | None = None,
                          version: int | None = None) -> dict[str, Any]:
    """Form + filter layout and the JSON Schema used to validate listings (for one tx type or all)."""
    async with db.read_only() as conn:
        row = await service.get_schema(conn, category_id, version)
    js, ui = row["json_schema"], row["ui_schema"]
    if transaction_type:
        js = {**js, "$defs": {transaction_type: js["$defs"][transaction_type]}} if transaction_type in js["$defs"] else js
        ui = {**ui, "by_transaction_type": {k: v for k, v in ui["by_transaction_type"].items() if k == transaction_type}}
    response.headers["Cache-Control"] = "public, max-age=60" if version is None else "public, max-age=31536000, immutable"
    return {"category_id": category_id, "version": row["version"], "json_schema": js, "ui_schema": ui}


@router.post("/v1/catalog/categories/{category_id}/validate")
async def validate(category_id: uuid.UUID, body: dict[str, Any], transaction_type: str,
                   draft: bool = False) -> dict[str, Any]:
    """Live form validation without saving anything."""
    async with db.read_only() as conn:
        row = await service.get_schema(conn, category_id)
    errors = collect_errors(row["json_schema"], transaction_type, body, draft=draft)
    return {"valid": not errors, "errors": [e.as_dict() for e in errors]}


@router.post("/v1/admin/catalog/categories/{category_id}/publish")
async def publish(category_id: uuid.UUID, ctx: RequestContext = require_staff("catalog.write")) -> dict[str, int]:  # noqa: B008
    async with db.transaction(ctx) as conn:
        return {"version": await service.publish(conn, ctx, category_id)}


@router.post("/v1/admin/catalog/publish-all")
async def publish_all(ctx: RequestContext = require_staff("catalog.write")) -> dict[str, Any]:  # noqa: B008
    async with db.transaction(ctx) as conn:
        return await service.publish_all_safe(conn, ctx)
