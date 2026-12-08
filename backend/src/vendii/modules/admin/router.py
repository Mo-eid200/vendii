"""Owner Dashboard API. Everything under /v1/admin requires a staff session; each section checks
its own '<area>.read' / '<area>.write' permission."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from vendii.core.context import RequestContext
from vendii.core.deps import UserCtx
from vendii.core.errors import Forbidden
from vendii.modules.admin import service


async def staff_ctx(ctx: UserCtx) -> RequestContext:
    """Permissions and country scope are read from the database on every request, so a role change
    or removal takes effect immediately (not when the 15-minute access token expires)."""
    from dataclasses import replace

    from vendii.core import db
    from vendii.core.platform_settings import setting

    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, "SELECT r.permissions, m.country_scope FROM admin.staff_members m "
                  "JOIN admin.staff_roles r ON r.key = m.role_key WHERE m.user_id = :u", {"u": ctx.actor.user_id})
        require_mfa = bool(await setting(conn, "admin.require_mfa", True))
        has_factor = bool(await db.fetch_val(conn, "SELECT 1 FROM identity.mfa_factors WHERE user_id = :u "
                                                   "AND kind = 'totp' AND verified_at IS NOT NULL", {"u": ctx.actor.user_id}))
    if not rows:
        raise Forbidden("staff only", code="staff_only")
    perms = frozenset(p for r in rows for p in r["permissions"])
    scopes = [r["country_scope"] for r in rows]
    countries = None if any(s is None for s in scopes) else frozenset(c.strip() for s in scopes for c in s)
    if require_mfa and not ctx.actor.mfa:
        raise Forbidden("sign in with your authenticator code to open the dashboard",
                        code="mfa_setup_required" if not has_factor else "mfa_required")
    return replace(ctx, actor=replace(ctx.actor, kind="staff", staff_permissions=perms, staff_countries=countries))


Staff = Annotated[RequestContext, Depends(staff_ctx)]
router = APIRouter(prefix="/v1/admin", tags=["owner dashboard"])


def _filters(request: Request) -> dict[str, str]:
    return {k[2:]: v for k, v in request.query_params.items() if k.startswith("f.")}


@router.get("/meta")
async def meta(ctx: Staff) -> dict[str, Any]:
    return service.meta(ctx)


@router.get("/dashboard")
async def dashboard(ctx: Staff) -> dict[str, Any]:
    return await service.dashboard(ctx)


@router.post("/system/reindex")
async def system_reindex(ctx: Staff) -> dict[str, Any]:
    """Rebuild every live listing's search card (home rows, sections, search) in one go."""
    return await service.reindex_search(ctx)


@router.get("/moderation/queue")
async def moderation_queue(ctx: Staff, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    return await service.moderation_queue(ctx, limit)


@router.get("/catalog/tree")
async def catalog_tree(ctx: Staff) -> list[dict[str, Any]]:
    return await service.catalog_tree(ctx)


@router.get("/catalog/categories/{category_id}/preview")
async def catalog_preview(category_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    return await service.catalog_preview(ctx, category_id)


class LaunchIn(BaseModel):
    copy_from: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    sectors: list[str] | None = None
    go_live: bool = False


@router.get("/countries/{code}/readiness")
async def country_readiness(code: str, ctx: Staff) -> dict[str, Any]:
    from vendii.core import db
    from vendii.modules.admin.countries import readiness
    from vendii.modules.admin.service import _require

    _require(ctx, "geo.read")
    async with db.read_only() as conn:
        return await readiness(conn, code.upper())


@router.post("/countries/{code}/launch")
async def country_launch(code: str, body: LaunchIn, ctx: Staff) -> dict[str, Any]:
    from vendii.core import db
    from vendii.modules.admin.countries import launch
    from vendii.modules.admin.service import _require

    _require(ctx, "geo.write")
    if ctx.actor.staff_countries is not None:
        raise Forbidden("only unrestricted admins can launch countries", code="out_of_scope")
    async with db.transaction(ctx) as conn:
        return await launch(conn, ctx, code.upper(), copy_from=body.copy_from, sectors=body.sectors, go_live=body.go_live)


@router.get("/r/{resource}")
async def list_rows(
    resource: str,
    request: Request,
    ctx: Staff,
    q: Annotated[str | None, Query(max_length=120)] = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    include_deleted: bool = False,
) -> dict[str, Any]:
    """Filters: f.<field>=<value> (f.<field>=__null__ for empty)."""
    return await service.list_rows(ctx, resource, q=q, filters=_filters(request), sort=sort, page=page,
                                   page_size=page_size, include_deleted=include_deleted)


@router.get("/r/{resource}/lookup")
async def lookup(resource: str, ctx: Staff, q: str | None = None, ids: str | None = None) -> list[dict[str, Any]]:
    return await service.lookup(ctx, resource, q, [i for i in (ids or "").split(",") if i] or None)


@router.get("/r/{resource}/export.csv")
async def export(resource: str, request: Request, ctx: Staff, q: str | None = None) -> Response:
    body = await service.export_csv(ctx, resource, q, _filters(request))
    return Response("﻿" + body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{resource}.csv"'})


@router.get("/r/{resource}/{key}")
async def get_row(resource: str, key: str, ctx: Staff) -> dict[str, Any]:
    return await service.get_row(ctx, resource, key)


@router.post("/r/{resource}", status_code=201)
async def create(resource: str, body: dict[str, Any], ctx: Staff) -> dict[str, Any]:
    return await service.create_row(ctx, resource, body)


@router.patch("/r/{resource}/{key}")
async def update(resource: str, key: str, body: dict[str, Any], ctx: Staff) -> dict[str, Any]:
    return await service.update_row(ctx, resource, key, body)


@router.delete("/r/{resource}/{key}")
async def delete(resource: str, key: str, ctx: Staff) -> dict[str, Any]:
    return await service.delete_rows(ctx, resource, [key])


class BulkDelete(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=200)


@router.post("/r/{resource}/bulk-delete")
async def bulk_delete(resource: str, body: BulkDelete, ctx: Staff) -> dict[str, Any]:
    return await service.delete_rows(ctx, resource, body.keys)


class ActionIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


@router.post("/r/{resource}/{key}/actions/{action}")
async def run_action(resource: str, key: str, action: str, ctx: Staff, body: ActionIn | None = None) -> dict[str, Any]:
    return await service.run_action(ctx, resource, key, action, body.reason if body else None)
