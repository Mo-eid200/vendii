"""Viewings of real estate listings, and inspections or test drives of vehicle listings.

A buyer picks one of the listing's open slots (in person or by video call) and adds a note. For a vehicle the same
appointment is an inspection or a test drive; nothing else differs. The seller, or the broker
who manages the listing, confirms it, proposes another time or declines. Either side can propose a new time (the
other then answers), and either can cancel. The participant whose response is 'pending' is the one who answers next.
Two confirmed viewings of one listing never overlap (the database refuses it), one buyer keeps one open request per
listing, and the day before a confirmed viewing both sides get a reminder. Requests whose time passed unanswered
close on their own. Only the people of a viewing see it; the buyer sees no other buyer's times, only busy slots.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any, Literal

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int
from vendii.modules.scheduling import slots as sl

KINDS = ("viewing", "virtual_viewing")
OPEN = ("proposed", "rescheduled")
LIVE = ("proposed", "rescheduled", "confirmed")
SECTORS = ("real_estate", "vehicles")   # listings that take viewings (a vehicle: inspection or test drive)
Side = Literal["guest", "host"]

LISTING_SQL = """
SELECT l.id, l.public_code, l.title, l.account_id, l.managed_by_account_id, l.status, l.sector_key, l.country_code,
       coalesce(co.timezone, 'Europe/Tirane') AS timezone, loc.name_i18n AS location_name, l.location_precision,
       l.address, coalesce(s.viewings_enabled, true) AS viewings_enabled,
       coalesce(s.virtual_viewings, true) AS virtual_viewings
  FROM listing.listings l
  LEFT JOIN geo.countries co ON co.code = l.country_code
  LEFT JOIN geo.locations loc ON loc.id = l.location_id
  LEFT JOIN listing.showcase s ON s.listing_id = l.id
 WHERE l.id = :id AND l.deleted_at IS NULL
"""

APPT_SQL = """
SELECT a.id, a.kind, a.listing_id, a.organizer_account_id, a.host_account_id, a.status, a.notes, a.timezone,
       lower(a.time_range) AS starts_at, upper(a.time_range) AS ends_at, a.cancel_reason, a.cancelled_by,
       a.created_at, a.updated_at,
       (SELECT p.response FROM scheduling.appointment_participants p
         WHERE p.appointment_id = a.id AND p.account_id = a.organizer_account_id) AS guest_response,
       (SELECT p.response FROM scheduling.appointment_participants p
         WHERE p.appointment_id = a.id AND p.account_id = a.host_account_id) AS host_response
  FROM scheduling.appointments a WHERE a.id = :id
"""


def _state(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return (getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
            or getattr(getattr(orig, "__cause__", None), "sqlstate", None))


async def _rules(conn: AsyncConnection, tz: str) -> sl.Rules:
    return sl.Rules(tz=tz, slot_minutes=await setting_int(conn, "viewings.slot_minutes", 30, lo=15, hi=120),
                    horizon_days=await setting_int(conn, "viewings.horizon_days", 14, lo=1, hi=60),
                    notice_hours=await setting_int(conn, "viewings.notice_hours", 12, lo=0, hi=168))


async def _listing(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any]:
    row = await db.fetch_one(conn, LISTING_SQL, {"id": listing_id})
    if row is None:
        raise NotFound("listing not found")
    return dict(row)


async def _hours(conn: AsyncConnection, listing_id: uuid.UUID) -> tuple[list[tuple[int, time, time]], str | None]:
    rows = await db.fetch_all(conn, "SELECT weekday, start_time, end_time, timezone FROM scheduling.availability "
                                    "WHERE listing_id = :id ORDER BY weekday, start_time", {"id": listing_id})
    hours = [(int(r["weekday"]), _time(r["start_time"]), _time(r["end_time"])) for r in rows]
    return hours, (rows[0]["timezone"] if rows else None)


def _time(v: Any) -> time:
    return v if isinstance(v, time) else time.fromisoformat(str(v))


async def _can_host(conn: AsyncConnection, ctx: RequestContext, listing: dict[str, Any]) -> bool:
    from vendii.modules.listing.service import _role

    if ctx.actor.account_id is None:
        return False
    try:
        await _role(conn, ctx, listing, "arrange_viewing")
        return True
    except Forbidden:
        return False


def _ensure_open(listing: dict[str, Any]) -> None:
    from vendii.modules.listing.domain import PUBLIC

    if listing["sector_key"] not in SECTORS or listing["status"] not in PUBLIC:
        raise NotAvailable("this listing does not take viewing requests", code="viewings_unavailable")
    if not listing["viewings_enabled"]:
        raise NotAvailable("the owner is not taking viewing requests right now", code="viewings_paused")


async def _busy(conn: AsyncConnection, listing_id: uuid.UUID, now: datetime, days: int) -> list[tuple[datetime, datetime]]:
    rows = await db.fetch_all(conn, """
        SELECT lower(time_range) AS s, upper(time_range) AS e FROM scheduling.appointments
         WHERE listing_id = :id AND status = 'confirmed' AND upper(time_range) > :now
           AND lower(time_range) < CAST(:now AS timestamptz) + make_interval(days => :d)""",
        {"id": listing_id, "now": now, "d": days + 1})
    return [(r["s"], r["e"]) for r in rows]


# --- the listing's side: hours ----------------------------------------------------------------------------------

async def get_hours(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        if not await _can_host(conn, ctx, listing):
            raise Forbidden("you cannot change this listing")
        hours, tz = await _hours(conn, listing_id)
        rules = await _rules(conn, tz or listing["timezone"])
    return {"timezone": tz or listing["timezone"], "custom": bool(hours), "slot_minutes": rules.slot_minutes,
            "hours": [{"weekday": w, "start": s.strftime("%H:%M"), "end": e.strftime("%H:%M")}
                      for w, s, e in (hours or list(sl.DEFAULT_HOURS))]}


async def put_hours(ctx: RequestContext, listing_id: uuid.UUID, rows: list[tuple[int, time, time]]) -> dict[str, Any]:
    try:
        clean = sl.check_hours(rows)
    except ValueError as exc:
        raise ValidationFailed("these viewing hours do not work", code=str(exc)) from None
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id)
        if not await _can_host(conn, ctx, listing):
            raise Forbidden("you cannot change this listing")
        await db.execute(conn, "DELETE FROM scheduling.availability WHERE listing_id = :id", {"id": listing_id})
        for wd, start, end in clean:
            await db.execute(conn, "INSERT INTO scheduling.availability (account_id, listing_id, weekday, start_time, "
                                   "end_time, timezone) VALUES (:a, :l, :w, :s, :e, :tz)",
                             {"a": listing["account_id"], "l": listing_id, "w": wd, "s": start, "e": end,
                              "tz": listing["timezone"]})
        await audit(conn, ctx, action="viewing.hours", target_type="listing", target_id=listing_id,
                    after={"rows": len(clean)})
    return await get_hours(ctx, listing_id)


# --- the buyer's side: slots and requests -----------------------------------------------------------------------

async def slots(ctx: RequestContext, listing_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        hours, tz = await _hours(conn, listing_id)
        rules = await _rules(conn, tz or listing["timezone"])
        host = await _can_host(conn, ctx, listing)
        mine = None
        if ctx.actor.account_id is not None and not host:
            mine_id = await db.fetch_val(conn, """
                SELECT id FROM scheduling.appointments WHERE listing_id = :l AND organizer_account_id = :me
                   AND status IN ('proposed','rescheduled','confirmed') AND upper(time_range) > :now
                 ORDER BY lower(time_range) LIMIT 1""", {"l": listing_id, "me": ctx.actor.account_id, "now": now})
            if mine_id is not None:
                mine = await _out(conn, ctx, await _appt(conn, mine_id), now=now)
        available = (listing["sector_key"] in SECTORS and listing["viewings_enabled"]
                     and listing["status"] in ("active", "reserved", "under_offer"))
        days = sl.open_slots(now, rules, hours or list(sl.DEFAULT_HOURS),
                             await _busy(conn, listing_id, now, rules.horizon_days)) if available else []
    kinds = ["viewing"] + (["virtual_viewing"] if listing["virtual_viewings"] else [])
    return {"available": available, "is_host": host, "timezone": rules.tz, "slot_minutes": rules.slot_minutes,
            "kinds": kinds, "days": days, "mine": mine}


async def request(ctx: RequestContext, listing_id: uuid.UUID, *, start: datetime, kind: str, note: str | None,
                  now: datetime | None = None) -> dict[str, Any]:
    from vendii.modules.notify.service import notify

    me = ctx.actor.require_account()
    now = now or datetime.now(UTC)
    if kind not in KINDS:
        raise ValidationFailed("unknown kind of viewing", code="bad_kind")
    text = (note or "").strip() or None
    if text and len(text) > 1000:
        raise ValidationFailed("note too long", code="note_too_long")
    if start.tzinfo is None:
        raise ValidationFailed("the time needs a time zone", code="bad_time")
    start = start.astimezone(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id)
        if await _can_host(conn, ctx, listing):
            raise ValidationFailed("this is your own listing", code="own_listing")
        _ensure_open(listing)
        if kind == "virtual_viewing" and not listing["virtual_viewings"]:
            raise NotAvailable("this listing takes in-person viewings only", code="virtual_off")
        hours, tz = await _hours(conn, listing_id)
        rules = await _rules(conn, tz or listing["timezone"])
        if not sl.offered(start, now, rules, hours or list(sl.DEFAULT_HOURS)):
            raise ValidationFailed("that time is not one of the open slots", code="slot_not_offered")
        end = start + timedelta(minutes=rules.slot_minutes)
        if any(start < e and s < end for s, e in await _busy(conn, listing_id, now, rules.horizon_days)):
            raise Conflict("that time was just taken", code="slot_taken")
        if await db.fetch_val(conn, """
                SELECT 1 FROM scheduling.appointments WHERE listing_id = :l AND organizer_account_id = :me
                   AND status IN ('proposed','rescheduled','confirmed') AND upper(time_range) > :now LIMIT 1""",
                {"l": listing_id, "me": me, "now": now}):
            raise Conflict("you already have a viewing of this listing", code="viewing_exists")
        cap = await setting_int(conn, "viewings.max_open_per_buyer", 10, lo=1, hi=100)
        if await db.fetch_val(conn, "SELECT count(*) FROM scheduling.appointments WHERE organizer_account_id = :me "
                                    "AND status IN ('proposed','rescheduled') AND upper(time_range) > :now",
                              {"me": me, "now": now}) >= cap:
            raise Conflict("you have many open requests already", code="too_many_requests", details={"max": cap})
        try:
            async with conn.begin_nested():
                aid = await db.fetch_val(conn, """
                    INSERT INTO scheduling.appointments (kind, listing_id, organizer_account_id, host_account_id,
                                                         time_range, timezone, location, status, notes)
                    VALUES (:k, :l, :me, :h, tstzrange(:s, :e, '[)'), :tz, CAST(:loc AS jsonb), 'proposed', :n)
                    RETURNING id""",
                    {"k": kind, "l": listing_id, "me": me, "h": listing["account_id"], "s": start, "e": end,
                     "tz": rules.tz, "loc": db.jsonb({"mode": "video" if kind == "virtual_viewing" else "in_person"}),
                     "n": text})
        except DBAPIError as exc:
            if _state(exc) == "23505":
                raise Conflict("you already have a viewing of this listing", code="viewing_exists") from None
            raise
        await db.execute(conn, "INSERT INTO scheduling.appointment_participants (appointment_id, account_id, response) "
                               "VALUES (:a, :me, 'accepted'), (:a, :h, 'pending')",
                         {"a": aid, "me": me, "h": listing["account_id"]})
        await db.execute(conn, "INSERT INTO listing.stats (listing_id, appointments) VALUES (:l, 1) "
                               "ON CONFLICT (listing_id) DO UPDATE SET appointments = listing.stats.appointments + 1",
                         {"l": listing_id})
        await audit(conn, ctx, action="viewing.request", target_type="appointment", target_id=aid,
                    after={"listing": str(listing_id), "kind": kind})
        for acc in _hosts(listing):
            await notify(conn, account_id=acc, kind="viewing_requested", title_key="notify.viewing_requested",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/viewings?id={aid}")
        await _email(conn, _hosts(listing), "viewing_requested", listing, start, rules.tz, aid)
        return await _out(conn, ctx, await _appt(conn, aid), now=now)


def _hosts(listing: dict[str, Any]) -> list[uuid.UUID]:
    out = [listing["account_id"]]
    if listing["managed_by_account_id"] and listing["managed_by_account_id"] not in out:
        out.append(listing["managed_by_account_id"])
    return out


# --- answering ---------------------------------------------------------------------------------------------------

async def _appt(conn: AsyncConnection, appointment_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    if lock:
        await db.execute(conn, "SELECT 1 FROM scheduling.appointments WHERE id = :id FOR UPDATE", {"id": appointment_id})
    row = await db.fetch_one(conn, APPT_SQL, {"id": appointment_id})
    if row is None or row["kind"] not in KINDS or row["listing_id"] is None:
        raise NotFound("viewing not found")
    return dict(row)


async def _side(conn: AsyncConnection, ctx: RequestContext, appt: dict[str, Any]) -> tuple[Side, dict[str, Any]]:
    listing = await _listing(conn, appt["listing_id"])
    if ctx.actor.account_id is not None and appt["organizer_account_id"] == ctx.actor.account_id:
        return "guest", listing
    if await _can_host(conn, ctx, listing):
        return "host", listing
    raise NotFound("viewing not found")  # not a participant: it does not exist for you


def _awaiting(appt: dict[str, Any]) -> Side | None:
    if appt["status"] not in OPEN:
        return None
    if appt["host_response"] == "pending":
        return "host"
    if appt["guest_response"] == "pending":
        return "guest"
    return None


def _other(side: Side, appt: dict[str, Any], listing: dict[str, Any]) -> list[uuid.UUID]:
    return [appt["organizer_account_id"]] if side == "host" else _hosts(listing)


async def confirm(ctx: RequestContext, appointment_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    from vendii.modules.notify.service import notify

    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        appt = await _appt(conn, appointment_id, lock=True)
        side, listing = await _side(conn, ctx, appt)
        if _awaiting(appt) != side:
            raise Conflict("this viewing is not waiting for your answer", code="not_your_turn")
        if appt["starts_at"] <= now:
            raise Conflict("this time has passed", code="time_passed")
        try:
            async with conn.begin_nested():
                await db.execute(conn, "UPDATE scheduling.appointments SET status = 'confirmed' WHERE id = :id",
                                 {"id": appointment_id})
        except DBAPIError as exc:
            if _state(exc) == "23P01":
                raise Conflict("another viewing is already confirmed at this time", code="slot_taken") from None
            raise
        await db.execute(conn, "UPDATE scheduling.appointment_participants SET response = 'accepted' "
                               "WHERE appointment_id = :id", {"id": appointment_id})
        await audit(conn, ctx, action="viewing.confirm", target_type="appointment", target_id=appointment_id)
        for acc in _other(side, appt, listing):
            await notify(conn, account_id=acc, kind="viewing_confirmed", title_key="notify.viewing_confirmed",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/viewings?id={appointment_id}")
        await _email(conn, _other(side, appt, listing), "viewing_confirmed", listing, appt["starts_at"],
                     appt["timezone"], appointment_id)
        return await _out(conn, ctx, await _appt(conn, appointment_id), now=now)


async def propose(ctx: RequestContext, appointment_id: uuid.UUID, start: datetime,
                  now: datetime | None = None) -> dict[str, Any]:
    """A new time from either side; the other side answers it. The seller may pick any reasonable time (they know
    their own diary); the buyer picks from the open slots, as when asking."""
    from vendii.modules.notify.service import notify

    now = now or datetime.now(UTC)
    if start.tzinfo is None:
        raise ValidationFailed("the time needs a time zone", code="bad_time")
    start = start.astimezone(UTC)
    async with db.transaction(ctx) as conn:
        appt = await _appt(conn, appointment_id, lock=True)
        side, listing = await _side(conn, ctx, appt)
        if appt["status"] not in LIVE or appt["ends_at"] <= now:
            raise Conflict("this viewing can no longer change", code="viewing_closed")
        hours, tz = await _hours(conn, appt["listing_id"])
        rules = await _rules(conn, tz or listing["timezone"])
        length = appt["ends_at"] - appt["starts_at"]
        if side == "host":
            if not sl.shift_ok(start, now):
                raise ValidationFailed("pick a time at least an hour from now", code="bad_time")
        elif not sl.offered(start, now, rules, hours or list(sl.DEFAULT_HOURS)):
            raise ValidationFailed("that time is not one of the open slots", code="slot_not_offered")
        if start == appt["starts_at"]:
            raise ValidationFailed("that is the same time", code="same_time")
        end = start + length
        if any(start < e and s < end for s, e in await _busy(conn, appt["listing_id"], now, 61)
               if not (s == appt["starts_at"] and e == appt["ends_at"] and appt["status"] == "confirmed")):
            raise Conflict("another viewing is confirmed at that time", code="slot_taken")
        await db.execute(conn, "UPDATE scheduling.appointments SET status = 'rescheduled', reminder_sent_at = NULL, "
                               "time_range = tstzrange(:s, :e, '[)') WHERE id = :id",
                         {"s": start, "e": end, "id": appointment_id})
        mine = ctx.actor.account_id if side == "guest" else appt["host_account_id"]
        await db.execute(conn, "UPDATE scheduling.appointment_participants SET response = CASE WHEN account_id = :me "
                               "THEN 'accepted' ELSE 'pending' END WHERE appointment_id = :id",
                         {"me": mine, "id": appointment_id})
        await audit(conn, ctx, action="viewing.propose", target_type="appointment", target_id=appointment_id,
                    after={"by": side})
        for acc in _other(side, appt, listing):
            await notify(conn, account_id=acc, kind="viewing_rescheduled", title_key="notify.viewing_rescheduled",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/viewings?id={appointment_id}")
        await _email(conn, _other(side, appt, listing), "viewing_rescheduled", listing, start, rules.tz,
                     appointment_id)
        return await _out(conn, ctx, await _appt(conn, appointment_id), now=now)


async def cancel(ctx: RequestContext, appointment_id: uuid.UUID, reason: str | None,
                 now: datetime | None = None) -> dict[str, Any]:
    from vendii.modules.notify.service import notify

    now = now or datetime.now(UTC)
    text = (reason or "").strip()[:500] or None
    async with db.transaction(ctx) as conn:
        appt = await _appt(conn, appointment_id, lock=True)
        side, listing = await _side(conn, ctx, appt)
        if appt["status"] not in LIVE or appt["ends_at"] <= now:
            raise Conflict("this viewing can no longer change", code="viewing_closed")
        declined = side == "host" and appt["status"] == "proposed"
        await db.execute(conn, "UPDATE scheduling.appointments SET status = 'cancelled', cancelled_by = :me, "
                               "cancel_reason = :r WHERE id = :id",
                         {"me": ctx.actor.account_id, "r": text, "id": appointment_id})
        await db.execute(conn, "UPDATE scheduling.appointment_participants SET response = 'declined' "
                               "WHERE appointment_id = :id AND account_id = :me",
                         {"id": appointment_id,
                          "me": appt["host_account_id"] if side == "host" else appt["organizer_account_id"]})
        await audit(conn, ctx, action="viewing.cancel", target_type="appointment", target_id=appointment_id,
                    after={"by": side, "declined": declined})
        kind = "viewing_declined" if declined else "viewing_cancelled"
        for acc in _other(side, appt, listing):
            await notify(conn, account_id=acc, kind=kind, title_key=f"notify.{kind}",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/viewings?id={appointment_id}")
        return await _out(conn, ctx, await _appt(conn, appointment_id), now=now)


async def outcome(ctx: RequestContext, appointment_id: uuid.UUID, attended: bool,
                  now: datetime | None = None) -> dict[str, Any]:
    """After the time, the seller says whether the buyer came."""
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        appt = await _appt(conn, appointment_id, lock=True)
        side, _ = await _side(conn, ctx, appt)
        if side != "host":
            raise Forbidden("only the seller records how a viewing went")
        if appt["status"] != "confirmed" or appt["starts_at"] > now:
            raise Conflict("you can say how it went once the viewing time has come", code="not_yet")
        await db.execute(conn, "UPDATE scheduling.appointments SET status = :s WHERE id = :id",
                         {"s": "completed" if attended else "no_show", "id": appointment_id})
        await db.execute(conn, "UPDATE scheduling.appointment_participants SET attended = :a "
                               "WHERE appointment_id = :id AND account_id = :g",
                         {"a": attended, "id": appointment_id, "g": appt["organizer_account_id"]})
        await audit(conn, ctx, action="viewing.outcome", target_type="appointment", target_id=appointment_id,
                    after={"attended": attended})
        return await _out(conn, ctx, await _appt(conn, appointment_id), now=now)


# --- reading ------------------------------------------------------------------------------------------------------

async def _out(conn: AsyncConnection, ctx: RequestContext, appt: dict[str, Any], *, now: datetime,
               side: Side | None = None, listing: dict[str, Any] | None = None) -> dict[str, Any]:
    if side is None or listing is None:
        side, listing = await _side(conn, ctx, appt)
    other_id = appt["organizer_account_id"] if side == "host" else appt["host_account_id"]
    other = await db.fetch_one(conn, "SELECT id, display_name, handle FROM identity.accounts WHERE id = :id",
                               {"id": other_id})
    cover = await db.fetch_val(conn, """
        SELECT v.storage_key FROM listing.listing_media lm JOIN media.variants v ON v.asset_id = lm.asset_id
         WHERE lm.listing_id = :l AND lm.is_cover AND v.variant = 'thumb_320' LIMIT 1""", {"l": appt["listing_id"]})
    awaiting = _awaiting(appt)
    live = appt["status"] in LIVE and appt["ends_at"] > now
    clash = False
    if side == "host" and appt["status"] in OPEN:
        clash = bool(await db.fetch_val(conn, """
            SELECT 1 FROM scheduling.appointments WHERE listing_id = :l AND status = 'confirmed' AND id <> :id
               AND time_range && tstzrange(:s, :e, '[)') LIMIT 1""",
            {"l": appt["listing_id"], "id": appt["id"], "s": appt["starts_at"], "e": appt["ends_at"]}))
    address = None
    if appt["status"] == "confirmed" and appt["kind"] == "viewing":
        # The exact street goes to a buyer only once the viewing is confirmed.
        a = listing.get("address") or {}
        address = ", ".join(str(a[k]) for k in ("street", "building") if a.get(k)) or None
    return {
        "id": appt["id"], "kind": appt["kind"], "status": appt["status"], "side": side,
        "starts_at": appt["starts_at"], "ends_at": appt["ends_at"], "timezone": appt["timezone"],
        "note": appt["notes"], "cancel_reason": appt["cancel_reason"],
        "cancelled_by_me": appt["cancelled_by"] is not None and appt["cancelled_by"] == ctx.actor.account_id,
        "awaiting": None if awaiting is None else ("you" if awaiting == side else "them"),
        "can_confirm": live and awaiting == side, "can_propose": live, "can_cancel": live,
        "can_record": side == "host" and appt["status"] == "confirmed" and appt["starts_at"] <= now,
        "clash": clash, "address": address,
        "listing": {"id": listing["id"], "code": listing["public_code"], "title": listing["title"],
                    "cover_key": cover, "area": _pick(listing.get("location_name"), ctx.actor.locale)},
        "other": {"id": other["id"], "name": other["display_name"], "handle": other["handle"]} if other else None,
        "created_at": appt["created_at"],
    }


def _pick(names: Any, locale: str) -> str | None:
    if not isinstance(names, dict):
        return None
    return names.get(locale) or names.get("en") or next(iter(names.values()), None)


async def get(ctx: RequestContext, appointment_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        return await _out(conn, ctx, await _appt(conn, appointment_id), now=datetime.now(UTC))


async def mine(ctx: RequestContext, *, role: Side, scope: Literal["upcoming", "past"], limit: int = 50,
               now: datetime | None = None) -> list[dict[str, Any]]:
    me = ctx.actor.require_account()
    now = now or datetime.now(UTC)
    who = ("a.organizer_account_id = :me" if role == "guest" else
           "a.listing_id IN (SELECT id FROM listing.listings WHERE account_id = :me OR managed_by_account_id = :me)")
    when = ("a.status IN ('proposed','rescheduled','confirmed') AND upper(a.time_range) > :now"
            if scope == "upcoming" else
            "NOT (a.status IN ('proposed','rescheduled','confirmed') AND upper(a.time_range) > :now)")
    order = "lower(a.time_range) ASC" if scope == "upcoming" else "lower(a.time_range) DESC"
    async with db.read_only() as conn:
        ids = await db.fetch_all(conn, f"SELECT a.id FROM scheduling.appointments a WHERE a.kind IN ('viewing',"
                                       f"'virtual_viewing') AND {who} AND {when} ORDER BY {order} LIMIT :lim",
                                 {"me": me, "now": now, "lim": limit})
        out = []
        for r in ids:
            appt = await _appt(conn, r["id"])
            out.append(await _out(conn, ctx, appt, now=now))
        return out


async def calendar(ctx: RequestContext, settings: Any, appointment_id: uuid.UUID) -> str:
    from vendii.modules.scheduling.ics import event

    async with db.read_only() as conn:
        appt = await _appt(conn, appointment_id)
        out = await _out(conn, ctx, appt, now=datetime.now(UTC))
    url = f"{settings.public_web_url.rstrip('/')}/{ctx.actor.locale}/l/{out['listing']['code']}"
    where = out["address"] or out["listing"]["area"] or ""
    what = "Video viewing" if appt["kind"] == "virtual_viewing" else "Viewing"
    return event(uid=f"{appointment_id}@vendii", start=appt["starts_at"], end=appt["ends_at"],
                 summary=f"{what}: {out['listing']['title']}", description=url, location=where, url=url,
                 cancelled=appt["status"] == "cancelled")


# --- email and the periodic job ---------------------------------------------------------------------------------

def when_text(start: datetime, tz: str) -> str:
    """A date and time anyone reads the same way, in the listing's own zone: 18.12.2026 10:30 (Europe/Tirane)."""
    from zoneinfo import ZoneInfo

    return f"{start.astimezone(ZoneInfo(tz)).strftime('%d.%m.%Y %H:%M')} ({tz})"


async def _email(conn: AsyncConnection, accounts: list[uuid.UUID], template: str, listing: dict[str, Any],
                 start: datetime, tz: str, appointment_id: uuid.UUID) -> None:
    """Best effort: the notification is already stored, a mail that cannot go out never undoes the change."""
    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.notify.service import email_account

    for acc in accounts:
        try:
            async with conn.begin_nested():
                await email_account(conn, get_settings(), acc, template,
                                    {"title": listing["title"], "code": listing["public_code"],
                                     "when": when_text(start, tz)}, f"/account/viewings?id={appointment_id}")
        except Exception as exc:
            log.warning("viewing_email_failed", template=template, error=str(exc)[:200])


async def tick(conn: AsyncConnection) -> int:
    """Remind both sides the day before a confirmed viewing, and close requests whose time passed unanswered."""
    from vendii.modules.notify.service import notify

    due = await db.fetch_all(conn, """
        UPDATE scheduling.appointments SET reminder_sent_at = now()
         WHERE status = 'confirmed' AND reminder_sent_at IS NULL AND kind IN ('viewing','virtual_viewing')
           AND lower(time_range) > now() AND lower(time_range) <= now() + interval '24 hours'
        RETURNING id, listing_id, organizer_account_id, lower(time_range) AS starts_at, timezone""")
    for r in due:
        listing = await _listing(conn, r["listing_id"])
        people = [r["organizer_account_id"], *_hosts(listing)]
        for acc in people:
            await notify(conn, account_id=acc, kind="viewing_reminder", title_key="notify.viewing_reminder",
                         params={"title": listing["title"], "code": listing["public_code"]},
                         link=f"/account/viewings?id={r['id']}")
        await _email(conn, people, "viewing_reminder", listing, r["starts_at"], r["timezone"], r["id"])
    lapsed = await db.fetch_all(conn, """
        UPDATE scheduling.appointments SET status = 'cancelled', cancel_reason = 'expired'
         WHERE status IN ('proposed','rescheduled') AND kind IN ('viewing','virtual_viewing')
           AND lower(time_range) <= now()
        RETURNING id""")
    return len(due) + len(lapsed)
