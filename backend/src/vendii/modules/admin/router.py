"""Owner Dashboard API. Everything under /v1/admin requires a staff session; each section checks
its own '<area>.read' / '<area>.write' permission."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from vendii.core.context import RequestContext
from vendii.core.deps import SettingsDep, UserCtx
from vendii.core.errors import Forbidden
from vendii.modules.admin import service
from vendii.modules.listing import mediation as md
from vendii.modules.notify import broadcasts


async def staff_ctx(ctx: UserCtx) -> RequestContext:
    """Permissions and country scope are read from the database on every request, so a role change
    or removal takes effect immediately (not when the 15-minute access token expires)."""
    from dataclasses import replace

    from vendii.core import db
    from vendii.core.staff import load_staff

    async with db.read_only() as conn:
        grant = await load_staff(conn, ctx.actor.user_id)  # type: ignore[arg-type]
    if grant is None:
        raise Forbidden("staff only", code="staff_only")
    if grant.require_mfa and not ctx.actor.mfa:
        raise Forbidden("sign in with your authenticator code to open the dashboard",
                        code="mfa_setup_required" if not grant.has_factor else "mfa_required")
    return replace(ctx, actor=replace(ctx.actor, kind="staff", staff_permissions=grant.permissions,
                                      staff_countries=grant.countries))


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


@router.get("/invoices")
async def admin_invoices(ctx: Staff, q: str | None = None, test: bool = False) -> dict[str, Any]:
    """Every invoice and credit note, newest first, with this month's totals (test payments left out)."""
    from vendii.modules.billing import invoices

    service._require(ctx, "finance.read")
    return await invoices.staff_list(ctx, q=q, include_test=test)


@router.get("/invoices/{invoice_id}")
async def admin_invoice(invoice_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    from vendii.modules.billing import invoices

    service._require(ctx, "finance.read")
    return await invoices.one(ctx, invoice_id, staff=True)


@router.get("/email-log")
async def admin_email_log(ctx: Staff, q: str | None = None, status: str | None = None) -> dict[str, Any]:
    """Every email the platform sent and what became of it; addresses we stopped writing to."""
    from vendii.modules.notify import email_log

    service._require(ctx, "system.read")
    return await email_log.staff_view(q=q, status=status)


@router.get("/email-templates")
async def admin_email_templates(ctx: Staff, settings: SettingsDep) -> list[dict[str, Any]]:
    """Every email the platform sends, with who it comes from and its languages (the gallery)."""
    from vendii.modules.notify import gallery

    service._require(ctx, "system.read")
    return gallery.catalog(settings)


@router.get("/email-templates/{name}")
async def admin_email_template(name: str, ctx: Staff, locale: str = "en") -> dict[str, str]:
    from vendii.modules.notify import gallery

    service._require(ctx, "system.read")
    return gallery.show(name[:80], locale[:5])


class TemplateTestIn(BaseModel):
    locale: str = Field(default="en", max_length=5)


@router.post("/email-templates/{name}/test")
async def admin_email_template_test(name: str, body: TemplateTestIn, ctx: Staff, settings: SettingsDep) -> dict[str, str]:
    """Sends it to the signed-in staff member's own address only, marked [TEST]."""
    from vendii.modules.notify import gallery

    service._require(ctx, "system.read")
    return await gallery.send_test(settings, ctx, name[:80], body.locale)


@router.get("/team-invitations")
async def admin_team_invitations(ctx: Staff, q: str | None = None, state: str | None = None) -> dict[str, Any]:
    """Every company team invitation: who, which company, joined or not, and how its email did."""
    from vendii.modules.identity import business

    service._require(ctx, "system.read")
    return await business.staff_invites(q=(q or "")[:200] or None, state=state)


@router.delete("/email-suppressions/{email}")
async def admin_unsuppress(email: str, ctx: Staff) -> dict[str, Any]:
    from vendii.modules.notify import email_log

    service._require(ctx, "settings.write")
    return await email_log.unsuppress(ctx, email)


# --- announcements by email (news & offers; opt-in readers only) ----------------------------------------------------

@router.get("/news")
async def admin_news(ctx: Staff) -> dict[str, Any]:
    service._require(ctx, "ads.read")
    return {"items": await broadcasts.list_(ctx), "locales": list(broadcasts.EMAIL_LOCALES)}


@router.post("/news/audience")
async def admin_news_audience(body: broadcasts.Audience, ctx: Staff) -> dict[str, Any]:
    """How many people an audience reaches today (only those who turned news on)."""
    service._require(ctx, "ads.read")
    return {"count": await broadcasts.audience_size(body)}


@router.post("/news")
async def admin_news_create(body: broadcasts.BroadcastIn, ctx: Staff) -> dict[str, Any]:
    service._require(ctx, "ads.write")
    return await broadcasts.create(ctx, body)


@router.get("/news/{broadcast_id}")
async def admin_news_one(broadcast_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    service._require(ctx, "ads.read")
    return await broadcasts.get(ctx, broadcast_id)


@router.put("/news/{broadcast_id}")
async def admin_news_update(broadcast_id: uuid.UUID, body: broadcasts.BroadcastIn, ctx: Staff) -> dict[str, Any]:
    service._require(ctx, "ads.write")
    return await broadcasts.update(ctx, broadcast_id, body)


@router.delete("/news/{broadcast_id}", status_code=204)
async def admin_news_delete(broadcast_id: uuid.UUID, ctx: Staff) -> None:
    service._require(ctx, "ads.write")
    await broadcasts.delete(ctx, broadcast_id)


@router.get("/news/{broadcast_id}/preview")
async def admin_news_preview(broadcast_id: uuid.UUID, ctx: Staff, settings: SettingsDep,
                             locale: Annotated[str, Query(pattern=r"^[a-z]{2}$")] = "en") -> dict[str, Any]:
    service._require(ctx, "ads.read")
    return await broadcasts.preview(settings, ctx, broadcast_id, locale)


@router.post("/news/{broadcast_id}/test")
async def admin_news_test(broadcast_id: uuid.UUID, ctx: Staff, settings: SettingsDep,
                          locale: Annotated[str, Query(pattern=r"^[a-z]{2}$")] = "en") -> dict[str, Any]:
    """Send it to your own address only."""
    service._require(ctx, "ads.write")
    return await broadcasts.send_test(settings, ctx, broadcast_id, locale)


@router.post("/news/{broadcast_id}/send")
async def admin_news_send(broadcast_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    service._require(ctx, "ads.write")
    return await broadcasts.start(ctx, broadcast_id)


@router.post("/news/{broadcast_id}/cancel")
async def admin_news_cancel(broadcast_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    service._require(ctx, "ads.write")
    return await broadcasts.cancel(ctx, broadcast_id)


@router.post("/system/reindex")
async def system_reindex(ctx: Staff) -> dict[str, Any]:
    """Rebuild every live listing's search card (home rows, sections, search) in one go."""
    return await service.reindex_search(ctx)


@router.get("/moderation/queue")
async def moderation_queue(ctx: Staff, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[dict[str, Any]]:
    return await service.moderation_queue(ctx, limit)


class VerificationDecision(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class VerificationRejection(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.get("/listing-verifications")
async def listing_verifications(
    ctx: Staff, settings: SettingsDep,
    status: Literal["pending", "verified", "rejected", "withdrawn", "expired"] = "pending",
    q: Annotated[str | None, Query(max_length=120)] = None,
    limit_: Annotated[int, Query(alias="limit", ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """Property listings whose owners asked for the "Verified" badge (oldest first while pending)."""
    from vendii.modules.listing import verification as vf

    return await vf.queue(settings, ctx, status=status, q=q, limit=limit_)


@router.get("/listing-verifications/{verification_id}")
async def listing_verification(verification_id: uuid.UUID, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    from vendii.modules.listing import verification as vf

    return await vf.detail(settings, ctx, verification_id)


@router.post("/listing-verifications/{verification_id}/approve")
async def approve_listing_verification(verification_id: uuid.UUID, body: VerificationDecision, ctx: Staff,
                                       settings: SettingsDep) -> dict[str, Any]:
    from vendii.modules.listing import verification as vf

    return await vf.approve(settings, ctx, verification_id, body.note)


@router.post("/listing-verifications/{verification_id}/reject")
async def reject_listing_verification(verification_id: uuid.UUID, body: VerificationRejection,
                                      ctx: Staff) -> dict[str, Any]:
    from vendii.modules.listing import verification as vf

    return await vf.reject(ctx, verification_id, body.reason)


# --- mediation desk: VENDII staff between the buyer or tenant and the seller's side ------------------------------

class MediationReason(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.get("/mediation")
async def mediation_desk(
    ctx: Staff,
    status: Literal["requested", "active", "closed", "all"] = "active",
    who: Literal["all", "mine", "unassigned"] = "all",
    q: Annotated[str | None, Query(max_length=120)] = None,
    limit_: Annotated[int, Query(alias="limit", ge=1, le=200)] = 100,
) -> dict[str, Any]:
    return await md.desk(ctx, status=status, who=who, q=q, limit=limit_)


@router.get("/mediation/{case_id}")
async def mediation_case(case_id: uuid.UUID, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    return await md.desk_get(settings, ctx, case_id)


@router.post("/mediation/{case_id}/assign")
async def mediation_assign(case_id: uuid.UUID, body: md.AssignIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    return await md.assign(settings, ctx, case_id, body)


@router.post("/mediation/{case_id}/stage")
async def mediation_stage(case_id: uuid.UUID, body: md.StageIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    return await md.set_stage(settings, ctx, case_id, body)


@router.post("/mediation/{case_id}/fee")
async def mediation_fee(case_id: uuid.UUID, body: md.FeeIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    return await md.set_fee(settings, ctx, case_id, body)


@router.post("/mediation/{case_id}/agreed")
async def mediation_agreed(case_id: uuid.UUID, body: md.AgreedIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    return await md.set_agreed(settings, ctx, case_id, body)


@router.post("/mediation/{case_id}/complete")
async def mediation_complete(case_id: uuid.UUID, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    return await md.complete(settings, ctx, case_id)


@router.post("/mediation/{case_id}/close")
async def mediation_close(case_id: uuid.UUID, body: MediationReason, ctx: Staff,
                          settings: SettingsDep) -> dict[str, Any]:
    return await md.close(settings, ctx, case_id, body.reason)


@router.post("/mediation/{case_id}/messages")
async def mediation_message(case_id: uuid.UUID, body: md.MessageIn, ctx: Staff,
                            settings: SettingsDep) -> dict[str, Any]:
    return await md.desk_message(settings, ctx, case_id, body)


@router.post("/mediation/{case_id}/documents", status_code=201)
async def mediation_document(case_id: uuid.UUID, body: md.DocumentIn, ctx: Staff,
                             settings: SettingsDep) -> dict[str, Any]:
    return await md.desk_add_document(settings, ctx, case_id, body)


@router.delete("/mediation/{case_id}/documents/{document_id}")
async def mediation_document_remove(case_id: uuid.UUID, document_id: uuid.UUID, ctx: Staff,
                                    settings: SettingsDep) -> dict[str, Any]:
    return await md.desk_remove_document(settings, ctx, case_id, document_id)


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
