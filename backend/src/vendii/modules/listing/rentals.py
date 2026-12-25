"""Renting real estate: booking requests for daily and monthly stays, applications for yearly leases.

Daily and monthly stays are booking requests. The guest picks the dates (nights, or a start date and a number of
months), how many people, and adds a message. The owner, or the broker who manages the listing, accepts or declines
it before it lapses. An accepted stay blocks its dates: two accepted stays never overlap (the database refuses it),
and any other open request for those dates is declined at once so nobody waits on dates that are gone. The owner
can also block dates by hand and share the calendar as an iCal feed with other booking sites.

A yearly lease is an application. When the owner asks for it (the default), the tenant views the home first; then
they apply with their move-in date, term, household, work and a few documents. The owner shortlists, declines or
approves with the lease terms (rent, deposit, start, length), and the tenant agrees to them. Once one tenant
agrees, the other open applications close. The contract itself is signed between the two of them.

No money moves through VENDII here. Every amount is an estimate from the listing's own price until online payment
exists. Application documents are private: only the applicant and the owner's side can open them, through
short-lived links, and they are deleted a set number of days after the application closes.
"""

from __future__ import annotations

import calendar as cal
import re
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pydantic
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int

Mode = Literal["daily", "monthly", "yearly"]
Side = Literal["guest", "host"]
MODES: dict[str, tuple[Mode, ...]] = {"rent_short": ("daily", "monthly"), "rent_long": ("monthly", "yearly")}
DOC_KINDS = ("id", "income", "employment", "references", "guarantor")
MAX_DOCUMENTS = 8
OPEN_APPLICATION = ("submitted", "shortlisted", "approved")
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"

LISTING_SQL = """
SELECT l.id, l.public_code, l.title, l.account_id, l.managed_by_account_id, l.status, l.sector_key,
       l.transaction_type, l.price_amount, l.price_currency, l.price_period, l.address, l.deleted_at,
       coalesce(co.timezone, 'Europe/Tirane') AS timezone, loc.name_i18n AS location_name
  FROM listing.listings l
  LEFT JOIN geo.countries co ON co.code = l.country_code
  LEFT JOIN geo.locations loc ON loc.id = l.location_id
 WHERE l.id = :id
"""


# --- pure rules -------------------------------------------------------------------------------------------------

def allowed_modes(transaction_type: str | None) -> tuple[Mode, ...]:
    return MODES.get(transaction_type or "", ())


def default_mode(transaction_type: str | None, period: str | None) -> Mode | None:
    if transaction_type == "rent_short":
        return "monthly" if period in ("month", "year") else "daily"
    if transaction_type == "rent_long":
        return "yearly"
    return None


def nightly_price(amount: int | None, period: str | None) -> int | None:
    """The price of one night, where the listing's price allows a fair reading of it."""
    if amount is None:
        return None
    if period in ("night", "day"):
        return amount
    if period == "week":
        return round(amount / 7)
    return None


def monthly_price(amount: int | None, period: str | None) -> int | None:
    if amount is None:
        return None
    if period == "month":
        return amount
    if period == "year":
        return round(amount / 12)
    if period == "week":
        return round(amount * 52 / 12)
    if period in ("night", "day"):
        return amount * 30
    return None


def estimate(mode: Mode, amount: int | None, period: str | None, units: int, cleaning_fee: int | None) -> int | None:
    """What the stay comes to, before anything the two sides agree separately. None where the price can't tell."""
    unit = nightly_price(amount, period) if mode == "daily" else monthly_price(amount, period)
    if unit is None:
        return None
    return unit * units + ((cleaning_fee or 0) if mode == "daily" else 0)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, cal.monthrange(year, month)[1]))


def stay_end(mode: Mode, start: date, *, end: date | None, months: int | None) -> tuple[date, int]:
    """The day the stay ends (the check-out day, not stayed) and its length in nights or months."""
    if mode == "daily":
        if end is None or end <= start:
            raise ValueError("bad_dates")
        return end, (end - start).days
    if not months or months < 1:
        raise ValueError("bad_months")
    return add_months(start, months), months


def check_stay(terms: dict[str, Any], start: date, units: int, today: date) -> None:
    """Raises ValueError with a code when the stay breaks the owner's terms."""
    if start < today + timedelta(days=int(terms["notice_days"])):
        raise ValueError("too_soon")
    if start > today + timedelta(days=int(terms["horizon_days"])):
        raise ValueError("too_far")
    if units < int(terms["min_stay"]):
        raise ValueError("too_short")
    if terms.get("max_stay") and units > int(terms["max_stay"]):
        raise ValueError("too_long")


def merge(ranges: list[tuple[date, date]]) -> list[tuple[date, date]]:
    out: list[tuple[date, date]] = []
    for s, e in sorted(ranges):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def new_code(prefix: str) -> str:
    return prefix + "".join(secrets.choice(CODE_ALPHABET) for _ in range(7))


def _when(field: str, v: date) -> list[str]:
    """An all-day date (nights) or an exact moment in UTC (car hours)."""
    if isinstance(v, datetime):
        return [f"{field}:{v.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}"]
    return [f"{field};VALUE=DATE:{v.strftime('%Y%m%d')}"]


def ical_calendar(name: str, events: Sequence[tuple[str, date, date, str]], stamp: datetime) -> str:
    """An all-day calendar other booking sites can read: one event per booked or blocked stretch, no guest names."""
    def esc(v: str) -> str:
        return re.sub(r"([,;\\])", r"\\\1", v).replace("\n", "\\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//VENDII//Rentals//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{esc(name)[:200]}"]
    for uid, start, end, summary in events:
        lines += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}",
                  *_when("DTSTART", start), *_when("DTEND", end),
                  f"SUMMARY:{esc(summary)}", "TRANSP:OPAQUE", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# --- input ------------------------------------------------------------------------------------------------------

class TermsIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    mode: Mode
    enabled: bool = True
    min_stay: int = pydantic.Field(default=1, ge=1, le=365)
    max_stay: int | None = pydantic.Field(default=None, ge=1, le=365)
    max_guests: int | None = pydantic.Field(default=None, ge=1, le=50)
    check_in_from: time | None = None
    check_out_until: time | None = None
    cleaning_fee: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    deposit_amount: int | None = pydantic.Field(default=None, ge=0, le=10_000_000_000)
    notice_days: int = pydantic.Field(default=1, ge=0, le=90)
    horizon_days: int = pydantic.Field(default=365, ge=30, le=730)
    house_rules: str | None = pydantic.Field(default=None, max_length=2000)
    require_viewing: bool = True
    documents: list[str] = pydantic.Field(default_factory=list, max_length=5)

    @pydantic.field_validator("documents")
    @classmethod
    def _docs(cls, v: list[str]) -> list[str]:
        if any(d not in DOC_KINDS for d in v):
            raise ValueError("unknown document")
        return sorted(set(v), key=DOC_KINDS.index)

    @pydantic.model_validator(mode="after")
    def _range(self) -> TermsIn:
        if self.max_stay is not None and self.max_stay < self.min_stay:
            raise ValueError("the longest stay is shorter than the shortest")
        if self.mode != "daily" and self.min_stay > 60:
            raise ValueError("a monthly stay is at most 60 months")
        return self


class BookingIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    start: date
    end: date | None = None
    months: int | None = pydantic.Field(default=None, ge=1, le=60)
    guests: int = pydantic.Field(default=1, ge=1, le=50)
    message: str | None = pydantic.Field(default=None, max_length=1000)


class BlockIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    start: date
    end: date
    note: str | None = pydantic.Field(default=None, max_length=200)


class DocumentIn(pydantic.BaseModel):
    asset_id: uuid.UUID
    kind: Literal["id", "income", "employment", "references", "guarantor", "other"]


class ApplicationIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    move_in: date
    term_months: int = pydantic.Field(ge=1, le=120)
    occupants: int = pydantic.Field(default=1, ge=1, le=50)
    pets: bool = False
    employment: str | None = pydantic.Field(default=None, max_length=200)
    monthly_income: int | None = pydantic.Field(default=None, ge=0, le=100_000_000_000)
    income_currency: str | None = pydantic.Field(default=None, pattern=r"^[A-Z]{3}$")
    message: str | None = pydantic.Field(default=None, max_length=2000)
    documents: list[DocumentIn] = pydantic.Field(default_factory=list, max_length=MAX_DOCUMENTS)

    @pydantic.model_validator(mode="after")
    def _income(self) -> ApplicationIn:
        if (self.monthly_income is None) != (self.income_currency is None):
            raise ValueError("give the income with its currency")
        return self


class LeaseIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    rent_amount: int = pydantic.Field(gt=0, le=100_000_000_000)
    currency: str = pydantic.Field(pattern=r"^[A-Z]{3}$")
    deposit_amount: int | None = pydantic.Field(default=None, ge=0, le=100_000_000_000)
    start_on: date
    term_months: int = pydantic.Field(ge=1, le=120)
    notes: str | None = pydantic.Field(default=None, max_length=1000)


# --- shared helpers -----------------------------------------------------------------------------------------------

def _state(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return (getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
            or getattr(getattr(orig, "__cause__", None), "sqlstate", None))


def _d(v: Any) -> date:
    """A database date (drivers differ: a date, or its ISO text)."""
    return v if isinstance(v, date) and not isinstance(v, datetime) else date.fromisoformat(str(v)[:10])


def _today(tz: str, now: datetime) -> date:
    return now.astimezone(ZoneInfo(tz)).date()


def _pick(names: Any, locale: str) -> str | None:
    if not isinstance(names, dict):
        return None
    return names.get(locale) or names.get("en") or next(iter(names.values()), None)


async def _listing(conn: AsyncConnection, listing_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, LISTING_SQL + (" FOR UPDATE OF l" if lock else ""), {"id": listing_id})
    if row is None or row["deleted_at"] is not None:
        raise NotFound("listing not found")
    return dict(row)


async def _can_host(conn: AsyncConnection, ctx: RequestContext, listing: dict[str, Any]) -> bool:
    from vendii.modules.listing.service import _role

    if ctx.actor.account_id is None:
        return False
    try:
        await _role(conn, ctx, listing, "arrange_viewing")
        return True
    except Forbidden:
        return False


def _hosts(listing: dict[str, Any]) -> list[uuid.UUID]:
    out = [listing["account_id"]]
    if listing["managed_by_account_id"] and listing["managed_by_account_id"] not in out:
        out.append(listing["managed_by_account_id"])
    return out


def _rentable(listing: dict[str, Any]) -> bool:
    return listing["sector_key"] == "real_estate" and bool(allowed_modes(listing["transaction_type"]))


def _default_terms(listing: dict[str, Any]) -> dict[str, Any]:
    mode = default_mode(listing["transaction_type"], listing["price_period"])
    return {"mode": mode, "enabled": True, "min_stay": 1, "max_stay": None, "max_guests": None,
            "check_in_from": None, "check_out_until": None, "cleaning_fee": None, "deposit_amount": None,
            "notice_days": 1, "horizon_days": 365, "house_rules": None, "require_viewing": True,
            "documents": [], "ical_token": None, "custom": False}


async def _terms(conn: AsyncConnection, listing: dict[str, Any]) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT * FROM listing.rental_terms WHERE listing_id = :id", {"id": listing["id"]})
    if row is None:
        return _default_terms(listing)
    out = dict(row)
    out["documents"] = list(out["documents"] or [])
    out["custom"] = True
    if out["mode"] not in allowed_modes(listing["transaction_type"]):
        # The listing changed from short to long rent (or back): its old mode no longer fits.
        out["mode"] = default_mode(listing["transaction_type"], listing["price_period"])
    return out


def _hm(v: Any) -> str | None:
    if v is None:
        return None
    return (v if isinstance(v, time) else time.fromisoformat(str(v))).strftime("%H:%M")


def _public_terms(terms: dict[str, Any]) -> dict[str, Any]:
    return {"mode": terms["mode"], "min_stay": terms["min_stay"], "max_stay": terms["max_stay"],
            "max_guests": terms["max_guests"], "check_in_from": _hm(terms["check_in_from"]),
            "check_out_until": _hm(terms["check_out_until"]), "cleaning_fee": terms["cleaning_fee"],
            "deposit_amount": terms["deposit_amount"], "notice_days": terms["notice_days"],
            "horizon_days": terms["horizon_days"], "house_rules": terms["house_rules"],
            "require_viewing": terms["require_viewing"], "documents": terms["documents"]}


async def _busy(conn: AsyncConnection, listing_id: uuid.UUID, start: date, end: date, *,
                skip_booking: uuid.UUID | None = None) -> list[tuple[date, date]]:
    rows = await db.fetch_all(conn, """
        SELECT lower(stay) AS s, upper(stay) AS e FROM listing.stay_bookings
         WHERE listing_id = :l AND status = 'accepted' AND stay && daterange(:a, :b, '[)')
           AND (CAST(:skip AS uuid) IS NULL OR id <> :skip)
        UNION ALL
        SELECT lower(days), upper(days) FROM listing.blocked_dates
         WHERE listing_id = :l AND days && daterange(:a, :b, '[)')""",
        {"l": listing_id, "a": start, "b": end, "skip": skip_booking})
    return merge([(_d(r["s"]), _d(r["e"])) for r in rows])


async def _cover(conn: AsyncConnection, listing_id: uuid.UUID) -> str | None:
    key: str | None = await db.fetch_val(conn, """
        SELECT v.storage_key FROM listing.listing_media lm JOIN media.variants v ON v.asset_id = lm.asset_id
         WHERE lm.listing_id = :l AND lm.is_cover AND v.variant = 'thumb_320' LIMIT 1""", {"l": listing_id})
    return key


async def _listing_out(conn: AsyncConnection, ctx: RequestContext, listing: dict[str, Any]) -> dict[str, Any]:
    return {"id": listing["id"], "code": listing["public_code"], "title": listing["title"],
            "cover_key": await _cover(conn, listing["id"]),
            "area": _pick(listing.get("location_name"), ctx.actor.locale)}


async def _person(conn: AsyncConnection, account_id: uuid.UUID) -> dict[str, Any] | None:
    row = await db.fetch_one(conn, "SELECT id, display_name, handle FROM identity.accounts WHERE id = :id",
                             {"id": account_id})
    return {"id": row["id"], "name": row["display_name"], "handle": row["handle"]} if row else None


def _address(listing: dict[str, Any]) -> str | None:
    a = listing.get("address") or {}
    return ", ".join(str(a[k]) for k in ("street", "building") if a.get(k)) or None


async def _notify_all(conn: AsyncConnection, accounts: list[uuid.UUID], kind: str, listing: dict[str, Any],
                      link: str, email: bool = False, extra: dict[str, Any] | None = None) -> None:
    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.notify.service import email_account, notify

    params = {"title": listing["title"], "code": listing["public_code"], **(extra or {})}
    for acc in accounts:
        await notify(conn, account_id=acc, kind=kind, title_key=f"notify.{kind}", params=params, link=link)
        if not email:
            continue
        try:  # best effort: the notification is stored, a mail that can't go out never undoes the change
            async with conn.begin_nested():
                await email_account(conn, get_settings(), acc, kind, params, link)
        except Exception as exc:
            log.warning("rental_email_failed", template=kind, error=str(exc)[:200])


# --- owner: terms, blocked dates, calendar feed -----------------------------------------------------------------

async def _host_listing(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID, *,
                        lock: bool = False) -> dict[str, Any]:
    listing = await _listing(conn, listing_id, lock=lock)
    if not await _can_host(conn, ctx, listing):
        raise Forbidden("you cannot change this listing")
    if not _rentable(listing):
        raise ValidationFailed("only real estate for rent takes bookings", code="not_for_rent")
    return listing


async def _terms_out(conn: AsyncConnection, listing: dict[str, Any], today: date) -> dict[str, Any]:
    terms = await _terms(conn, listing)
    blocks = await db.fetch_all(conn, """
        SELECT id, lower(days) AS start, upper(days) AS "end", note FROM listing.blocked_dates
         WHERE listing_id = :l AND upper(days) > :t ORDER BY lower(days)""", {"l": listing["id"], "t": today})
    return {**_public_terms(terms), "enabled": terms["enabled"], "custom": terms["custom"],
            "modes": list(allowed_modes(listing["transaction_type"])),
            "ical": bool(terms["ical_token"]), "ical_token": terms["ical_token"],
            "price": {"amount": listing["price_amount"], "currency": listing["price_currency"],
                      "period": listing["price_period"]},
            "blocked": [dict(b) for b in blocks]}


async def get_terms(ctx: RequestContext, listing_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        return await _terms_out(conn, listing, _today(listing["timezone"], now))


async def put_terms(ctx: RequestContext, listing_id: uuid.UUID, body: TermsIn,
                    now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        if body.mode not in allowed_modes(listing["transaction_type"]):
            raise ValidationFailed("this kind of rent can't use that mode", code="bad_mode")
        if body.mode != "daily" and (body.cleaning_fee or body.check_in_from or body.check_out_until):
            raise ValidationFailed("cleaning fee and check-in times are for nightly stays", code="daily_only")
        if body.mode == "daily" and body.min_stay > 365:
            raise ValidationFailed("too long", code="too_long")
        values = body.model_dump()
        await db.execute(conn, """
            INSERT INTO listing.rental_terms (listing_id, mode, enabled, min_stay, max_stay, max_guests, check_in_from,
                   check_out_until, cleaning_fee, deposit_amount, notice_days, horizon_days, house_rules,
                   require_viewing, documents)
            VALUES (:id, :mode, :enabled, :min_stay, :max_stay, :max_guests, :check_in_from, :check_out_until,
                    :cleaning_fee, :deposit_amount, :notice_days, :horizon_days, :house_rules, :require_viewing,
                    CAST(:documents AS text[]))
            ON CONFLICT (listing_id) DO UPDATE SET mode = EXCLUDED.mode, enabled = EXCLUDED.enabled,
                   min_stay = EXCLUDED.min_stay, max_stay = EXCLUDED.max_stay, max_guests = EXCLUDED.max_guests,
                   check_in_from = EXCLUDED.check_in_from, check_out_until = EXCLUDED.check_out_until,
                   cleaning_fee = EXCLUDED.cleaning_fee, deposit_amount = EXCLUDED.deposit_amount,
                   notice_days = EXCLUDED.notice_days, horizon_days = EXCLUDED.horizon_days,
                   house_rules = EXCLUDED.house_rules, require_viewing = EXCLUDED.require_viewing,
                   documents = EXCLUDED.documents""",
            {**values, "id": listing_id, "house_rules": (body.house_rules or "").strip() or None})
        await audit(conn, ctx, action="rental.terms", target_type="listing", target_id=listing_id,
                    after={"mode": body.mode, "enabled": body.enabled})
        return await _terms_out(conn, listing, _today(listing["timezone"], now))


async def _ensure_terms_row(conn: AsyncConnection, listing: dict[str, Any]) -> None:
    terms = await _terms(conn, listing)
    if not terms["custom"]:
        await db.execute(conn, "INSERT INTO listing.rental_terms (listing_id, mode) VALUES (:id, :m) "
                               "ON CONFLICT (listing_id) DO NOTHING", {"id": listing["id"], "m": terms["mode"]})


async def block(ctx: RequestContext, listing_id: uuid.UUID, body: BlockIn,
                now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if body.end <= body.start:
        raise ValidationFailed("the last day comes before the first", code="bad_dates")
    if (body.end - body.start).days > 730:
        raise ValidationFailed("block at most two years at once", code="too_long")
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        today = _today(listing["timezone"], now)
        if body.end <= today:
            raise ValidationFailed("these days have passed", code="dates_passed")
        if await db.fetch_val(conn, "SELECT 1 FROM listing.stay_bookings WHERE listing_id = :l AND status = 'accepted' "
                                    "AND stay && daterange(:a, :b, '[)') LIMIT 1",
                              {"l": listing_id, "a": body.start, "b": body.end}):
            raise Conflict("a guest is booked on some of these days", code="dates_booked")
        try:
            async with conn.begin_nested():
                await db.execute(conn, "INSERT INTO listing.blocked_dates (listing_id, days, note, created_by) "
                                       "VALUES (:l, daterange(:a, :b, '[)'), :n, :me)",
                                 {"l": listing_id, "a": body.start, "b": body.end,
                                  "n": (body.note or "").strip() or None, "me": ctx.actor.account_id})
        except DBAPIError as exc:
            if _state(exc) == "23P01":
                raise Conflict("some of these days are already blocked", code="dates_blocked") from None
            raise
        await audit(conn, ctx, action="rental.block", target_type="listing", target_id=listing_id,
                    after={"start": body.start.isoformat(), "end": body.end.isoformat()})
        return await _terms_out(conn, listing, today)


async def unblock(ctx: RequestContext, listing_id: uuid.UUID, block_id: uuid.UUID,
                  now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        gone = await db.fetch_val(conn, "DELETE FROM listing.blocked_dates WHERE id = :b AND listing_id = :l "
                                        "RETURNING id", {"b": block_id, "l": listing_id})
        if gone is None:
            raise NotFound("blocked dates not found")
        await audit(conn, ctx, action="rental.unblock", target_type="listing", target_id=listing_id)
        return await _terms_out(conn, listing, _today(listing["timezone"], now))


async def rotate_ical(ctx: RequestContext, listing_id: uuid.UUID, *, off: bool = False,
                      now: datetime | None = None) -> dict[str, Any]:
    """A new private feed address (the old one stops working), or none."""
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        await _ensure_terms_row(conn, listing)
        await db.execute(conn, "UPDATE listing.rental_terms SET ical_token = :t WHERE listing_id = :id",
                         {"t": None if off else secrets.token_urlsafe(24), "id": listing_id})
        await audit(conn, ctx, action="rental.ical", target_type="listing", target_id=listing_id,
                    after={"on": not off})
        return await _terms_out(conn, listing, _today(listing["timezone"], now))


async def ical(token: str, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,64}", token):
        raise NotFound("calendar not found")
    async with db.read_only() as conn:
        listing_id = await db.fetch_val(conn, "SELECT listing_id FROM listing.rental_terms WHERE ical_token = :t",
                                        {"t": token})
        if listing_id is None:
            raise NotFound("calendar not found")
        listing = await _listing(conn, listing_id)
        since = _today(listing["timezone"], now) - timedelta(days=30)
        rows = await db.fetch_all(conn, """
            SELECT id, lower(stay) AS s, upper(stay) AS e, 'booked' AS what FROM listing.stay_bookings
             WHERE listing_id = :l AND status = 'accepted' AND upper(stay) > :since
            UNION ALL
            SELECT id, lower(days), upper(days), 'blocked' FROM listing.blocked_dates
             WHERE listing_id = :l AND upper(days) > :since
            ORDER BY 2""", {"l": listing_id, "since": since})
    events = [(f"{r['id']}@vendii", _d(r["s"]), _d(r["e"]), "Booked on VENDII" if r["what"] == "booked" else "Not available")
              for r in rows]
    return ical_calendar(f"VENDII {listing['public_code']}", events, now)


# --- the listing page -------------------------------------------------------------------------------------------

async def _viewing_done(conn: AsyncConnection, listing_id: uuid.UUID, me: uuid.UUID, now: datetime) -> uuid.UUID | None:
    """The applicant's viewing of this home that has happened (or, for a confirmed one, whose time has come)."""
    found: uuid.UUID | None = await db.fetch_val(conn, """
        SELECT id FROM scheduling.appointments
         WHERE listing_id = :l AND organizer_account_id = :me AND kind IN ('viewing','virtual_viewing')
           AND (status = 'completed' OR (status = 'confirmed' AND lower(time_range) <= :now))
         ORDER BY lower(time_range) DESC LIMIT 1""", {"l": listing_id, "me": me, "now": now})
    return found


async def rental(ctx: RequestContext, settings: Settings, listing_id: uuid.UUID,
                 now: datetime | None = None) -> dict[str, Any]:
    """What a visitor needs to book or apply: the terms, the busy days, and their own open request if any."""
    from vendii.modules.listing.domain import PUBLIC

    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        if not _rentable(listing):
            return {"available": False, "mode": None}
        terms = await _terms(conn, listing)
        today = _today(listing["timezone"], now)
        host = await _can_host(conn, ctx, listing)
        available = terms["enabled"] and listing["status"] in PUBLIC
        horizon = today + timedelta(days=int(terms["horizon_days"]) + 400)
        busy = await _busy(conn, listing_id, today, horizon) if terms["mode"] != "yearly" else []
        mine: dict[str, Any] | None = None
        viewing = None
        if ctx.actor.account_id is not None and not host:
            me = ctx.actor.account_id
            if terms["mode"] == "yearly":
                aid = await db.fetch_val(conn, """
                    SELECT id FROM listing.rental_applications WHERE listing_id = :l AND applicant_account_id = :me
                       AND (status IN ('submitted','shortlisted','approved') OR (status = 'agreed'))
                     ORDER BY created_at DESC LIMIT 1""", {"l": listing_id, "me": me})
                if aid is not None:
                    mine = await _aout(conn, ctx, settings, await _application(conn, aid), now=now, documents=False)
                viewing = await _viewing_done(conn, listing_id, me, now)
            else:
                bid = await db.fetch_val(conn, """
                    SELECT id FROM listing.stay_bookings WHERE listing_id = :l AND guest_account_id = :me
                       AND (status = 'requested' OR (status = 'accepted' AND upper(stay) > :t))
                     ORDER BY lower(stay) LIMIT 1""", {"l": listing_id, "me": me, "t": today})
                if bid is not None:
                    mine = await _bout(conn, ctx, await _booking(conn, bid), now=now)
    unit = (nightly_price(listing["price_amount"], listing["price_period"]) if terms["mode"] == "daily"
            else monthly_price(listing["price_amount"], listing["price_period"]))
    return {
        "available": available, "is_host": host, "mode": terms["mode"], "terms": _public_terms(terms),
        "timezone": listing["timezone"], "today": today,
        "unit_price": {"amount": unit, "currency": listing["price_currency"]} if unit is not None else None,
        "busy": [{"start": s, "end": e} for s, e in busy], "mine": mine,
        "viewed": viewing is not None,
        "can_apply": terms["mode"] == "yearly" and (viewing is not None or not terms["require_viewing"]),
    }


# --- stays: request and answer ----------------------------------------------------------------------------------

BOOKING_SQL = """
SELECT b.*, lower(b.stay) AS starts_on, upper(b.stay) AS ends_on FROM listing.stay_bookings b WHERE b.id = :id
"""


async def _booking(conn: AsyncConnection, booking_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, BOOKING_SQL + (" FOR UPDATE" if lock else ""), {"id": booking_id})
    if row is None:
        raise NotFound("booking not found")
    out = dict(row)
    out["starts_on"], out["ends_on"] = _d(out["starts_on"]), _d(out["ends_on"])
    return out


async def _booking_side(conn: AsyncConnection, ctx: RequestContext,
                        booking: dict[str, Any]) -> tuple[Side, dict[str, Any]]:
    listing = await _listing_any(conn, booking["listing_id"])
    if ctx.actor.account_id is not None and booking["guest_account_id"] == ctx.actor.account_id:
        return "guest", listing
    if await _can_host(conn, ctx, listing):
        return "host", listing
    raise NotFound("booking not found")  # not one of its people: it does not exist for you


async def _listing_any(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any]:
    """The listing even if it was removed since, so old stays still read."""
    row = await db.fetch_one(conn, LISTING_SQL, {"id": listing_id})
    if row is None:
        raise NotFound("listing not found")
    return dict(row)


async def request_booking(ctx: RequestContext, listing_id: uuid.UUID, body: BookingIn,
                          now: datetime | None = None) -> dict[str, Any]:
    from vendii.modules.listing.domain import PUBLIC

    me = ctx.actor.require_account()
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id)
        if not _rentable(listing):
            raise NotAvailable("this listing is not for rent", code="not_for_rent")
        if await _can_host(conn, ctx, listing):
            raise ValidationFailed("this is your own listing", code="own_listing")
        terms = await _terms(conn, listing)
        if terms["mode"] == "yearly":
            raise ValidationFailed("this home is let by the year: apply instead", code="apply_instead")
        if not terms["enabled"] or listing["status"] not in PUBLIC:
            raise NotAvailable("the owner is not taking bookings right now", code="bookings_closed")
        mode: Mode = terms["mode"]
        try:
            end, units = stay_end(mode, body.start, end=body.end, months=body.months)
            check_stay(terms, body.start, units, _today(listing["timezone"], now))
        except ValueError as exc:
            raise ValidationFailed("these dates don't fit the owner's terms", code=str(exc),
                                   details={"min": terms["min_stay"], "max": terms["max_stay"]}) from None
        if terms["max_guests"] and body.guests > terms["max_guests"]:
            raise ValidationFailed("too many guests", code="too_many_guests", details={"max": terms["max_guests"]})
        if await _busy(conn, listing_id, body.start, end):
            raise Conflict("some of these days are taken", code="dates_taken")
        cap = await setting_int(conn, "rentals.max_open_requests", 5, lo=1, hi=50)
        if await db.fetch_val(conn, "SELECT count(*) FROM listing.stay_bookings WHERE guest_account_id = :me "
                                    "AND status = 'requested'", {"me": me}) >= cap:
            raise Conflict("you have many open requests already", code="too_many_requests", details={"max": cap})
        hours = await setting_int(conn, "rentals.response_hours", 24, lo=2, hi=168)
        fee = terms["cleaning_fee"] if mode == "daily" else None
        total = estimate(mode, listing["price_amount"], listing["price_period"], units, fee)
        bid = None
        for _ in range(5):
            try:
                async with conn.begin_nested():
                    bid = await db.fetch_val(conn, """
                        INSERT INTO listing.stay_bookings (code, listing_id, mode, guest_account_id, host_account_id,
                               stay, units, guests, price_amount, price_currency, price_period, cleaning_fee,
                               estimate_amount, message, respond_by)
                        VALUES (:code, :l, :mode, :me, :h, daterange(:a, :b, '[)'), :u, :g, :pa, :pc, :pp, :fee,
                                :est, :msg, :rb)
                        RETURNING id""",
                        {"code": new_code("B"), "l": listing_id, "mode": mode, "me": me, "h": listing["account_id"],
                         "a": body.start, "b": end, "u": units, "g": body.guests, "pa": listing["price_amount"],
                         "pc": listing["price_currency"], "pp": listing["price_period"], "fee": fee, "est": total,
                         "msg": (body.message or "").strip() or None, "rb": now + timedelta(hours=hours)})
                break
            except DBAPIError as exc:
                if _state(exc) != "23505":
                    raise
                if await db.fetch_val(conn, "SELECT 1 FROM listing.stay_bookings WHERE listing_id = :l "
                                            "AND guest_account_id = :me AND status = 'requested'",
                                      {"l": listing_id, "me": me}):
                    raise Conflict("you already asked to book this home", code="booking_exists") from None
        if bid is None:
            raise Conflict("try again", code="busy")
        await audit(conn, ctx, action="booking.request", target_type="stay_booking", target_id=bid,
                    after={"listing": str(listing_id), "units": units})
        await _notify_all(conn, _hosts(listing), "booking_requested", listing, f"/account/rentals?booking={bid}",
                          email=True, extra={"dates": _dates(body.start, end)})
        return await _bout(conn, ctx, await _booking(conn, bid), now=now)


def _dates(start: date, end: date) -> str:
    return f"{start.strftime('%d.%m.%Y')} – {end.strftime('%d.%m.%Y')}"


async def accept(ctx: RequestContext, booking_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        b = await _booking(conn, booking_id)
        side, listing = await _booking_side(conn, ctx, b)
        if side != "host":
            raise Forbidden("only the owner accepts a booking")
        await _listing(conn, b["listing_id"], lock=True)  # one answer at a time per home
        b = await _booking(conn, booking_id, lock=True)
        if b["status"] != "requested":
            raise Conflict("this request was already answered", code="not_open")
        if b["respond_by"] <= now or b["starts_on"] < _today(listing["timezone"], now):
            raise Conflict("this request has lapsed", code="lapsed")
        if await _busy(conn, b["listing_id"], b["starts_on"], b["ends_on"], skip_booking=booking_id):
            raise Conflict("some of these days are taken", code="dates_taken")
        try:
            async with conn.begin_nested():
                await db.execute(conn, "UPDATE listing.stay_bookings SET status = 'accepted', responded_at = :now "
                                       "WHERE id = :id", {"now": now, "id": booking_id})
        except DBAPIError as exc:
            if _state(exc) == "23P01":
                raise Conflict("some of these days are taken", code="dates_taken") from None
            raise
        await audit(conn, ctx, action="booking.accept", target_type="stay_booking", target_id=booking_id)
        await _notify_all(conn, [b["guest_account_id"]], "booking_accepted", listing,
                          f"/account/rentals?booking={booking_id}", email=True,
                          extra={"dates": _dates(b["starts_on"], b["ends_on"])})
        # Nobody keeps waiting on days that are gone.
        lost = await db.fetch_all(conn, """
            UPDATE listing.stay_bookings SET status = 'declined', closed_reason = 'dates_taken', responded_at = :now
             WHERE listing_id = :l AND status = 'requested' AND id <> :id AND stay && daterange(:a, :b, '[)')
            RETURNING id, guest_account_id""",
            {"now": now, "l": b["listing_id"], "id": booking_id, "a": b["starts_on"], "b": b["ends_on"]})
        for r in lost:
            await _notify_all(conn, [r["guest_account_id"]], "booking_declined", listing,
                              f"/account/rentals?booking={r['id']}")
        return await _bout(conn, ctx, await _booking(conn, booking_id), now=now)


async def decline(ctx: RequestContext, booking_id: uuid.UUID, reason: str | None,
                  now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        b = await _booking(conn, booking_id, lock=True)
        side, listing = await _booking_side(conn, ctx, b)
        if side != "host":
            raise Forbidden("only the owner declines a booking")
        if b["status"] != "requested":
            raise Conflict("this request was already answered", code="not_open")
        await db.execute(conn, "UPDATE listing.stay_bookings SET status = 'declined', decline_reason = :r, "
                               "responded_at = :now WHERE id = :id",
                         {"r": (reason or "").strip()[:500] or None, "now": now, "id": booking_id})
        await audit(conn, ctx, action="booking.decline", target_type="stay_booking", target_id=booking_id)
        await _notify_all(conn, [b["guest_account_id"]], "booking_declined", listing,
                          f"/account/rentals?booking={booking_id}", email=True)
        return await _bout(conn, ctx, await _booking(conn, booking_id), now=now)


async def cancel(ctx: RequestContext, booking_id: uuid.UUID, reason: str | None,
                 now: datetime | None = None) -> dict[str, Any]:
    """The guest withdraws a request or cancels a stay; the owner cancels a stay (with a reason). Never once the
    stay has started."""
    now = now or datetime.now(UTC)
    text = (reason or "").strip()[:500] or None
    async with db.transaction(ctx) as conn:
        b = await _booking(conn, booking_id, lock=True)
        side, listing = await _booking_side(conn, ctx, b)
        today = _today(listing["timezone"], now)
        if b["status"] == "requested":
            if side != "guest":
                raise Conflict("decline the request instead", code="decline_instead")
        elif b["status"] == "accepted":
            if b["starts_on"] <= today:
                raise Conflict("the stay has started", code="stay_started")
            if side == "host" and not text:
                raise ValidationFailed("tell the guest why", code="reason_needed")
        else:
            raise Conflict("this booking is closed", code="not_open")
        await db.execute(conn, "UPDATE listing.stay_bookings SET status = 'cancelled', cancel_reason = :r, "
                               "cancelled_by = :me WHERE id = :id",
                         {"r": text, "me": ctx.actor.account_id, "id": booking_id})
        await audit(conn, ctx, action="booking.cancel", target_type="stay_booking", target_id=booking_id,
                    after={"by": side, "was": b["status"]})
        others = [b["guest_account_id"]] if side == "host" else _hosts(listing)
        await _notify_all(conn, others, "booking_cancelled", listing, f"/account/rentals?booking={booking_id}",
                          email=b["status"] == "accepted")
        return await _bout(conn, ctx, await _booking(conn, booking_id), now=now)


async def _bout(conn: AsyncConnection, ctx: RequestContext, b: dict[str, Any], *, now: datetime,
                side: Side | None = None, listing: dict[str, Any] | None = None) -> dict[str, Any]:
    if side is None or listing is None:
        side, listing = await _booking_side(conn, ctx, b)
    today = _today(listing["timezone"], now)
    terms = await _terms(conn, listing)
    open_ = b["status"] == "requested" and b["respond_by"] > now and b["starts_on"] >= today
    live = b["status"] == "accepted" and b["starts_on"] > today
    other = await _person(conn, b["host_account_id"] if side == "guest" else b["guest_account_id"])
    return {
        "id": b["id"], "code": b["code"], "type": "booking", "mode": b["mode"], "status": b["status"], "side": side,
        "start": b["starts_on"], "end": b["ends_on"], "units": b["units"], "guests": b["guests"],
        "price": {"amount": b["price_amount"], "currency": b["price_currency"], "period": b["price_period"]},
        "cleaning_fee": b["cleaning_fee"], "estimate": {"amount": b["estimate_amount"], "currency": b["price_currency"]},
        "deposit_amount": terms["deposit_amount"],
        "check_in_from": _hm(terms["check_in_from"]) if b["mode"] == "daily" else None,
        "check_out_until": _hm(terms["check_out_until"]) if b["mode"] == "daily" else None,
        "message": b["message"], "respond_by": b["respond_by"], "closed_reason": b["closed_reason"],
        "decline_reason": b["decline_reason"], "cancel_reason": b["cancel_reason"],
        "cancelled_by_me": b["cancelled_by"] is not None and b["cancelled_by"] == ctx.actor.account_id,
        "can_accept": side == "host" and open_, "can_decline": side == "host" and open_,
        "can_cancel": (side == "guest" and open_) or live,
        "address": _address(listing) if b["status"] == "accepted" else None,
        "listing": await _listing_out(conn, ctx, listing), "other": other, "created_at": b["created_at"],
    }


async def get_booking(ctx: RequestContext, booking_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        return await _bout(conn, ctx, await _booking(conn, booking_id), now=datetime.now(UTC))


# --- yearly: applications ---------------------------------------------------------------------------------------

APPLICATION_SQL = "SELECT * FROM listing.rental_applications WHERE id = :id"


async def _application(conn: AsyncConnection, application_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, APPLICATION_SQL + (" FOR UPDATE" if lock else ""), {"id": application_id})
    if row is None:
        raise NotFound("application not found")
    return dict(row)


async def _application_side(conn: AsyncConnection, ctx: RequestContext,
                            app: dict[str, Any]) -> tuple[Side, dict[str, Any]]:
    listing = await _listing_any(conn, app["listing_id"])
    if ctx.actor.account_id is not None and app["applicant_account_id"] == ctx.actor.account_id:
        return "guest", listing
    if await _can_host(conn, ctx, listing):
        return "host", listing
    raise NotFound("application not found")


async def _check_documents(conn: AsyncConnection, me: uuid.UUID, docs: list[DocumentIn]) -> list[dict[str, str]]:
    ids = list(dict.fromkeys(d.asset_id for d in docs))
    if len(ids) != len(docs):
        raise ValidationFailed("the same file was added twice", code="bad_documents")
    if not ids:
        return []
    rows = await db.fetch_all(conn, "SELECT id, purpose, status, owner_account_id FROM media.assets "
                                    "WHERE id = ANY(:ids)", {"ids": ids})
    by_id = {r["id"]: r for r in rows}
    for i in ids:
        r = by_id.get(i)
        if r is None or r["owner_account_id"] != me or r["status"] in ("deleted", "uploaded"):
            raise ValidationFailed("one of the files can't be found", code="bad_documents")
        if r["purpose"] != "deal_document":
            raise ValidationFailed("one of the files isn't a private document", code="bad_documents")
        if r["status"] == "rejected":
            raise ValidationFailed("one of the files was rejected", code="media_rejected")
    return [{"asset_id": str(d.asset_id), "kind": d.kind} for d in docs]


async def apply(ctx: RequestContext, listing_id: uuid.UUID, body: ApplicationIn,
                now: datetime | None = None) -> dict[str, Any]:
    from vendii.config import get_settings
    from vendii.modules.listing.domain import PUBLIC

    me = ctx.actor.require_account()
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id)
        if not _rentable(listing):
            raise NotAvailable("this listing is not for rent", code="not_for_rent")
        if await _can_host(conn, ctx, listing):
            raise ValidationFailed("this is your own listing", code="own_listing")
        terms = await _terms(conn, listing)
        if terms["mode"] != "yearly":
            raise ValidationFailed("this home takes booking requests", code="book_instead")
        if not terms["enabled"] or listing["status"] not in PUBLIC:
            raise NotAvailable("the owner is not taking applications right now", code="applications_closed")
        today = _today(listing["timezone"], now)
        if body.move_in < today or body.move_in > today + timedelta(days=365):
            raise ValidationFailed("pick a move-in date within a year", code="bad_move_in")
        viewing = await _viewing_done(conn, listing_id, me, now)
        if terms["require_viewing"] and viewing is None:
            raise Conflict("view the home before you apply", code="viewing_first")
        missing = [k for k in terms["documents"] if k not in {d.kind for d in body.documents}]
        if missing:
            raise ValidationFailed("some documents are missing", code="documents_missing", details={"missing": missing})
        docs = await _check_documents(conn, me, body.documents)
        cap = await setting_int(conn, "rentals.max_open_applications", 5, lo=1, hi=50)
        if await db.fetch_val(conn, "SELECT count(*) FROM listing.rental_applications WHERE applicant_account_id = :me "
                                    "AND status IN ('submitted','shortlisted','approved')", {"me": me}) >= cap:
            raise Conflict("you have many open applications already", code="too_many_applications",
                           details={"max": cap})
        aid = None
        for _ in range(5):
            try:
                async with conn.begin_nested():
                    aid = await db.fetch_val(conn, """
                        INSERT INTO listing.rental_applications (code, listing_id, applicant_account_id,
                               host_account_id, viewing_id, move_in, term_months, occupants, pets, employment,
                               monthly_income, income_currency, message, documents)
                        VALUES (:code, :l, :me, :h, :v, :mi, :tm, :oc, :pets, :emp, :inc, :cur, :msg,
                                CAST(:docs AS jsonb))
                        RETURNING id""",
                        {"code": new_code("R"), "l": listing_id, "me": me, "h": listing["account_id"], "v": viewing,
                         "mi": body.move_in, "tm": body.term_months, "oc": body.occupants, "pets": body.pets,
                         "emp": (body.employment or "").strip() or None, "inc": body.monthly_income,
                         "cur": body.income_currency, "msg": (body.message or "").strip() or None,
                         "docs": db.jsonb(docs)})
                break
            except DBAPIError as exc:
                if _state(exc) != "23505":
                    raise
                if await db.fetch_val(conn, "SELECT 1 FROM listing.rental_applications WHERE listing_id = :l AND "
                                            "applicant_account_id = :me AND status IN ('submitted','shortlisted',"
                                            "'approved')", {"l": listing_id, "me": me}):
                    raise Conflict("you already applied for this home", code="application_exists") from None
        if aid is None:
            raise Conflict("try again", code="busy")
        await audit(conn, ctx, action="application.submit", target_type="rental_application", target_id=aid,
                    after={"listing": str(listing_id), "documents": len(docs)})
        await _notify_all(conn, _hosts(listing), "application_received", listing,
                          f"/account/rentals?application={aid}", email=True)
        return await _aout(conn, ctx, get_settings(), await _application(conn, aid), now=now)


async def _decide(ctx: RequestContext, application_id: uuid.UUID, *, to: str, reason: str | None = None,
                  lease: LeaseIn | None = None, now: datetime | None = None) -> dict[str, Any]:
    from vendii.config import get_settings

    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        app = await _application(conn, application_id, lock=True)
        side, listing = await _application_side(conn, ctx, app)
        status = app["status"]
        if to in ("shortlisted", "approved", "declined"):
            if side != "host":
                raise Forbidden("only the owner decides on an application")
            allowed = {"shortlisted": ("submitted",), "approved": ("submitted", "shortlisted", "approved"),
                       "declined": OPEN_APPLICATION}[to]
            if status not in allowed:
                raise Conflict("this application can't change that way now", code="not_open")
        elif to == "agreed":
            if side != "guest":
                raise Forbidden("only the applicant agrees to the lease")
            if status != "approved" or not app["lease"]:
                raise Conflict("there is no lease to agree to", code="not_open")
        elif to == "withdrawn":
            if side != "guest":
                raise Forbidden("only the applicant withdraws an application")
            if status not in OPEN_APPLICATION:
                raise Conflict("this application is closed", code="not_open")
        sets = ["status = :to"]
        p: dict[str, Any] = {"to": to, "id": application_id, "now": now}
        if to in ("approved", "declined", "shortlisted"):
            sets.append("decided_at = :now")
        if to == "declined":
            sets.append("decline_reason = :r")
            p["r"] = (reason or "").strip()[:500] or None
        if to == "approved":
            assert lease is not None
            today = _today(listing["timezone"], now)
            if lease.start_on < today:
                raise ValidationFailed("the lease can't start in the past", code="bad_start")
            sets.append("lease = CAST(:lease AS jsonb)")
            p["lease"] = db.jsonb({**lease.model_dump(mode="json"), "proposed_at": now.isoformat()})
        if to == "agreed":
            sets.append("agreed_at = :now")
        if to in ("declined", "withdrawn", "agreed"):
            sets.append("closed_at = :now")
        await db.execute(conn, f"UPDATE listing.rental_applications SET {', '.join(sets)} WHERE id = :id", p)
        await audit(conn, ctx, action=f"application.{to}", target_type="rental_application",
                    target_id=application_id, after={"from": status})
        link = f"/account/rentals?application={application_id}"
        kind = {"shortlisted": "application_shortlisted", "approved": "application_approved",
                "declined": "application_declined", "withdrawn": "application_withdrawn",
                "agreed": "lease_agreed"}[to]
        targets = _hosts(listing) if side == "guest" else [app["applicant_account_id"]]
        await _notify_all(conn, targets, kind, listing, link,
                          email=kind in ("application_approved", "application_declined", "lease_agreed"))
        if to == "agreed":
            # The home is let: the other applicants hear it at once rather than wait.
            rest = await db.fetch_all(conn, """
                UPDATE listing.rental_applications SET status = 'declined', closed_reason = 'let_to_other',
                       decided_at = :now, closed_at = :now
                 WHERE listing_id = :l AND id <> :id AND status IN ('submitted','shortlisted','approved')
                RETURNING id, applicant_account_id""", {"now": now, "l": app["listing_id"], "id": application_id})
            for r in rest:
                await _notify_all(conn, [r["applicant_account_id"]], "application_declined", listing,
                                  f"/account/rentals?application={r['id']}")
        return await _aout(conn, ctx, get_settings(), await _application(conn, application_id), now=now)


async def shortlist(ctx: RequestContext, application_id: uuid.UUID) -> dict[str, Any]:
    return await _decide(ctx, application_id, to="shortlisted")


async def decline_application(ctx: RequestContext, application_id: uuid.UUID, reason: str | None) -> dict[str, Any]:
    return await _decide(ctx, application_id, to="declined", reason=reason)


async def approve(ctx: RequestContext, application_id: uuid.UUID, lease: LeaseIn,
                  now: datetime | None = None) -> dict[str, Any]:
    return await _decide(ctx, application_id, to="approved", lease=lease, now=now)


async def agree(ctx: RequestContext, application_id: uuid.UUID) -> dict[str, Any]:
    return await _decide(ctx, application_id, to="agreed")


async def withdraw(ctx: RequestContext, application_id: uuid.UUID) -> dict[str, Any]:
    return await _decide(ctx, application_id, to="withdrawn")


async def _aout(conn: AsyncConnection, ctx: RequestContext, settings: Settings, app: dict[str, Any], *,
                now: datetime, documents: bool = True, side: Side | None = None,
                listing: dict[str, Any] | None = None) -> dict[str, Any]:
    from vendii.modules.listing.verification import _documents

    if side is None or listing is None:
        side, listing = await _application_side(conn, ctx, app)
    status = app["status"]
    docs: list[dict[str, Any]] = []
    if documents and app["documents_purged_at"] is None and app["documents"]:
        kinds = {d["asset_id"]: d["kind"] for d in app["documents"]}
        files = await _documents(conn, settings, [uuid.UUID(d["asset_id"]) for d in app["documents"]], ttl_s=900)
        docs = [{**f, "doc_kind": kinds.get(str(f["asset_id"]), "other")} for f in files]
    viewing = None
    if app["viewing_id"]:
        v = await db.fetch_one(conn, "SELECT lower(time_range) AS at, status, kind FROM scheduling.appointments "
                                     "WHERE id = :id", {"id": app["viewing_id"]})
        viewing = dict(v) if v else None
    return {
        "id": app["id"], "code": app["code"], "type": "application", "mode": "yearly", "status": status,
        "side": side, "move_in": app["move_in"], "term_months": app["term_months"], "occupants": app["occupants"],
        "pets": app["pets"], "employment": app["employment"],
        "income": ({"amount": app["monthly_income"], "currency": app["income_currency"]}
                   if app["monthly_income"] is not None else None),
        "message": app["message"], "documents": docs, "documents_count": len(app["documents"] or []),
        "documents_purged": app["documents_purged_at"] is not None, "viewing": viewing, "lease": app["lease"],
        "decline_reason": app["decline_reason"], "closed_reason": app["closed_reason"],
        "can_shortlist": side == "host" and status == "submitted",
        "can_approve": side == "host" and status in OPEN_APPLICATION,
        "can_decline": side == "host" and status in OPEN_APPLICATION,
        "can_agree": side == "guest" and status == "approved" and bool(app["lease"]),
        "can_withdraw": side == "guest" and status in OPEN_APPLICATION,
        "address": _address(listing) if status == "agreed" else None,
        "price": {"amount": listing["price_amount"], "currency": listing["price_currency"],
                  "period": listing["price_period"]},
        "listing": await _listing_out(conn, ctx, listing),
        "other": await _person(conn, app["host_account_id"] if side == "guest" else app["applicant_account_id"]),
        "created_at": app["created_at"], "decided_at": app["decided_at"], "agreed_at": app["agreed_at"],
    }


async def get_application(ctx: RequestContext, settings: Settings, application_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        return await _aout(conn, ctx, settings, await _application(conn, application_id), now=datetime.now(UTC))


# --- lists ------------------------------------------------------------------------------------------------------

async def mine(ctx: RequestContext, settings: Settings, *, role: Side, scope: Literal["open", "past"],
               listing_id: uuid.UUID | None = None, limit: int = 50, now: datetime | None = None) -> dict[str, Any]:
    me = ctx.actor.require_account()
    now = now or datetime.now(UTC)
    mine_listings = "SELECT id FROM listing.listings WHERE account_id = :me OR managed_by_account_id = :me"
    bwho = "b.guest_account_id = :me" if role == "guest" else f"b.listing_id IN ({mine_listings})"
    awho = "a.applicant_account_id = :me" if role == "guest" else f"a.listing_id IN ({mine_listings})"
    if scope == "open":
        bwhen = "(b.status = 'requested' OR (b.status = 'accepted' AND upper(b.stay) > current_date))"
        awhen = "a.status IN ('submitted','shortlisted','approved')"
        border, aorder = "lower(b.stay) ASC", "a.created_at DESC"
    else:
        bwhen = "NOT (b.status = 'requested' OR (b.status = 'accepted' AND upper(b.stay) > current_date))"
        awhen = "a.status NOT IN ('submitted','shortlisted','approved')"
        border, aorder = "lower(b.stay) DESC", "a.created_at DESC"
    p: dict[str, Any] = {"me": me, "lim": limit, "l": listing_id}
    one = " AND {t}.listing_id = :l" if listing_id else ""
    async with db.read_only() as conn:
        bids = await db.fetch_all(conn, f"SELECT b.id FROM listing.stay_bookings b WHERE {bwho} AND {bwhen}"
                                        f"{one.format(t='b')} ORDER BY {border} LIMIT :lim", p)
        aids = await db.fetch_all(conn, f"SELECT a.id FROM listing.rental_applications a WHERE {awho} AND {awhen}"
                                        f"{one.format(t='a')} ORDER BY {aorder} LIMIT :lim", p)
        bookings = []
        for r in bids:
            try:
                bookings.append(await _bout(conn, ctx, await _booking(conn, r["id"]), now=now))
            except NotFound:  # a home they no longer manage
                continue
        applications = []
        for r in aids:
            try:
                applications.append(await _aout(conn, ctx, settings, await _application(conn, r["id"]), now=now,
                                                documents=False))
            except NotFound:
                continue
    return {"bookings": bookings, "applications": applications}


# --- the periodic job -------------------------------------------------------------------------------------------

# "Today" where the home is: a stay starts and ends on the home's local calendar, not the server's.
LOCAL_TODAY = """(now() AT TIME ZONE coalesce((SELECT co.timezone FROM listing.listings x
                    JOIN geo.countries co ON co.code = x.country_code WHERE x.id = {t}.listing_id), 'Europe/Tirane'))::date"""
CLOSED_LISTING = "(l.deleted_at IS NOT NULL OR l.status IN ('sold','rented','archived','expired','rejected'))"


async def _delete_files(keys: list[str]) -> bool:
    """Remove stored files for good. False when storage could not be reached; the caller tries again later."""
    import asyncio

    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.media.service import s3

    if not keys:
        return True
    settings = get_settings()
    try:
        client = s3(settings)
        for key in keys:
            await asyncio.to_thread(client.delete_object, Bucket=settings.s3_bucket, Key=key)
    except Exception as exc:  # botocore errors; a missing object is not an error for delete_object
        log.warning("rental_documents_purge_failed", error=str(exc)[:200])
        return False
    return True


async def tick(conn: AsyncConnection) -> int:
    """Lapse unanswered requests, finish past stays, remind both sides the day before arrival, close requests on
    homes that are no longer for rent, and delete the documents of applications closed long enough ago."""
    n = 0
    lapsed = await db.fetch_all(conn, f"""
        UPDATE listing.stay_bookings b SET status = 'expired',
               closed_reason = CASE WHEN b.respond_by <= now() THEN 'no_answer' ELSE 'stay_started' END
         WHERE b.status = 'requested' AND (b.respond_by <= now() OR lower(b.stay) <= {LOCAL_TODAY.format(t='b')})
        RETURNING b.id, b.listing_id, b.guest_account_id""")
    closed = await db.fetch_all(conn, f"""
        UPDATE listing.stay_bookings b SET status = 'expired', closed_reason = 'listing_closed'
          FROM listing.listings l
         WHERE l.id = b.listing_id AND b.status = 'requested' AND {CLOSED_LISTING}
        RETURNING b.id, b.listing_id, b.guest_account_id""")
    for r in [*lapsed, *closed]:
        listing = await _listing_any(conn, r["listing_id"])
        await _notify_all(conn, [r["guest_account_id"]], "booking_expired", listing,
                          f"/account/rentals?booking={r['id']}")
    n += len(lapsed) + len(closed)
    done = await db.fetch_all(conn, f"""
        UPDATE listing.stay_bookings b SET status = 'completed'
         WHERE b.status = 'accepted' AND upper(b.stay) <= {LOCAL_TODAY.format(t='b')} RETURNING b.id""")
    n += len(done)
    due = await db.fetch_all(conn, f"""
        UPDATE listing.stay_bookings b SET reminder_sent_at = now()
         WHERE b.status = 'accepted' AND b.reminder_sent_at IS NULL
           AND lower(b.stay) = {LOCAL_TODAY.format(t='b')} + 1
        RETURNING b.id, b.listing_id, b.guest_account_id, lower(b.stay) AS s, upper(b.stay) AS e""")
    for r in due:
        listing = await _listing_any(conn, r["listing_id"])
        await _notify_all(conn, [r["guest_account_id"], *_hosts(listing)], "booking_reminder", listing,
                          f"/account/rentals?booking={r['id']}", email=True, extra={"dates": _dates(_d(r["s"]), _d(r["e"]))})
    n += len(due)
    gone = await db.fetch_all(conn, f"""
        UPDATE listing.rental_applications a SET status = 'declined', closed_reason = 'listing_closed',
               decided_at = now(), closed_at = now()
          FROM listing.listings l
         WHERE l.id = a.listing_id AND a.status IN ('submitted','shortlisted','approved') AND {CLOSED_LISTING}
        RETURNING a.id, a.listing_id, a.applicant_account_id""")
    for r in gone:
        listing = await _listing_any(conn, r["listing_id"])
        await _notify_all(conn, [r["applicant_account_id"]], "application_declined", listing,
                          f"/account/rentals?application={r['id']}")
    n += len(gone)
    days = await setting_int(conn, "rentals.document_retention_days", 30, lo=7, hi=365)
    stale = await db.fetch_all(conn, """
        SELECT id, documents FROM listing.rental_applications
         WHERE closed_at IS NOT NULL AND documents_purged_at IS NULL AND closed_at <= now() - make_interval(days => :d)
         ORDER BY closed_at LIMIT 100 FOR UPDATE SKIP LOCKED""", {"d": days})
    for r in stale:
        ids = [uuid.UUID(str(d["asset_id"])) for d in (r["documents"] or [])]
        keys: list[str] = []
        if ids:
            keys = [k for k in await db.fetch_all(conn, """
                SELECT storage_key AS k FROM media.assets WHERE id = ANY(:ids) AND purpose = 'deal_document'
                UNION ALL
                SELECT v.storage_key FROM media.variants v JOIN media.assets a ON a.id = v.asset_id
                 WHERE a.id = ANY(:ids) AND a.purpose = 'deal_document'""", {"ids": ids})
                    for k in [k["k"]] if k]
        if not await _delete_files(keys):
            break  # storage is down: the next run tries again
        if ids:
            await db.execute(conn, "UPDATE media.assets SET status = 'deleted' WHERE id = ANY(:ids) "
                                   "AND purpose = 'deal_document'", {"ids": ids})
        await db.execute(conn, "UPDATE listing.rental_applications SET documents_purged_at = now() WHERE id = :id",
                         {"id": r["id"]})
        n += 1
    return n
