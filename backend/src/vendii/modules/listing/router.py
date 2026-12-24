from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from vendii.core import db
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.modules.listing import agency, feeds, mediation, projects, rentals, service
from vendii.modules.listing import schemas as s

router = APIRouter(tags=["listings"])


@router.post("/v1/listings", response_model=s.ListingOut, status_code=201,
             dependencies=[limit("listing_create", per_ip=60, window_s=3600, per_user=40)])
async def create(body: s.ListingCreate, ctx: UserCtx, settings: SettingsDep) -> s.ListingOut:
    return await service.create(settings, ctx, body)


@router.get("/v1/listings/{listing_id}", response_model=s.ListingOut)
async def get(listing_id: uuid.UUID, ctx: Ctx, settings: SettingsDep) -> s.ListingOut:
    return await service.get(settings, ctx, listing_id)


@router.get("/v1/l/{code}", response_model=s.ListingOut)
async def get_by_code(code: str, ctx: Ctx, settings: SettingsDep, response: Response) -> s.ListingOut:
    out = await service.get_by_code(settings, ctx, code)
    if not out.is_owner:
        response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=300"
        response.headers["Vary"] = "Accept-Language, Authorization"
    return out


@router.patch("/v1/listings/{listing_id}", response_model=s.ListingOut)
async def update(listing_id: uuid.UUID, body: s.ListingPatch, ctx: UserCtx, settings: SettingsDep) -> s.ListingOut:
    return await service.update(settings, ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/publish", response_model=s.ListingOut)
async def publish(listing_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> s.ListingOut:
    return await service.publish(settings, ctx, listing_id)


@router.post("/v1/listings/{listing_id}/renew", response_model=s.ListingOut)
async def renew(listing_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> s.ListingOut:
    """Another full term: 30 days, or 6 months with a paid plan."""
    return await service.renew(settings, ctx, listing_id)


@router.post("/v1/listings/{listing_id}/status", response_model=s.ListingOut)
async def status(listing_id: uuid.UUID, body: s.StatusChange, ctx: UserCtx, settings: SettingsDep) -> s.ListingOut:
    return await service.change_status(settings, ctx, listing_id, body)


@router.put("/v1/listings/{listing_id}/media", response_model=s.ListingOut)
async def media(listing_id: uuid.UUID, body: s.MediaAttach, ctx: UserCtx, settings: SettingsDep) -> s.ListingOut:
    return await service.attach_media(settings, ctx, listing_id, body)


class ShowcasePlan(BaseModel):
    asset_id: uuid.UUID
    label: str | None = Field(default=None, max_length=60)


class ShowcaseIn(BaseModel):
    video_url: str | None = Field(default=None, max_length=500)
    tour_url: str | None = Field(default=None, max_length=500)
    viewings_enabled: bool = True
    virtual_viewings: bool = True
    floor_plans: list[ShowcasePlan] = Field(default_factory=list, max_length=10)


@router.put("/v1/listings/{listing_id}/showcase")
async def showcase(listing_id: uuid.UUID, body: ShowcaseIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Video tour, 3D tour and floor plans of a property listing, and whether it takes viewing requests."""
    from vendii.modules.listing import showcase as sc

    return await sc.update(settings, ctx, listing_id, video_url=body.video_url, tour_url=body.tour_url,
                           viewings_enabled=body.viewings_enabled, virtual_viewings=body.virtual_viewings,
                           floor_plans=[(p.asset_id, p.label) for p in body.floor_plans])


class VerificationIn(BaseModel):
    method: Literal["documents", "visit"]
    document_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    note: str | None = Field(default=None, max_length=1000)


@router.get("/v1/listings/{listing_id}/verification")
async def verification(listing_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Where the listing's "Verified" check stands, for its owner or the broker who manages it."""
    from vendii.modules.listing import verification as vf

    return await vf.get(settings, ctx, listing_id)


@router.post("/v1/listings/{listing_id}/verification", status_code=201,
             dependencies=[limit("listing_verification", per_ip=30, window_s=3600, per_user=20)])
async def request_verification(listing_id: uuid.UUID, body: VerificationIn, ctx: UserCtx,
                               settings: SettingsDep) -> dict[str, Any]:
    """Ask staff to check a property listing: ownership papers, or a visit."""
    from vendii.modules.listing import verification as vf

    return await vf.request(settings, ctx, listing_id, method=body.method,
                            document_asset_ids=body.document_asset_ids, note=body.note)


@router.delete("/v1/listings/{listing_id}/verification", status_code=204)
async def withdraw_verification(listing_id: uuid.UUID, ctx: UserCtx) -> None:
    from vendii.modules.listing import verification as vf

    await vf.withdraw(ctx, listing_id)


@router.put("/v1/listings/{listing_id}/save", status_code=204)
async def save(listing_id: uuid.UUID, ctx: UserCtx) -> None:
    await service.save(ctx, listing_id, True)


@router.delete("/v1/listings/{listing_id}/save", status_code=204)
async def unsave(listing_id: uuid.UUID, ctx: UserCtx) -> None:
    await service.save(ctx, listing_id, False)


@router.get("/v1/me/listings")
async def mine(
    ctx: UserCtx,
    status: str | None = None,
    limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 30,
    before: datetime | None = None,
    handled: Annotated[Literal["me"] | None, Query()] = None,
) -> list[dict[str, Any]]:
    return await service.my_listings(ctx, status, limit_, before, mine_only=handled == "me")


@router.post("/v1/listings/{listing_id}/view", dependencies=[limit("view", per_ip=600, window_s=3600)])
async def view(listing_id: uuid.UUID, ctx: Ctx) -> dict[str, int]:
    return await service.record_view(ctx, listing_id)


@router.get("/v1/me/listings/{listing_id}/stats")
async def stats(listing_id: uuid.UUID, ctx: UserCtx,
                days: Annotated[int, Query(ge=7, le=180)] = 30) -> dict[str, Any]:
    return await service.seller_stats(ctx, listing_id, days)


@router.get("/v1/me/dashboard")
async def dashboard(ctx: UserCtx) -> dict[str, Any]:
    return await service.seller_overview(ctx)



# --- seller tools: import, assistant, price insight, similar --------------------------------------------------

class ImportIn(BaseModel):
    url: str | None = Field(default=None, max_length=2000, pattern=r"^https?://")
    text: str | None = Field(default=None, max_length=20_000)
    # the ad's page as the seller's own browser shows it (VENDII button or a saved page), for sites that
    # refuse servers; parsed only, never fetched. 3 MB like a fetched page.
    html: str | None = Field(default=None, max_length=3_000_000)
    attested: bool = False                  # "this ad is mine and I may republish it"
    category_id: uuid.UUID | None = None
    # the kind of ad, chosen (or confirmed) before the page is read: the category is guessed inside it
    sector: Literal["real_estate", "vehicles", "jobs"] | None = None


@router.post("/v1/listings/import/preview", dependencies=[limit("import", per_ip=60, window_s=3600)])
async def import_preview(body: ImportIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Read one page (or pasted text) and return a pre-filled draft; nothing is saved yet."""
    from vendii.modules.listing import tools

    return await tools.import_preview(settings, ctx, url=body.url, text=body.text, attested=body.attested,
                                      category_id=body.category_id, html=body.html, sector=body.sector)


class ImportImagesIn(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=40)


@router.post("/v1/media/import", status_code=202)
async def import_images(body: ImportImagesIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Copy the seller's photos from the imported page; poll GET /v1/media/{id} until 'ready'."""
    from vendii.modules.listing import tools

    return {"items": await tools.import_images(settings, ctx, body.urls)}


class AssistIn(BaseModel):
    category_id: uuid.UUID
    transaction_type: str | None = None
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    attributes: dict[str, Any] = {}
    price_amount: int | None = Field(default=None, ge=0)
    price_currency: str | None = Field(default=None, min_length=3, max_length=3)
    location_id: uuid.UUID | None = None
    photos: int = Field(default=0, ge=0, le=100)


@router.post("/v1/listings/assist")
async def assist_draft(body: AssistIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    from vendii.modules.listing import tools

    return await tools.assist(settings, ctx, draft=body.model_dump())


@router.get("/v1/listings/{listing_id}/assist")
async def assist_listing(listing_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    from vendii.modules.listing import tools

    return await tools.assist(settings, ctx, listing_id=listing_id)


class EstimateIn(BaseModel):
    category_id: uuid.UUID
    transaction_type: str = Field(max_length=20)
    location_id: uuid.UUID | None = None
    attributes: dict[str, Any] = {}
    price_amount: int | None = Field(default=None, ge=0)
    price_currency: str = Field(default="EUR", min_length=3, max_length=3)


@router.post("/v1/listings/price-estimate", dependencies=[limit("price_estimate", per_ip=120, window_s=60)])
async def price_estimate(body: EstimateIn, ctx: Ctx) -> dict[str, Any]:
    """Usual price range for the type, deal and area being posted (shown under the map while posting)."""
    from vendii.modules.listing import tools

    return {"insight": await tools.price_estimate(ctx, category_id=body.category_id, tx=body.transaction_type,
                                                  location_id=body.location_id, attributes=body.attributes,
                                                  price_amount=body.price_amount, currency=body.price_currency)}


@router.get("/v1/listings/{listing_id}/price-insight")
async def price_insight(listing_id: uuid.UUID, ctx: Ctx) -> dict[str, Any]:
    from vendii.modules.listing import tools

    return {"insight": await tools.price_insight(ctx, listing_id)}


@router.get("/v1/listings/{listing_id}/similar")
async def similar(listing_id: uuid.UUID, ctx: Ctx, settings: SettingsDep,
                  limit_: Annotated[int, Query(alias="limit", ge=1, le=24)] = 8) -> dict[str, Any]:
    from vendii.modules.listing import tools

    return {"items": await tools.similar(settings, ctx, listing_id, limit_)}


@router.get("/v1/me/photo-allowance")
async def my_photo_allowance(ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    """How many photos (and how long a video) a listing of the acting account may carry, for the uploader to show
    before upload."""
    from vendii.modules.media.service import max_upload_bytes

    async with db.read_only() as conn:
        out = await service.photo_allowance(conn, ctx.actor.require_account())
    return out | {"video_max_bytes": max_upload_bytes(settings, "video", "listing")}


# --- agency tools: feeds, leads, team ---------------------------------------------------------------------------

@router.get("/v1/business/feeds")
async def feeds_list(ctx: UserCtx) -> dict[str, Any]:
    return await feeds.list_feeds(ctx)


@router.post("/v1/business/feeds", status_code=201, dependencies=[limit("feed_create", per_ip=30, window_s=3600, per_user=10)])
async def feeds_create(body: feeds.FeedIn, ctx: UserCtx) -> dict[str, Any]:
    return await feeds.create_feed(ctx, body)


@router.patch("/v1/business/feeds/{feed_id}")
async def feeds_update(feed_id: uuid.UUID, body: feeds.FeedPatch, ctx: UserCtx) -> dict[str, Any]:
    return await feeds.update_feed(ctx, feed_id, body)


@router.delete("/v1/business/feeds/{feed_id}", status_code=204)
async def feeds_delete(feed_id: uuid.UUID, ctx: UserCtx) -> None:
    await feeds.delete_feed(ctx, feed_id)


@router.post("/v1/business/feeds/{feed_id}/run", dependencies=[limit("feed_run", per_ip=30, window_s=3600)])
async def feeds_run(feed_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await feeds.request_run(ctx, feed_id)


@router.get("/v1/business/feeds/{feed_id}/runs")
async def feeds_runs(feed_id: uuid.UUID, ctx: UserCtx, limit: Annotated[int, Query(ge=1, le=50)] = 20) -> dict[str, Any]:
    return {"items": await feeds.runs(ctx, feed_id, limit)}


@router.get("/v1/business/feeds/{feed_id}/items")
async def feeds_items(feed_id: uuid.UUID, ctx: UserCtx, problems: bool = False,
                      limit: Annotated[int, Query(ge=1, le=500)] = 200) -> dict[str, Any]:
    return {"items": await feeds.items(ctx, feed_id, problems_only=problems, limit=limit)}


@router.get("/v1/business/leads")
async def leads_list(ctx: UserCtx, stage: str | None = None, assignee: str | None = None,
                     listing_id: uuid.UUID | None = None, source: str | None = None,
                     limit: Annotated[int, Query(ge=1, le=500)] = 300) -> dict[str, Any]:
    return await agency.leads(ctx, stage=stage, assignee=assignee, listing_id=listing_id, source=source, limit=limit)


@router.get("/v1/business/leads.csv", dependencies=[limit("leads_csv", per_ip=30, window_s=3600)])
async def leads_csv(ctx: UserCtx, stage: str | None = None, assignee: str | None = None) -> Response:
    body = await agency.leads_csv(ctx, stage=stage, assignee=assignee)
    return Response(content="\ufeff" + body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="vendii-leads.csv"', "Cache-Control": "no-store"})


@router.patch("/v1/business/leads/{source}/{source_id}")
async def leads_update(source: Literal["conversation", "viewing"], source_id: uuid.UUID, body: agency.LeadPatch,
                       ctx: UserCtx) -> dict[str, Any]:
    return await agency.update_lead(ctx, source, source_id, body)


@router.put("/v1/business/team/me")
async def team_card(body: agency.TeamMe, ctx: UserCtx) -> dict[str, Any]:
    return await agency.set_my_team_card(ctx, body)


@router.post("/v1/business/team/{user_id}/hide", status_code=204)
async def team_hide(user_id: uuid.UUID, ctx: UserCtx) -> None:
    await agency.hide_member(ctx, user_id)


@router.get("/v1/business/performance")
async def team_performance(ctx: UserCtx, period: Literal["7d", "30d", "90d", "365d"] = "30d") -> dict[str, Any]:
    return await agency.team_performance(ctx, period)


@router.get("/v1/business/performance/{user_id}/listings")
async def member_listings(user_id: uuid.UUID, ctx: UserCtx, state: Literal["live", "closed", "open"] | None = None,
                          limit: Annotated[int, Query(ge=1, le=200)] = 100) -> dict[str, Any]:
    return {"items": await agency.member_listings(ctx, user_id, state, limit)}


# Which colleague handles a company listing. Its own path: /agent is the negotiation agent (negotiation/router.py).
@router.put("/v1/listings/{listing_id}/assignee")
async def listing_agent(listing_id: uuid.UUID, body: agency.AgentIn, ctx: UserCtx) -> dict[str, Any]:
    return await agency.set_listing_agent(ctx, listing_id, body)


# --- new projects (off-plan) ------------------------------------------------------------------------------------

@router.get("/v1/business/projects")
async def projects_mine(ctx: UserCtx) -> dict[str, Any]:
    return await projects.my_projects(ctx)


@router.get("/v1/business/projects/candidates")
async def projects_candidates(ctx: UserCtx) -> dict[str, Any]:
    return {"items": await projects.unit_candidates(ctx)}


@router.post("/v1/business/projects", status_code=201,
             dependencies=[limit("project_create", per_ip=30, window_s=3600, per_user=20)])
async def projects_create(body: projects.ProjectIn, ctx: UserCtx) -> dict[str, Any]:
    return await projects.create_project(ctx, body)


@router.get("/v1/business/projects/{project_id}")
async def projects_get(project_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await projects.get_my_project(ctx, project_id)


@router.patch("/v1/business/projects/{project_id}")
async def projects_update(project_id: uuid.UUID, body: projects.ProjectPatch, ctx: UserCtx) -> dict[str, Any]:
    return await projects.update_project(ctx, project_id, body)


@router.delete("/v1/business/projects/{project_id}", status_code=204)
async def projects_delete(project_id: uuid.UUID, ctx: UserCtx) -> None:
    await projects.delete_project(ctx, project_id)


@router.put("/v1/business/projects/{project_id}/units")
async def projects_units(project_id: uuid.UUID, body: projects.UnitsIn, ctx: UserCtx) -> dict[str, Any]:
    return await projects.set_units(ctx, project_id, body)


@router.post("/v1/business/projects/{project_id}/publish")
async def projects_publish(project_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await projects.publish(ctx, project_id)


@router.post("/v1/business/projects/{project_id}/unpublish")
async def projects_unpublish(project_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await projects.unpublish(ctx, project_id)


@router.post("/v1/business/projects/{project_id}/updates", status_code=201,
             dependencies=[limit("project_update", per_ip=60, window_s=3600, per_user=30)])
async def projects_add_update(project_id: uuid.UUID, body: projects.UpdateIn, ctx: UserCtx) -> dict[str, Any]:
    return await projects.add_update(ctx, project_id, body)


@router.delete("/v1/business/projects/{project_id}/updates/{update_id}")
async def projects_delete_update(project_id: uuid.UUID, update_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await projects.delete_update(ctx, project_id, update_id)


@router.get("/v1/projects")
async def projects_public(
    ctx: Ctx, country: str | None = None, location: Annotated[str | None, Query(max_length=200)] = None,
    stage: str | None = None, handover_by: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    developer: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=60)] = 24, offset: Annotated[int, Query(ge=0, le=5000)] = 0,
) -> dict[str, Any]:
    # A developer's own page lists every project it has, wherever it builds.
    return await projects.public_projects(ctx, country=country or (None if developer else ctx.country), location=location, stage=stage,
                                          handover_by=handover_by, developer=developer, limit=limit, offset=offset)


@router.get("/v1/projects/by-listing/{code}")
async def projects_by_listing(code: str) -> dict[str, Any]:
    return {"project": await projects.project_of_listing(code)}


@router.get("/v1/projects/{slug}")
async def projects_public_one(slug: str, ctx: Ctx) -> dict[str, Any]:
    return await projects.public_project(ctx, slug)


# --- renting: stays by the night or month, applications for a yearly lease ---------------------------------------

class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


@router.get("/v1/listings/{listing_id}/rental")
async def rental(listing_id: uuid.UUID, ctx: Ctx, settings: SettingsDep) -> dict[str, Any]:
    return await rentals.rental(ctx, settings, listing_id)


@router.get("/v1/listings/{listing_id}/rental-terms")
async def rental_terms(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.get_terms(ctx, listing_id)


@router.put("/v1/listings/{listing_id}/rental-terms")
async def rental_terms_put(listing_id: uuid.UUID, body: rentals.TermsIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.put_terms(ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/blocked-dates", status_code=201)
async def rental_block(listing_id: uuid.UUID, body: rentals.BlockIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.block(ctx, listing_id, body)


@router.delete("/v1/listings/{listing_id}/blocked-dates/{block_id}")
async def rental_unblock(listing_id: uuid.UUID, block_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.unblock(ctx, listing_id, block_id)


@router.post("/v1/listings/{listing_id}/rental-calendar",
             dependencies=[limit("rental_ical", per_ip=30, per_user=20, window_s=3600)])
async def rental_ical_rotate(listing_id: uuid.UUID, ctx: UserCtx,
                             off: Annotated[bool, Query()] = False) -> dict[str, Any]:
    return await rentals.rotate_ical(ctx, listing_id, off=off)


@router.get("/v1/rentals/calendar/{token}.ics", include_in_schema=False,
            dependencies=[limit("rental_ical_feed", per_ip=120, window_s=3600)])
async def rental_ical(token: str) -> Response:
    body = await rentals.ical(token)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})


@router.post("/v1/listings/{listing_id}/bookings", status_code=201,
             dependencies=[limit("booking_request", per_ip=60, per_user=20, window_s=3600)])
async def booking_request(listing_id: uuid.UUID, body: rentals.BookingIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.request_booking(ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/applications", status_code=201,
             dependencies=[limit("rental_application", per_ip=30, per_user=10, window_s=3600)])
async def rental_apply(listing_id: uuid.UUID, body: rentals.ApplicationIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.apply(ctx, listing_id, body)


@router.get("/v1/me/rentals")
async def my_rentals(ctx: UserCtx, settings: SettingsDep,
                     role: Annotated[Literal["guest", "host"], Query()] = "guest",
                     scope: Annotated[Literal["open", "past"], Query()] = "open",
                     listing: Annotated[uuid.UUID | None, Query()] = None,
                     limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 50) -> dict[str, Any]:
    return await rentals.mine(ctx, settings, role=role, scope=scope, listing_id=listing, limit=limit_)


@router.get("/v1/bookings/{booking_id}")
async def booking_get(booking_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.get_booking(ctx, booking_id)


@router.post("/v1/bookings/{booking_id}/accept")
async def booking_accept(booking_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.accept(ctx, booking_id)


@router.post("/v1/bookings/{booking_id}/decline")
async def booking_decline(booking_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.decline(ctx, booking_id, body.reason)


@router.post("/v1/bookings/{booking_id}/cancel")
async def booking_cancel(booking_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.cancel(ctx, booking_id, body.reason)


@router.get("/v1/rental-applications/{application_id}")
async def application_get(application_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await rentals.get_application(ctx, settings, application_id)


@router.post("/v1/rental-applications/{application_id}/shortlist")
async def application_shortlist(application_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.shortlist(ctx, application_id)


@router.post("/v1/rental-applications/{application_id}/decline")
async def application_decline(application_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.decline_application(ctx, application_id, body.reason)


@router.post("/v1/rental-applications/{application_id}/approve")
async def application_approve(application_id: uuid.UUID, body: rentals.LeaseIn, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.approve(ctx, application_id, body)


@router.post("/v1/rental-applications/{application_id}/agree")
async def application_agree(application_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.agree(ctx, application_id)


@router.post("/v1/rental-applications/{application_id}/withdraw")
async def application_withdraw(application_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await rentals.withdraw(ctx, application_id)


# --- mediation: a VENDII mediator between the buyer or tenant and the seller's side -------------------------------

@router.get("/v1/listings/{listing_id}/mediation")
async def mediation_quote(listing_id: uuid.UUID, ctx: Ctx) -> dict[str, Any]:
    return await mediation.quote(ctx, listing_id)


@router.post("/v1/listings/{listing_id}/mediation", status_code=201,
             dependencies=[limit("mediation_request", per_ip=30, per_user=10, window_s=3600)])
async def mediation_request(listing_id: uuid.UUID, body: mediation.RequestIn, ctx: UserCtx) -> dict[str, Any]:
    return await mediation.request(ctx, listing_id, body)


@router.get("/v1/me/mediation")
async def my_mediation(ctx: UserCtx, scope: Annotated[Literal["open", "past"], Query()] = "open",
                       limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 50) -> dict[str, Any]:
    return {"items": await mediation.mine(ctx, scope, limit_)}


@router.get("/v1/mediation/{case_id}")
async def mediation_get(case_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await mediation.get(settings, ctx, case_id)


@router.post("/v1/mediation/{case_id}/accept")
async def mediation_accept(case_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await mediation.accept(settings, ctx, case_id)


@router.post("/v1/mediation/{case_id}/decline")
async def mediation_decline(case_id: uuid.UUID, body: ReasonIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await mediation.decline(settings, ctx, case_id, body.reason)


@router.post("/v1/mediation/{case_id}/cancel")
async def mediation_cancel(case_id: uuid.UUID, body: ReasonIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await mediation.cancel(settings, ctx, case_id, body.reason)


@router.post("/v1/mediation/{case_id}/messages",
             dependencies=[limit("mediation_message", per_ip=300, per_user=120, window_s=3600)])
async def mediation_message(case_id: uuid.UUID, body: mediation.MessageIn, ctx: UserCtx,
                            settings: SettingsDep) -> dict[str, Any]:
    return await mediation.message(settings, ctx, case_id, body)


@router.post("/v1/mediation/{case_id}/documents", status_code=201,
             dependencies=[limit("mediation_document", per_ip=120, per_user=60, window_s=3600)])
async def mediation_document(case_id: uuid.UUID, body: mediation.DocumentIn, ctx: UserCtx,
                             settings: SettingsDep) -> dict[str, Any]:
    return await mediation.add_document(settings, ctx, case_id, body)


@router.delete("/v1/mediation/{case_id}/documents/{document_id}")
async def mediation_document_remove(case_id: uuid.UUID, document_id: uuid.UUID, ctx: UserCtx,
                                    settings: SettingsDep) -> dict[str, Any]:
    return await mediation.remove_document(settings, ctx, case_id, document_id)
