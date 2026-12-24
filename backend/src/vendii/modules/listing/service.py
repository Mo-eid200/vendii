"""Listing use-cases: draft → validate → publish, edits, lifecycle, media, public read."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound, QuotaExceeded, ValidationFailed
from vendii.core.i18n import pick
from vendii.core.ids import normalize_code, uuid7
from vendii.core.logging import log
from vendii.core.outbox import audit, emit
from vendii.core.platform_settings import setting, setting_int
from vendii.modules.catalog import service as catalog
from vendii.modules.catalog.validation import project, public_attributes, validate_attributes
from vendii.modules.listing import domain
from vendii.modules.listing import schemas as s
from vendii.modules.media.service import public_url

LISTING_COLUMNS = """
  l.*, c.path::text AS category_path, c.name_i18n AS category_name,
  ST_Y(l.public_point::geometry) AS public_lat, ST_X(l.public_point::geometry) AS public_lng,
  ST_Y(l.point::geometry) AS lat, ST_X(l.point::geometry) AS lng,
  loc.path::text AS location_path, loc.name_i18n AS location_name
"""


AFTER_REJECTION = "after_rejection"  # status_reason of a rejected listing its owner reopened


async def _load(conn: AsyncConnection, listing_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(
        conn,
        f"SELECT {LISTING_COLUMNS} FROM listing.listings l JOIN catalog.categories c ON c.id = l.category_id "
        f"LEFT JOIN geo.locations loc ON loc.id = l.location_id WHERE l.id = :id AND l.deleted_at IS NULL"
        f"{' FOR UPDATE OF l' if lock else ''}",
        {"id": listing_id},
    )
    if row is None:
        raise NotFound("listing not found")
    return row


async def show_in_search(conn: AsyncConnection, listing_id: uuid.UUID) -> None:
    """Bring the search card in step right away (home rows, sections, search), not only when the event pipeline
    gets to it. A failure here never undoes the change; the search-indexer consumer retries from the event."""
    from vendii.modules.search.indexer import reindex

    try:
        async with conn.begin_nested():
            await reindex(conn, listing_id)
    except Exception as exc:  # logged; the consumer catches up
        log.warning("search_sync_failed", listing_id=str(listing_id), error=str(exc)[:300])


async def _delegations(conn: AsyncConnection, principal: uuid.UUID, agent: uuid.UUID | None) -> list[domain.Delegation]:
    if agent is None:
        return []
    rows = await db.fetch_all(
        conn,
        "SELECT principal_account_id, agent_account_id, scope, listing_id, permissions FROM identity.delegations "
        "WHERE principal_account_id = :p AND agent_account_id = :a AND status = 'active' "
        "AND starts_at <= now() AND (ends_at IS NULL OR ends_at > now())",
        {"p": principal, "a": agent},
    )
    return [domain.Delegation(r["principal_account_id"], r["agent_account_id"], r["scope"], r["listing_id"],
                              frozenset(r["permissions"])) for r in rows]


async def may_handle(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID) -> bool:
    """Whether the person behind the acting account may change this listing themselves.

    Only business accounts split rights by person (see domain.member_may_handle): an agent changes the listings they
    handle, managers change all. Personal accounts, VENDII staff with listing rights and automated work acting for
    the account (assistants, negotiators) are not limited here; whether the account itself may act is checked apart.
    """
    actor = ctx.actor
    if actor.kind in ("system", "agent") or actor.account_id is None or actor.has_staff("listings.write"):
        return True
    row = await db.fetch_one(conn, """
        SELECT a.kind, m.role,
               (SELECT coalesce(l.agent_user_id, l.created_by_user_id) FROM listing.listings l WHERE l.id = :l) AS handler
          FROM identity.accounts a
          LEFT JOIN identity.organization_members m ON m.organization_id = a.organization_id
                AND m.user_id = :u AND m.removed_at IS NULL
         WHERE a.id = :a""", {"a": actor.account_id, "u": actor.user_id, "l": listing_id})
    if row is None or row["kind"] != "organization":
        return True
    return domain.member_may_handle(row["role"], row["handler"], actor.user_id)


async def require_handler(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID) -> None:
    if not await may_handle(conn, ctx, listing_id):
        raise Forbidden("a colleague handles this listing; a manager can assign it to you", code="listing_not_yours")


async def _role(conn: AsyncConnection, ctx: RequestContext, listing: dict[str, Any], permission: str, *,
                team: bool = True) -> str:
    """'owner' or 'staff' when the actor may act on this listing for `permission`, else Forbidden.

    `team=False` asks only whether the account may act (reading the listing as its owner sees it); every change
    keeps the default, which also holds a business's agents to the listings they handle."""
    if ctx.actor.has_staff("listings.write"):
        return "staff"
    role = domain.acting_role(
        actor_account_id=ctx.actor.account_id, listing_account_id=listing["account_id"],
        managed_by_account_id=listing["managed_by_account_id"], listing_id=listing["id"],
        delegations=await _delegations(conn, listing["account_id"], ctx.actor.account_id), permission=permission)
    if role is None:
        raise Forbidden("you cannot change this listing")
    if team:
        await require_handler(conn, ctx, listing["id"])
    return role


async def _apply_location(conn: AsyncConnection, listing_id: uuid.UUID, loc: s.LocationIn) -> None:
    if not await db.fetch_val(conn, "SELECT 1 FROM geo.locations WHERE id = :id AND is_active", {"id": loc.location_id}):
        raise ValidationFailed("unknown location", code="bad_location")
    if loc.lat is not None and loc.lng is not None:
        plat, plng = domain.public_point(listing_id, loc.lat, loc.lng, loc.precision)
        await db.execute(
            conn,
            "UPDATE listing.listings SET location_id = :loc, location_precision = :prec, address = CAST(:addr AS jsonb), "
            "point = ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography, "
            "public_point = ST_SetSRID(ST_MakePoint(:plng, :plat), 4326)::geography WHERE id = :id",
            {"loc": loc.location_id, "prec": loc.precision, "addr": db.jsonb(loc.address), "lat": loc.lat,
             "lng": loc.lng, "plat": plat, "plng": plng, "id": listing_id},
        )
    else:
        # No pin: show the area centroid (if geo has one) and never claim exactness.
        await db.execute(
            conn,
            "UPDATE listing.listings SET location_id = :loc, location_precision = 'area', address = CAST(:addr AS jsonb), "
            "point = NULL, public_point = (SELECT centroid FROM geo.locations WHERE id = :loc) WHERE id = :id",
            {"loc": loc.location_id, "addr": db.jsonb(loc.address), "id": listing_id},
        )


def _screening(sector: str, questions: list[s.ScreeningQuestion]) -> list[dict[str, Any]]:
    if not questions:
        return []
    if sector != "jobs":
        raise ValidationFailed("screening questions are for job posts", code="screening_jobs_only")
    if len({q.id for q in questions}) != len(questions):
        raise ValidationFailed("each question needs its own id", code="screening_duplicate_id")
    return [q.model_dump() for q in questions]


def public_screening(questions: list[dict[str, Any]] | None, *, owner: bool) -> list[dict[str, Any]]:
    """Applicants see the questions, never which answer the employer prefers or whether it is a must."""
    return [q if owner else {k: v for k, v in q.items() if k not in {"preferred", "must"}} for q in (questions or [])]


async def _eur(conn: AsyncConnection, amount: int | None, currency: str | None) -> int | None:
    if amount is None or currency is None:
        return None
    if currency == "EUR":
        return amount
    rate = await db.fetch_val(conn, "SELECT rate FROM geo.fx_rates WHERE base = :c AND quote = 'EUR' "
                                    "ORDER BY as_of DESC LIMIT 1", {"c": currency})
    return int(amount * rate) if rate else None


def seller_role(seller_type: str | None) -> str | None:
    """Same groups as the SQL function listing.seller_role (search filter)."""
    if seller_type is None:
        return None
    if seller_type in {"owner", "private"}:
        return "owner"
    if seller_type in {"individual_broker", "licensed_agent"}:
        return "broker"
    return "company"


PERSON_SELLER_TYPES = {"owner": "owner", "private": "owner", "individual_broker": "individual_broker",
                       "licensed_agent": "licensed_agent"}


async def listing_seller_type(conn: AsyncConnection, account_id: uuid.UUID, requested: str | None, *,
                              managed: bool = False) -> str:
    """Who is offering it, as buyers filter it: a company's listing carries the company's kind (never 'owner'),
    a person is the owner or a broker (what they picked, else what their profile says)."""
    acc = await db.fetch_one(
        conn, "SELECT a.kind, a.seller_type, o.kind AS org_kind FROM identity.accounts a "
              "LEFT JOIN identity.organizations o ON o.id = a.organization_id WHERE a.id = :a", {"a": account_id})
    if acc is not None and acc["kind"] == "organization":
        return str(await db.fetch_val(conn, "SELECT listing.org_listing_seller_type(:k)", {"k": acc["org_kind"] or "business"}))
    if requested is None:
        return "individual_broker" if managed or (acc and acc["seller_type"] == "broker") else "owner"
    if requested not in PERSON_SELLER_TYPES:
        raise ValidationFailed("pick owner or broker", code="bad_seller_type",
                               details={"fields": [{"field": "seller_type", "code": "bad_seller_type"}]})
    return PERSON_SELLER_TYPES[requested]


async def create(settings: Settings, ctx: RequestContext, body: s.ListingCreate) -> s.ListingOut:
    actor_account = ctx.actor.require_account()
    listing_id = uuid7()
    async with db.transaction(ctx) as conn:
        owner, managed_by = actor_account, None
        if body.on_behalf_of_account_id and body.on_behalf_of_account_id != actor_account:
            dels = await _delegations(conn, body.on_behalf_of_account_id, actor_account)
            if not any("create_listing" in d.permissions and d.scope == "account" for d in dels):
                raise Forbidden("you have no delegation to list for this owner", code="no_delegation")
            owner, managed_by = body.on_behalf_of_account_id, actor_account
        cat = await db.fetch_one(conn, "SELECT id, sector_key, is_leaf, is_active, current_schema_version "
                                       "FROM catalog.categories WHERE id = :id", {"id": body.category_id})
        if cat is None or not cat["is_active"]:
            raise ValidationFailed("unknown category", code="bad_category")
        if not cat["is_leaf"]:
            raise ValidationFailed("pick a more specific category", code="not_leaf")
        schema = await catalog.get_schema(conn, body.category_id)
        validate_attributes(schema["json_schema"], body.transaction_type, body.attributes, draft=True)
        # A listing belongs to the country of its location (else the country the seller is browsing).
        country = ctx.country
        if body.location:
            country = await db.fetch_val(conn, "SELECT country_code FROM geo.locations WHERE id = :l AND is_active",
                                         {"l": body.location.location_id}) or country
        await ensure_available(conn, body.category_id, country)
        seller_type = await listing_seller_type(conn, owner, body.seller_type, managed=managed_by is not None)
        price_amount = body.price.amount
        await db.execute(
            conn,
            """
            INSERT INTO listing.listings
              (id, account_id, managed_by_account_id, created_by_user_id, seller_type, sector_key, category_id,
               transaction_type, schema_version, country_code, title, description, summary, original_locale,
               price_amount, price_currency, price_period, price_negotiable, deposit_amount, price_eur_minor,
               attributes, contact_options, screening)
            VALUES (:id, :acc, :mgr, :uid, :st, :sector, :cat, :tx, :sv, :cc, :title, :desc, :summary, :loc,
                    :pa, :pc, :pp, :pn, :dep, :eur, CAST(:attrs AS jsonb), CAST(:contact AS jsonb), CAST(:screen AS jsonb))
            """,
            {"id": listing_id, "acc": owner, "mgr": managed_by, "uid": ctx.actor.user_id, "st": seller_type,
             "sector": cat["sector_key"], "cat": body.category_id, "tx": body.transaction_type,
             "sv": schema["version"], "cc": country, "title": body.title.strip(), "desc": body.description.strip(),
             "summary": " ".join(body.summary.split()), "loc": body.original_locale, "pa": price_amount,
             "pc": body.price.currency if price_amount is not None else None,
             "pp": body.price.period, "pn": body.price.negotiable, "dep": body.price.deposit_amount,
             "eur": await _eur(conn, price_amount, body.price.currency), "attrs": db.jsonb(body.attributes),
             "contact": db.jsonb(body.contact_options.model_dump()),
             "screen": db.jsonb(_screening(cat["sector_key"], body.screening))},
        )
        await db.execute(conn, "INSERT INTO listing.stats (listing_id) VALUES (:id)", {"id": listing_id})
        if body.source_url:
            from urllib.parse import urlsplit

            await db.execute(conn, "UPDATE listing.listings SET source_url = :u, source_site = :h, imported_at = now() "
                                   "WHERE id = :id", {"u": body.source_url, "h": urlsplit(body.source_url).hostname,
                                                      "id": listing_id})
        if body.location:
            await _apply_location(conn, listing_id, body.location)
        await emit(conn, ctx, event_type="listing.created", aggregate_type="listing", aggregate_id=listing_id)
    return await get(settings, ctx, listing_id)


async def ensure_available(conn: AsyncConnection, category_id: uuid.UUID, country: str) -> None:
    """The category's sector must be launched in the country, and the category allowed there."""
    ok = await db.fetch_val(
        conn,
        "SELECT 1 FROM catalog.categories c JOIN catalog.sectors s ON s.key = c.sector_key "
        "JOIN geo.countries k ON k.code = :cc AND k.is_active "
        "WHERE c.id = :id AND s.is_active AND (s.launched_countries = '{}' OR :cc = ANY(s.launched_countries)) "
        "AND (c.allowed_countries IS NULL OR :cc = ANY(c.allowed_countries))",
        {"id": category_id, "cc": country})
    if not ok:
        raise ValidationFailed("this category is not available in this country yet", code="category_unavailable")


async def update(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, patch: s.ListingPatch) -> s.ListingOut:
    async with db.transaction(ctx) as conn:
        cur = await _load(conn, listing_id, lock=True)
        await _role(conn, ctx, cur, "edit_listing")
        if cur["status"] not in domain.EDITABLE:
            raise ValidationFailed(f"a {cur['status']} listing cannot be edited", code="not_editable")
        sets: dict[str, Any] = {}
        if patch.title is not None:
            sets["title"] = patch.title.strip()
        if patch.description is not None:
            sets["description"] = patch.description.strip()
        if patch.summary is not None:
            sets["summary"] = " ".join(patch.summary.split())
        if patch.contact_options is not None:
            sets["contact_options"] = db.jsonb(patch.contact_options.model_dump())
        if patch.screening is not None:
            sets["screening"] = db.jsonb(_screening(cur["sector_key"], patch.screening))
        if patch.seller_type is not None:
            sets["seller_type"] = await listing_seller_type(conn, cur["account_id"], patch.seller_type,
                                                            managed=cur.get("managed_by_account_id") is not None)
        if patch.price is not None:
            p = patch.price
            sets.update(price_amount=p.amount, price_currency=p.currency if p.amount is not None else None,
                        price_period=p.period, price_negotiable=p.negotiable, deposit_amount=p.deposit_amount,
                        price_eur_minor=await _eur(conn, p.amount, p.currency))
            if cur["price_amount"] and p.amount and p.amount != cur["price_amount"]:
                await audit(conn, ctx, action="listing.price_change", target_type="listing", target_id=listing_id,
                            before={"amount": cur["price_amount"]}, after={"amount": p.amount})
        schema_version = cur["schema_version"]
        if patch.attributes is not None:
            # Edits validate against the newest schema and upgrade the listing to it.
            schema = await catalog.get_schema(conn, cur["category_id"])
            live = cur["status"] in domain.PUBLIC
            validate_attributes(schema["json_schema"], cur["transaction_type"], patch.attributes, draft=not live)
            sets["attributes"] = db.jsonb(patch.attributes)
            schema_version = sets["schema_version"] = schema["version"]
            if live:
                await _write_projections(conn, listing_id, schema["json_schema"], cur["transaction_type"], patch.attributes)
        if sets:
            assignments = ", ".join(
                f"{k} = CAST(:{k} AS jsonb)" if k in {"attributes", "contact_options"} else f"{k} = :{k}" for k in sets)
            await db.execute(conn, f"UPDATE listing.listings SET {assignments} WHERE id = :id", {**sets, "id": listing_id})
        if patch.location is not None:
            await _apply_location(conn, listing_id, patch.location)
        if cur["status"] in domain.PUBLIC:
            await _rescore(conn, listing_id)
        await emit(conn, ctx, event_type="listing.updated", aggregate_type="listing", aggregate_id=listing_id,
                   payload={"fields": sorted(k for k in patch.model_dump(exclude_none=True)),
                            "schema_version": schema_version})
        await show_in_search(conn, listing_id)
    return await get(settings, ctx, listing_id)


async def _write_projections(conn: AsyncConnection, listing_id: uuid.UUID, json_schema: dict[str, Any], tx: str,
                             attributes: dict[str, Any]) -> None:
    proj = project(json_schema, tx, attributes)
    ids = await catalog.filterable_attributes(conn)
    await db.execute(conn, "DELETE FROM listing.attr_numeric WHERE listing_id = :id", {"id": listing_id})
    await db.execute(conn, "DELETE FROM listing.attr_option WHERE listing_id = :id", {"id": listing_id})
    if proj.numeric:
        await db.execute(
            conn,
            "INSERT INTO listing.attr_numeric (listing_id, attribute_id, value) "
            "SELECT :id, CAST(a AS uuid), v FROM unnest(CAST(:a AS text[]), CAST(:v AS numeric[])) AS t(a, v)",
            {"id": listing_id, "a": [ids[k].id for k, _ in proj.numeric], "v": [v for _, v in proj.numeric]})
    if proj.options:
        await db.execute(
            conn,
            "INSERT INTO listing.attr_option (listing_id, attribute_id, option_key) "
            "SELECT :id, CAST(a AS uuid), o FROM unnest(CAST(:a AS text[]), CAST(:o AS text[])) AS t(a, o)",
            {"id": listing_id, "a": [ids[k].id for k, _ in proj.options], "o": [o for _, o in proj.options]})


async def _rescore(conn: AsyncConnection, listing_id: uuid.UUID) -> tuple[int, dict[str, int]]:
    row = await _load(conn, listing_id)
    media = await db.fetch_one(conn, "SELECT count(*) AS n, bool_or(lm.is_cover) AS cover FROM listing.listing_media lm "
                                     "JOIN media.assets a ON a.id = lm.asset_id AND a.kind = 'image' "
                                     "WHERE lm.listing_id = :id", {"id": listing_id})
    schema = await catalog.get_schema(conn, row["category_id"], row["schema_version"])
    sub = schema["json_schema"]["$defs"][row["transaction_type"]]
    optional = [k for k in sub["properties"] if k not in sub.get("required", [])]
    score, parts = domain.quality_score(domain.QualityInput(
        title=row["title"], description=row["description"], image_count=media["n"] if media else 0,
        has_cover=bool(media and media["cover"]), attributes=row["attributes"], optional_attribute_keys=optional,
        has_price=row["price_amount"] is not None, location_precision=row["location_precision"],
        has_location=row["location_id"] is not None))
    await db.execute(conn, "UPDATE listing.listings SET quality_score = :q WHERE id = :id", {"q": score, "id": listing_id})
    return score, parts


async def publish(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, *,
                  notify_owner: bool = True) -> s.ListingOut:
    """`notify_owner=False` is for listings an agency's feed publishes in bulk: the feed page reports them instead."""
    async with db.transaction(ctx) as conn:
        cur = await _load(conn, listing_id, lock=True)
        role = await _role(conn, ctx, cur, "edit_listing")
        if cur["status"] not in {"draft", "expired", "paused"}:
            raise ValidationFailed(f"a {cur['status']} listing cannot be published", code="not_publishable")
        # Contact must be verified before anything goes live (cuts throwaway-account fraud).
        verified = await db.fetch_val(
            conn, "SELECT bool_or(u.phone_verified_at IS NOT NULL OR u.email_verified_at IS NOT NULL) "
                  "FROM identity.users u WHERE u.id = :u", {"u": ctx.actor.user_id})
        if not verified and role != "staff":
            raise Forbidden("verify your phone or email before publishing", code="contact_unverified")
        schema = await catalog.get_schema(conn, cur["category_id"])
        validate_attributes(schema["json_schema"], cur["transaction_type"], cur["attributes"], draft=False)
        problems = []
        if cur["location_id"] is None:
            problems.append({"field": "location", "code": "required", "message": "add where it is"})
        if not await db.fetch_val(conn, "SELECT count(*) FROM listing.listing_media lm JOIN media.assets a "
                                        "ON a.id = lm.asset_id AND a.kind = 'image' WHERE lm.listing_id = :id",
                                  {"id": listing_id}):
            problems.append({"field": "media", "code": "required", "message": "add at least one photo"})
        if role != "staff" and await setting(conn, "profiles.require_logo_for_business", True) and await db.fetch_val(
                conn, "SELECT 1 FROM identity.accounts a JOIN identity.organizations o ON o.id = a.organization_id "
                      "WHERE a.id = :a AND o.logo_media_id IS NULL", {"a": cur["account_id"]}):
            problems.append({"field": "logo", "code": "required", "message": "add your business logo to your profile"})
        if problems:
            raise ValidationFailed("the listing is not ready to publish", details={"fields": problems})

        # Live at once, unless it looks copied from another account (same photos or the very same details),
        # or the owner asked for new accounts' first listings to be reviewed.
        target = "active"
        hold: dict[str, Any] | None = None
        if cur["status"] == "draft" and role != "staff" and cur["status_reason"] == AFTER_REJECTION:
            # Staff turned this listing down: after the owner's changes a person looks again before it goes live.
            hold = {"reason": AFTER_REJECTION}
        elif cur["status"] == "draft" and role != "staff":
            review_first_n = await setting_int(conn, "listing.require_review_first_n", 0, hi=1000)
            if review_first_n:
                published_before = await db.fetch_val(
                    conn, "SELECT count(*) FROM listing.listings WHERE account_id = :a AND published_at IS NOT NULL",
                    {"a": cur["account_id"]})
                if published_before < review_first_n:
                    hold = {"reason": "new_account_review"}
            if hold is None and str(await setting(conn, "listing.hold_suspected_duplicates", True)).lower() != "false":
                from vendii.modules.listing.duplicates import decide, join_group

                copy = await decide(conn, listing_id)
                if copy.action == "need_plan":
                    # Another business already carries this one: a second agency/dealer needs a plan. The listing
                    # stays a draft so it can be published the moment the plan is active.
                    raise Forbidden("another business already offers this; a plan lets you offer it too",
                                    code="duplicate_needs_plan")
                if copy.action == "hold":
                    hold = copy.as_hold()
                elif copy.group_id is not None:
                    await join_group(conn, listing_id, copy.group_id, copy.matches)
            if hold is not None:
                target = "pending_review"
        domain.check_transition(cur["status"], target, "system" if target == "pending_review" else "owner")
        # Free listings run 30 days, paid plans 6 months; a sector can run its own length (job posts).
        from vendii.modules.listing.lifetime import lifetime_days

        days = await lifetime_days(conn, cur["account_id"], cur["sector_key"], settings.listing_expiry_days)
        # A listing held for review starts its full run the day staff approve it (see admin hooks), so the
        # waiting does not eat into the days the owner gets.
        expiry = datetime.now(UTC) + timedelta(days=days) if target == "active" else None
        await db.execute(
            conn,
            "UPDATE listing.listings SET status = :st, status_reason = :why, schema_version = :sv, "
            "published_at = CASE WHEN :st = 'active' THEN coalesce(published_at, now()) ELSE published_at END, "
            "expires_at = :exp, expiry_reminded_at = NULL, bumped_at = now() WHERE id = :id",
            {"st": target, "why": hold["reason"] if hold else None, "sv": schema["version"], "exp": expiry, "id": listing_id})
        await _write_projections(conn, listing_id, schema["json_schema"], cur["transaction_type"], cur["attributes"])
        await _rescore(conn, listing_id)
        if hold is not None and hold["reason"] not in {"new_account_review", AFTER_REJECTION}:
            await db.execute(conn, "INSERT INTO trust.moderation_cases (queue, subject_type, subject_id, priority, "
                                   "ai_recommendation) SELECT 'duplicates', 'listing', :id, 2, CAST(:r AS jsonb) WHERE NOT EXISTS "
                                   "(SELECT 1 FROM trust.moderation_cases WHERE subject_id = :id AND queue = 'duplicates' "
                                   "AND status <> 'resolved')", {"id": listing_id, "r": db.jsonb(hold)})
        await emit(conn, ctx, event_type="listing.published" if target == "active" else "listing.submitted_for_review",
                   aggregate_type="listing", aggregate_id=listing_id,
                   payload={"category_path": cur["category_path"], "transaction_type": cur["transaction_type"]})
        await show_in_search(conn, listing_id)
        if notify_owner:
            from vendii.modules.notify.service import notify

            if target == "active":
                days = await db.fetch_val(conn, "SELECT GREATEST(1, ceil(EXTRACT(EPOCH FROM expires_at - now()) / 86400))::int "
                                                "FROM listing.listings WHERE id = :id", {"id": listing_id})
            kind = "listing_published" if target == "active" else "listing_in_review"
            await notify(conn, account_id=cur["account_id"], kind=kind, title_key=f"notify.{kind}",
                         params={"title": cur["title"], "days": days or 30},
                         link=f"/l/{cur['public_code']}" if target == "active" else "/account/listings")
    return await get(settings, ctx, listing_id)


async def renew(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID) -> s.ListingOut:
    """Keep a listing up for another full term: an ended listing goes live again (every publish check re-runs),
    a live one that ends within two weeks restarts its clock."""
    from vendii.modules.listing.lifetime import lifetime_days

    async with db.read_only() as conn:
        current = await _load(conn, listing_id)
    if current["status"] in {"expired", "paused", "draft"}:
        return await publish(settings, ctx, listing_id)
    async with db.transaction(ctx) as conn:
        cur = await _load(conn, listing_id, lock=True)
        await _role(conn, ctx, cur, "edit_listing")
        if cur["status"] not in domain.PUBLIC:
            raise ValidationFailed(f"a {cur['status']} listing cannot be renewed", code="not_renewable")
        if cur["expires_at"] and cur["expires_at"] > datetime.now(UTC) + timedelta(days=14):
            raise ValidationFailed("this listing does not need renewing yet", code="renew_too_early")
        days = await lifetime_days(conn, cur["account_id"], cur["sector_key"], settings.listing_expiry_days)
        await db.execute(conn, "UPDATE listing.listings SET expires_at = now() + make_interval(days => :d), "
                               "expiry_reminded_at = NULL, bumped_at = now() WHERE id = :id", {"d": days, "id": listing_id})
        await emit(conn, ctx, event_type="listing.renewed", aggregate_type="listing", aggregate_id=listing_id, payload={"days": days})
        await show_in_search(conn, listing_id)
    return await get(settings, ctx, listing_id)


async def change_status(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: s.StatusChange) -> s.ListingOut:
    if body.status == "active":
        async with db.read_only() as conn:
            row = await _load(conn, listing_id)
        current, ends = row["status"], row["expires_at"]
        # Going live (or renewing) re-runs every publish check; so does resuming a paused listing whose time ran
        # out while it was paused, which starts a fresh run instead of expiring again a minute later.
        if current in {"draft", "expired"} or (current == "paused" and (ends is None or ends <= datetime.now(UTC))):
            return await publish(settings, ctx, listing_id)
    await apply_status(ctx, listing_id, body)
    return await get(settings, ctx, listing_id)


async def apply_status(ctx: RequestContext, listing_id: uuid.UUID, body: s.StatusChange) -> None:
    """A status change other than going live (pause, sold, rented, archive, back to draft), with its checks and
    events. Mark as sold in a listing chat uses it directly."""
    async with db.transaction(ctx) as conn:
        cur = await _load(conn, listing_id, lock=True)
        role = await _role(conn, ctx, cur, "edit_listing")
        domain.check_transition(cur["status"], body.status, role)
        # Reopening a rejected listing marks it, so its next publish goes back to a person, not straight live.
        reason = AFTER_REJECTION if cur["status"] == "rejected" and body.status == "draft" else body.reason
        await db.execute(conn, "UPDATE listing.listings SET status = :s, status_reason = :r WHERE id = :id",
                         {"s": body.status, "r": reason, "id": listing_id})
        await emit(conn, ctx, event_type=f"listing.{body.status}", aggregate_type="listing", aggregate_id=listing_id,
                   payload={"from": cur["status"]})
        await show_in_search(conn, listing_id)


FREE_PHOTOS = 8
VIDEO_SECONDS = 30


async def photo_allowance(conn: AsyncConnection, account_id: uuid.UUID) -> dict[str, Any]:
    """Photos one listing may carry: the plan's allowance (free plans: 8), never above the platform cap. Plus the one
    short video every listing may have (owner dashboard: listing.max_videos, listing.video_max_seconds)."""
    from vendii.modules.billing.quota import plan_for

    cap = await setting_int(conn, "listing.max_images", 30, lo=1, hi=100)
    plan = await plan_for(conn, account_id)
    try:
        n = int(plan["entitlements"].get("photos_per_listing", FREE_PHOTOS))
    except (TypeError, ValueError):
        n = FREE_PHOTOS
    videos = await setting_int(conn, "listing.max_videos", 1, lo=0, hi=5)
    seconds = await setting_int(conn, "listing.video_max_seconds", VIDEO_SECONDS, lo=1, hi=120)
    return {"limit": cap if n < 0 else min(max(n, 1), cap), "max": cap, "plan": plan.get("key"),
            "videos": videos, "video_seconds": seconds}


async def attach_media(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: s.MediaAttach) -> s.ListingOut:
    async with db.transaction(ctx) as conn:
        cur = await _load(conn, listing_id, lock=True)
        await _role(conn, ctx, cur, "edit_listing")
        assets = await db.fetch_all(
            conn, "SELECT id, kind FROM media.assets WHERE id = ANY(:ids) AND kind IN ('image','video') "
                  "AND purpose = 'listing' AND status IN ('processing','ready') "
                  "AND owner_account_id IN (:a, :m)",
            {"ids": body.asset_ids, "a": cur["account_id"], "m": ctx.actor.account_id})
        if len(assets) != len(set(body.asset_ids)):
            raise ValidationFailed("some files are missing, not yours, or not uploaded", code="bad_media")
        kind = {a["id"]: a["kind"] for a in assets}
        ids = list(dict.fromkeys(body.asset_ids))
        photos = [i for i in ids if kind[i] == "image"]
        videos = [i for i in ids if kind[i] == "video"]
        allowed = await photo_allowance(conn, cur["account_id"])
        if len(photos) > allowed["limit"]:
            raise QuotaExceeded(f"your plan allows {allowed['limit']} photos per listing", code="photo_limit",
                                details={"metric": "photos_per_listing", "limit": allowed["limit"], "plan": allowed["plan"],
                                         "max": allowed["max"]})
        if len(videos) > allowed["videos"]:
            raise ValidationFailed(f"a listing can have {allowed['videos']} video", code="video_limit",
                                   details={"max": allowed["videos"]})
        await db.execute(conn, "DELETE FROM listing.listing_media WHERE listing_id = :id", {"id": listing_id})
        # The cover is always a photo (cards and search show it); the video comes after the photos.
        cover = body.cover_asset_id if body.cover_asset_id in photos else (photos[0] if photos else None)
        for pos, aid in enumerate(photos + videos):
            await db.execute(
                conn, "INSERT INTO listing.listing_media (listing_id, asset_id, position, is_cover, tag) "
                      "VALUES (:l, :a, :p, :c, :t)",
                {"l": listing_id, "a": aid, "p": pos, "c": aid == cover, "t": body.tags.get(aid)})
        if cur["status"] in domain.PUBLIC:
            await _rescore(conn, listing_id)
        await emit(conn, ctx, event_type="listing.media_changed", aggregate_type="listing", aggregate_id=listing_id,
                   payload={"count": len(photos), "videos": len(videos)})
        await show_in_search(conn, listing_id)
    return await get(settings, ctx, listing_id)


async def get(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID) -> s.ListingOut:
    async with db.read_only() as conn:
        row = await _load(conn, listing_id)
        is_owner = can_edit = False
        if ctx.actor.account_id is not None:
            try:
                is_owner = (await _role(conn, ctx, row, "edit_listing", team=False)) in {"owner", "staff"}
            except Forbidden:
                is_owner = False
            # Colleagues in a business all see its listings as the owner does; only the one who handles it (or a
            # manager) gets the tools to change it.
            can_edit = is_owner and await may_handle(conn, ctx, row["id"])
        if row["status"] not in domain.PUBLIC and not is_owner:
            raise NotFound("listing not found")
        out = await _to_out(conn, settings, ctx, row, is_owner)
        out.can_edit = can_edit
        return out


async def get_by_code(settings: Settings, ctx: RequestContext, code: str) -> s.ListingOut:
    async with db.read_only() as conn:
        lid = await db.fetch_val(conn, "SELECT id FROM listing.listings WHERE (public_code = :c OR legacy_code = :c) "
                                       "AND deleted_at IS NULL ORDER BY (public_code = :c) DESC LIMIT 1",
                                 {"c": normalize_code(code)})
    if lid is None:
        raise NotFound("listing not found")
    return await get(settings, ctx, uuid.UUID(str(lid)))


async def _to_out(conn: AsyncConnection, settings: Settings, ctx: RequestContext, row: dict[str, Any],
                  is_owner: bool) -> s.ListingOut:
    locale = ctx.actor.locale
    media = await db.fetch_all(
        conn,
        "SELECT lm.asset_id, lm.position, lm.is_cover, lm.tag, lm.caption, a.kind, a.status, a.width, a.height, "
        "a.duration_ms, "
        "coalesce(jsonb_object_agg(v.variant, v.storage_key) FILTER (WHERE v.variant IS NOT NULL), '{}') AS variants "
        "FROM listing.listing_media lm JOIN media.assets a ON a.id = lm.asset_id "
        "LEFT JOIN media.variants v ON v.asset_id = a.id WHERE lm.listing_id = :id "
        "GROUP BY lm.asset_id, lm.position, lm.is_cover, lm.tag, lm.caption, a.kind, a.status, a.width, a.height, "
        "a.duration_ms "
        "ORDER BY lm.position", {"id": row["id"]})
    seller = await db.fetch_one(
        conn,
        "SELECT a.id, a.kind, a.display_name, a.handle, a.created_at, t.score AS trust_score, t.completed_deals, "
        "coalesce(t.badges, '{}') AS badges, t.response_rate, "
        "t.median_response_minutes, (SELECT avg_overall FROM reputation.summaries r WHERE r.account_id = a.id "
        "  AND r.role = 'seller') AS rating, bp.license_status "
        "FROM identity.accounts a LEFT JOIN trust.scores t ON t.account_id = a.id "
        "LEFT JOIN identity.broker_profiles bp ON bp.account_id = a.id WHERE a.id = :a", {"a": row["account_id"]})
    if seller is not None:  # same photo/logo, name, type and badges as on the profile page
        from vendii.modules.profiles.service import cards

        card = (await cards(conn, settings, [row["account_id"]])).get(row["account_id"])
        if card is not None:
            seller = {**seller, **card.model_dump(mode="json", include={"name", "seller_type", "avatar", "verified"})}
    translated = None
    if locale != row["original_locale"]:
        tr = await db.fetch_all(conn, "SELECT field, text FROM i18n.content_translations WHERE entity_type = 'listing' "
                                      "AND entity_id = :id AND locale = :l AND status = 'active'",
                                {"id": row["id"], "l": locale})
        translated = {t["field"]: t["text"] for t in tr} or None
    schema = await catalog.get_schema(conn, row["category_id"], row["schema_version"])
    attributes = row["attributes"] if is_owner else public_attributes(
        schema["json_schema"], row["transaction_type"], row["attributes"])
    views = await db.fetch_val(conn, "SELECT views FROM listing.stats WHERE listing_id = :id", {"id": row["id"]})
    from vendii.modules.profiles.service import phone_hint
    from vendii.modules.promotions.service_sql import PROMO_JSON_SQL

    co = row["contact_options"] or {}
    hint = await phone_hint(conn, row["account_id"]) if co.get("phone") or co.get("whatsapp") else None
    if not is_owner and hint is None:
        # No number anyone can reach (none verified, or the seller hides it): only chat is offered, so buyers never
        # press a call or WhatsApp button that answers "no number".
        co = {**co, "phone": False, "whatsapp": False}

    promo = await db.fetch_val(conn, PROMO_JSON_SQL, {"id": row["id"]})
    original_photos = not await db.fetch_val(
        conn, "SELECT 1 FROM listing.listing_media lm JOIN media.assets a ON a.id = lm.asset_id "
              "WHERE lm.listing_id = :id AND coalesce((a.moderation->>'reused_by_other_accounts')::int, 0) > 0 LIMIT 1",
        {"id": row["id"]})
    stats = None
    if is_owner:
        st = await db.fetch_one(conn, "SELECT views, saves, conversations, offers, phone_reveals, appointments "
                                      "FROM listing.stats WHERE listing_id = :id", {"id": row["id"]})
        stats = {k: int(v) for k, v in st.items()} if st else None
    location = None
    if row["location_id"]:
        location = {"location_id": row["location_id"], "path": row["location_path"],
                    "name": pick(row["location_name"], locale), "precision": row["location_precision"],
                    "lat": row["public_lat"], "lng": row["public_lng"]}
        if is_owner:
            location.update(exact_lat=row["lat"], exact_lng=row["lng"], address=row["address"])
        elif row["location_precision"] == "exact":
            # The seller chose to show the exact place: the street address goes with it.
            location.update(address={k: v for k, v in (row["address"] or {}).items() if k in {"street", "building", "postal_code"}})
    price_history = breadcrumbs = showcase = None
    badges = ["original_photos"] if original_photos and media else []
    if row["sector_key"] in ("real_estate", "vehicles"):
        from vendii.modules.listing.showcase import read as read_showcase
        from vendii.modules.listing.verification import badge as verified_badge
        from vendii.modules.site.landing import listing_crumbs

        showcase = await read_showcase(conn, settings, row["id"])
        if await verified_badge(conn, row["id"]):
            badges.insert(0, "verified_listing")

        if row["published_at"] is not None:
            changes = await db.fetch_all(conn, PRICE_HISTORY_SQL, {"id": row["id"], "since": row["published_at"]})
            price_history = price_timeline(row["published_at"], row["price_amount"], row["price_currency"], changes)
        breadcrumbs = await listing_crumbs(conn, country=row["country_code"], locale=locale, tx=row["transaction_type"],
                                           category_path=row["category_path"], location_path=row["location_path"],
                                           make=(row["attributes"] or {}).get("make"))
    return s.ListingOut(
        id=row["id"], public_code=row["public_code"], status=row["status"], account_id=row["account_id"],
        sector_key=row["sector_key"], category_id=row["category_id"], category_path=row["category_path"],
        transaction_type=row["transaction_type"], schema_version=row["schema_version"], title=row["title"],
        description=row["description"], summary=row.get("summary") or "", original_locale=row["original_locale"],
        translated=translated,
        price={"amount": row["price_amount"], "currency": row["price_currency"], "period": row["price_period"],
               "negotiable": row["price_negotiable"], "deposit_amount": row["deposit_amount"]},
        location=location, attributes=attributes,
        screening=public_screening(row.get("screening"), owner=is_owner),
        media=[{"asset_id": m["asset_id"], "position": m["position"], "is_cover": m["is_cover"], "tag": m["tag"],
                "kind": m["kind"], "status": m["status"], "width": m["width"], "height": m["height"],
                **({"duration_ms": m["duration_ms"]} if m["kind"] == "video" else {}),
                "urls": {k: public_url(settings, v) for k, v in m["variants"].items()}} for m in media],
        seller={k: v for k, v in (seller or {}).items() if k != "created_at"} | (
            {"member_since": seller["created_at"].date().isoformat()} if seller else {}),
        seller_type=row.get("seller_type"), seller_role=seller_role(row.get("seller_type")),
        contact_options=co, phone_hint=hint, quality_score=row["quality_score"],
        published_at=row["published_at"], expires_at=row["expires_at"], created_at=row["created_at"],
        updated_at=row["updated_at"], is_owner=is_owner, stats=stats, views=int(views or 0), promo=dict(promo or {}),
        listing_badges=badges,
        price_history=price_history, breadcrumbs=breadcrumbs or [], showcase=showcase,
    )


# Price changes since the listing first went live (edits while it was a draft are not history).
PRICE_HISTORY_SQL = """
SELECT old_amount, new_amount, currency, changed_at FROM listing.price_history
 WHERE listing_id = :id AND changed_at > :since
 ORDER BY changed_at DESC LIMIT 12
"""


def price_timeline(published_at: datetime, amount: int | None, currency: str,
                   changes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pure: the price it was listed at and every change since, oldest first. Only changes in the listing's
    current currency count (a switch of currency is not a price cut); no price at all means no history."""
    rows = sorted((c for c in changes if c["currency"] == currency), key=lambda c: c["changed_at"])
    first = rows[0]["old_amount"] if rows else amount
    if first is None and amount is None:
        return None
    steps = [{"from": c["old_amount"], "to": c["new_amount"], "at": c["changed_at"],
              "change_pct": round(100 * (c["new_amount"] - c["old_amount"]) / c["old_amount"], 1)
              if c["old_amount"] and c["new_amount"] is not None else None}
             for c in rows if c["old_amount"] != c["new_amount"]]
    return {"currency": currency, "listed": {"amount": first, "at": published_at}, "changes": steps}


async def my_listings(ctx: RequestContext, status: str | None, limit: int, before: datetime | None, *,
                      mine_only: bool = False) -> list[dict[str, Any]]:
    """The acting account's listings. In a business every colleague sees all of them; each row says who handles it
    and whether this person may change it (`can_manage`), and `mine_only` keeps the ones they handle."""
    account = ctx.actor.require_account()
    async with db.read_only() as conn:
        sold_days = await setting_int(conn, "listing.sold_purge_days", 15, lo=1, hi=365)
        team = await db.fetch_one(conn, """
            SELECT m.role FROM identity.accounts a
              LEFT JOIN identity.organization_members m ON m.organization_id = a.organization_id
                    AND m.user_id = :u AND m.removed_at IS NULL
             WHERE a.id = :a AND a.kind = 'organization'""", {"a": account, "u": ctx.actor.user_id})
        rows = await db.fetch_all(
            conn,
            "SELECT l.id, l.public_code, l.status, l.status_reason, l.title, l.price_amount, l.price_currency, "
            "l.price_period, l.transaction_type, l.quality_score, l.published_at, l.expires_at, l.updated_at, "
            "s.views, s.saves, s.conversations, l.sector_key, l.agent_user_id, (l.account_id = :a) AS owned, "
            "coalesce(l.agent_user_id, l.created_by_user_id) AS handler_user_id, "
            "(SELECT ha.display_name FROM identity.accounts ha WHERE ha.user_id = coalesce(l.agent_user_id, "
            "l.created_by_user_id) AND ha.kind = 'individual') AS handler_name, "
            "(SELECT count(*) FROM listing.job_applications j WHERE j.listing_id = l.id) AS applications, "
            # When a sold or rented listing leaves the site on its own (see lifetime.tick).
            "CASE WHEN l.status IN ('sold','rented') THEN coalesce((SELECT max(h.changed_at) "
            "FROM listing.status_history h WHERE h.listing_id = l.id AND h.to_status IN ('sold','rented')), "
            "l.updated_at) + make_interval(days => :sold_days) END AS removes_at "
            "FROM listing.listings l LEFT JOIN listing.stats s ON s.listing_id = l.id "
            "WHERE (l.account_id = :a OR l.managed_by_account_id = :a) AND l.deleted_at IS NULL "
            # Deleted (archived) listings are gone from the list unless that tab is asked for by name.
            "AND (CAST(:st AS text) IS NULL AND l.status <> 'archived' OR l.status = :st) "
            "AND (CAST(:before AS timestamptz) IS NULL OR l.updated_at < :before) "
            "AND (NOT CAST(:mine AS boolean) OR coalesce(l.agent_user_id, l.created_by_user_id) = :me) "
            "ORDER BY l.updated_at DESC LIMIT :lim",
            {"a": account, "st": status, "before": before, "lim": limit, "sold_days": sold_days,
             "mine": mine_only, "me": ctx.actor.user_id})
    out = []
    for r in rows:
        r = dict(r)
        r["can_manage"] = (team is None or ctx.actor.has_staff("listings.write")
                           or domain.member_may_handle(team["role"], r["handler_user_id"], ctx.actor.user_id))
        out.append(r)
    return out


async def save(ctx: RequestContext, listing_id: uuid.UUID, saved: bool) -> None:
    account = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        if saved:
            n = await db.execute(conn, "INSERT INTO listing.saved_listings (account_id, listing_id) "
                                       "SELECT :a, :l WHERE EXISTS (SELECT 1 FROM listing.listings WHERE id = :l "
                                       "AND status IN ('active','reserved','under_offer')) ON CONFLICT DO NOTHING",
                                 {"a": account, "l": listing_id})
            delta = 1 if n else 0
        else:
            delta = -await db.execute(conn, "DELETE FROM listing.saved_listings WHERE account_id = :a AND listing_id = :l",
                                      {"a": account, "l": listing_id})
        if delta:
            await db.execute(conn, "UPDATE listing.stats SET saves = greatest(saves + :d, 0), updated_at = now() "
                                   "WHERE listing_id = :l", {"d": delta, "l": listing_id})


async def record_view(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, int]:
    """One view per viewer per listing per day; owners and staff are not counted.
    Viewer = account if signed in, else a hash of IP + user agent."""
    import hashlib
    from datetime import date

    from vendii.core.redis import redis

    viewer = str(ctx.actor.account_id) if ctx.actor.account_id else hashlib.sha256(
        f"{ctx.ip_hash}:{ctx.user_agent}".encode()).hexdigest()[:24]
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT account_id, managed_by_account_id, status FROM listing.listings WHERE id = :id",
                                 {"id": listing_id})
    if row is None or row["status"] not in domain.PUBLIC:
        raise NotFound("listing not found")
    if ctx.actor.account_id in {row["account_id"], row["managed_by_account_id"]} or ctx.actor.is_staff:
        return {"counted": 0}
    r = redis()
    fresh = await r.set(f"view:{listing_id}:{viewer}:{date.today().isoformat()}", 1, nx=True, ex=86_400)
    if not fresh:
        return {"counted": 0}
    unique_new = await r.pfadd(f"viewers:{listing_id}", viewer)
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE listing.stats SET views = views + 1, unique_viewers = unique_viewers + :u, "
                               "updated_at = now() WHERE listing_id = :id", {"id": listing_id, "u": 1 if unique_new else 0})
        await db.execute(conn, "INSERT INTO listing.stats_daily (listing_id, day, views) VALUES (:id, current_date, 1) "
                               "ON CONFLICT (listing_id, day) DO UPDATE SET views = listing.stats_daily.views + 1",
                         {"id": listing_id})
    return {"counted": 1}


async def seller_stats(ctx: RequestContext, listing_id: uuid.UUID, days: int) -> dict[str, Any]:
    async with db.read_only() as conn:
        row = await _load(conn, listing_id)
        await _role(conn, ctx, row, "edit_listing", team=False)
        daily = await db.fetch_all(conn, """
            SELECT d::date AS day, coalesce(s.views, 0) AS views, coalesce(s.saves, 0) AS saves,
                   coalesce(s.conversations, 0) AS conversations, coalesce(s.offers, 0) AS offers
              FROM generate_series(current_date - (:days - 1), current_date, interval '1 day') d
              LEFT JOIN listing.stats_daily s ON s.listing_id = :id AND s.day = d::date ORDER BY d""",
            {"id": listing_id, "days": days})
        totals = await db.fetch_one(conn, "SELECT views, unique_viewers, saves, conversations, offers, phone_reveals "
                                          "FROM listing.stats WHERE listing_id = :id", {"id": listing_id})
    return {"daily": daily, "totals": totals}


async def seller_overview(ctx: RequestContext) -> dict[str, Any]:
    """What a seller sees first: totals, what needs attention, verification and trust status."""
    from vendii.modules.trust.service import badges_for

    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        totals = await db.fetch_one(conn, """
            SELECT count(*) FILTER (WHERE l.status = 'active') AS active,
                   count(*) FILTER (WHERE l.status = 'draft') AS drafts,
                   count(*) FILTER (WHERE l.status = 'pending_review') AS in_review,
                   coalesce(sum(s.views), 0) AS views, coalesce(sum(s.saves), 0) AS saves,
                   coalesce(sum(s.conversations), 0) AS conversations
              FROM listing.listings l LEFT JOIN listing.stats s ON s.listing_id = l.id
             WHERE (l.account_id = :a OR l.managed_by_account_id = :a) AND l.deleted_at IS NULL""", {"a": acc})
        views_30d = await db.fetch_all(conn, """
            SELECT d::date AS day, coalesce(sum(s.views), 0) AS views FROM generate_series(current_date - 29, current_date,
              interval '1 day') d LEFT JOIN listing.stats_daily s ON s.day = d::date AND s.listing_id IN
              (SELECT id FROM listing.listings WHERE account_id = :a OR managed_by_account_id = :a) GROUP BY d ORDER BY d""",
            {"a": acc})
        attention = await db.fetch_all(conn, """
            SELECT l.id, l.public_code, l.title, l.status, l.expires_at, l.quality_score,
                   CASE WHEN l.status = 'active' AND l.expires_at < now() + interval '5 days' THEN 'expiring'
                        WHEN l.status = 'rejected' THEN 'rejected'
                        WHEN l.status = 'draft' THEN 'unfinished'
                        WHEN coalesce(l.quality_score, 0) < 60 AND l.status = 'active' THEN 'low_quality' END AS reason
              FROM listing.listings l WHERE (l.account_id = :a OR l.managed_by_account_id = :a) AND l.deleted_at IS NULL
               AND (l.status IN ('draft','rejected') OR (l.status = 'active' AND (l.expires_at < now() + interval '5 days'
                    OR coalesce(l.quality_score, 0) < 60)))
             ORDER BY l.updated_at DESC LIMIT 10""", {"a": acc})
        unanswered = await db.fetch_val(conn, """
            SELECT count(*) FROM messaging.participants p JOIN messaging.conversations c ON c.id = p.conversation_id
             WHERE p.account_id = :a AND p.unread_count > 0 AND p.left_at IS NULL""", {"a": acc})
        me = await db.fetch_one(conn, "SELECT u.email::text AS email, u.email_verified_at IS NOT NULL AS email_verified, "
                                      "u.phone_e164 AS phone, u.phone_verified_at IS NOT NULL AS phone_verified, u.mfa_enabled "
                                      "FROM identity.users u WHERE u.id = :u", {"u": ctx.actor.user_id})
        trust = await badges_for(conn, acc)
    return {"totals": totals, "views_30d": views_30d, "attention": attention, "unanswered": unanswered,
            "verification": me, "trust": trust}
