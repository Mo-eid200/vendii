"""Mediation (real estate): VENDII staff stand between a buyer or tenant and the seller, landlord or broker.

The buyer or tenant asks for it from the listing page and sees the fee first. The fee is set by the admin per country,
for a sale or a long-term rental, optionally by price band: either a fixed amount, or a percentage of the price with an
optional floor and cap, and the rule says who pays it (buyer, seller, or half each). A percentage is shown on the asking
price; once staff record the price the two sides agreed, the fee is worked out again on that price while it is still due. The seller's side (the owner, or the broker who manages the listing) accepts or declines within a few
days. Once accepted, a VENDII mediator takes the case: the three sides talk in one conversation, share papers, and the
mediator moves the case through its steps (documents, terms, contract, handover) and closes it when the keys change
hands.

What VENDII does not do: it never holds, receives or sends the money for the property. The price is paid between the
two sides, the way they agree in the contract. The fee for the service is the only amount VENDII asks for; until the
card gateway is live, staff record it as paid or waived by hand, and a case can only be completed once that is done.

The shared papers stay private (purpose 'deal_document'): the three sides open them through short-lived links, each
look by staff is written to the audit log, and the files are deleted a set time after the case closes.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

import pydantic
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting, setting_int

Side = Literal["client", "listing", "staff"]
Stage = Literal["intake", "documents", "terms", "contract", "handover", "done"]
FeeStatus = Literal["due", "paid", "waived"]

KINDS = {"sale": "sale", "rent_long": "rent"}
OPEN = ("requested", "active")
CLOSED = ("completed", "declined", "cancelled", "expired")
STEPS: tuple[Stage, ...] = ("documents", "terms", "contract", "handover")
REQUESTABLE = ("active", "reserved", "under_offer")
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_DOCUMENTS = 30
DOC_URL_TTL_S = 900
MESSAGE_NOTIFY_WINDOW_S = 1800
PAGE = 200

LISTING_SQL = """
SELECT l.id, l.public_code, l.title, l.account_id, l.managed_by_account_id, l.status, l.sector_key, l.country_code,
       l.transaction_type, l.price_amount, l.price_currency, l.deleted_at, loc.name_i18n AS location_name,
       (SELECT v.storage_key FROM listing.listing_media lm JOIN media.variants v
           ON v.asset_id = lm.asset_id AND v.variant = 'thumb_320'
         WHERE lm.listing_id = l.id ORDER BY lm.is_cover DESC, lm.position LIMIT 1) AS cover_key
  FROM listing.listings l
  LEFT JOIN geo.locations loc ON loc.id = l.location_id
 WHERE l.id = :id
"""

CASE_SQL = """
SELECT c.*, ca.display_name AS client_name, ca.handle AS client_handle,
       oa.display_name AS owner_name, oa.handle AS owner_handle,
       ba.display_name AS broker_name, ba.handle AS broker_handle,
       (SELECT a.display_name FROM identity.accounts a WHERE a.user_id = c.assigned_to AND a.kind = 'individual'
         ORDER BY a.created_at LIMIT 1) AS mediator_name
  FROM listing.mediation_cases c
  JOIN identity.accounts ca ON ca.id = c.client_account_id
  JOIN identity.accounts oa ON oa.id = c.owner_account_id
  LEFT JOIN identity.accounts ba ON ba.id = c.broker_account_id
"""


# --- pure rules -------------------------------------------------------------------------------------------------

def kind_of(transaction_type: str | None) -> str | None:
    """Mediation is for buying a home or renting one by the year; short stays book on their own."""
    return KINDS.get(transaction_type or "")


def pick_rule(rules: list[dict[str, Any]], price: int | None) -> dict[str, Any] | None:
    """The fee rule whose band holds the price. With no price on the listing, only a rule without a band applies."""
    for r in rules:
        lo, hi = r["min_price"], r["max_price"]
        if price is None:
            if lo is None and hi is None:
                return r
            continue
        if (lo is None or price >= lo) and (hi is None or price < hi):
            return r
    return None


def fee_for(price: int | None, *, fixed: int | None, percent: Decimal | None, floor: int | None = None,
            cap: int | None = None) -> int | None:
    """The fee in minor units: the fixed amount, or the percentage of the price, rounded half up, then kept between
    the floor and the cap. A percentage of no price is unknown (None)."""
    if percent is None:
        return fixed
    if price is None:
        return None
    amount = int((Decimal(price) * Decimal(percent) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if floor is not None:
        amount = max(amount, floor)
    if cap is not None:
        amount = min(amount, cap)
    return amount


def next_steps(stage: str) -> list[str]:
    """Steps a mediator can move an open case to: any step but the one it is on (cases do go back a step)."""
    return [s for s in STEPS if s != stage]


def new_code() -> str:
    return "M" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(7))


# --- inputs -----------------------------------------------------------------------------------------------------

class RequestIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    message: str | None = pydantic.Field(default=None, max_length=2000)


class MessageIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    body: str = pydantic.Field(min_length=1, max_length=4000)


class DocumentIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    asset_id: uuid.UUID
    label: str = pydantic.Field(min_length=1, max_length=120)


class ReasonIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    reason: str | None = pydantic.Field(default=None, max_length=500)


class AssignIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    user_id: uuid.UUID | None = None      # None: the staff member who asks


class StageIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    stage: Literal["documents", "terms", "contract", "handover"]


class FeeIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    status: FeeStatus
    reference: str | None = pydantic.Field(default=None, max_length=120)


class AgreedIn(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")
    amount: int | None = pydantic.Field(default=None, ge=0, le=10**15)


# --- helpers ----------------------------------------------------------------------------------------------------

def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


async def _enabled(conn: AsyncConnection) -> bool:
    return str(await setting(conn, "mediation.enabled", True)).lower() not in {"false", "0", "no", "off"}


async def _listing(conn: AsyncConnection, listing_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, LISTING_SQL + (" FOR UPDATE OF l" if lock else ""), {"id": listing_id})
    if row is None or row["deleted_at"] is not None:
        raise NotFound("listing not found")
    return dict(row)


async def _listing_any(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any]:
    row = await db.fetch_one(conn, LISTING_SQL, {"id": listing_id})
    if row is None:
        raise NotFound("listing not found")
    return dict(row)


async def _is_listing_side(conn: AsyncConnection, ctx: RequestContext, owner: uuid.UUID, broker: uuid.UUID | None,
                           listing_id: uuid.UUID) -> bool:
    """The seller or landlord, the broker who manages the listing, or someone they gave viewing rights to."""
    from vendii.modules.listing import domain
    from vendii.modules.listing.service import _delegations

    if ctx.actor.account_id is None:
        return False
    return domain.acting_role(
        actor_account_id=ctx.actor.account_id, listing_account_id=owner, managed_by_account_id=broker,
        listing_id=listing_id, delegations=await _delegations(conn, owner, ctx.actor.account_id),
        permission="arrange_viewing") is not None


async def _rule(conn: AsyncConnection, listing: dict[str, Any]) -> dict[str, Any] | None:
    kind = kind_of(listing["transaction_type"])
    if kind is None or listing["sector_key"] != "real_estate" or not listing["country_code"]:
        return None
    currency = listing["price_currency"]
    rules = [dict(r) for r in await db.fetch_all(conn, """
        SELECT id, min_price, max_price, fee_kind, fee_amount, fee_percent, min_fee, max_fee, currency, paid_by, note
          FROM listing.mediation_fees
         WHERE is_active AND country_code = :c AND transaction = :k
           AND (CAST(:cur AS text) IS NULL OR currency = CAST(:cur AS char(3)))
         ORDER BY min_price NULLS FIRST""",
        {"c": listing["country_code"], "k": kind, "cur": currency})]
    if not rules:
        rules = await _worldwide_rules(conn, kind, currency)
    if currency is None:
        # No price on the listing: only a fee without a band can apply, in the country's own currency.
        rules = [r for r in rules if r["min_price"] is None and r["max_price"] is None][:1]
    rule = pick_rule(rules, listing["price_amount"])
    if rule is None:
        return None
    percent = rule["fee_percent"] if rule["fee_kind"] == "percent" else None
    rule["percent"] = percent
    rule["amount"] = fee_for(listing["price_amount"], fixed=rule["fee_amount"], percent=percent,
                             floor=rule["min_fee"], cap=rule["max_fee"])
    # A percentage needs a price to work on: a listing without one gets no mediation from that rule.
    return rule if rule["amount"] is not None else None


async def _worldwide_rules(conn: AsyncConnection, kind: str, currency: str | None) -> list[dict[str, Any]]:
    """The rules with no country, for a country that has none of its own for this kind of deal.

    Rules in the listing's currency apply as written. Otherwise a percentage rule without price bands still applies,
    as a plain percentage in the listing's currency: its minimum and maximum fee are amounts in another currency, so
    they are left out rather than converted.
    """
    rows = [dict(r) for r in await db.fetch_all(conn, """
        SELECT id, min_price, max_price, fee_kind, fee_amount, fee_percent, min_fee, max_fee, currency, paid_by, note
          FROM listing.mediation_fees
         WHERE is_active AND country_code IS NULL AND transaction = :k
         ORDER BY min_price NULLS FIRST""", {"k": kind})]
    same = [r for r in rows if currency is None or r["currency"] == currency]
    if same:
        return same
    return [{**r, "currency": currency, "min_fee": None, "max_fee": None} for r in rows
            if r["fee_kind"] == "percent" and r["min_price"] is None and r["max_price"] is None][:1]


def _percent(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _fee(rule: dict[str, Any]) -> dict[str, Any]:
    return {"amount": rule["amount"], "currency": rule["currency"], "paid_by": rule["paid_by"],
            "percent": _percent(rule["percent"]), "min": rule["min_fee"] if rule["percent"] is not None else None,
            "max": rule["max_fee"] if rule["percent"] is not None else None, "note": rule["note"]}


async def _case(conn: AsyncConnection, case_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    if lock:
        await db.execute(conn, "SELECT 1 FROM listing.mediation_cases WHERE id = :id FOR UPDATE", {"id": case_id})
    row = await db.fetch_one(conn, CASE_SQL + " WHERE c.id = :id", {"id": case_id})
    if row is None:
        raise NotFound("case not found")
    return dict(row)


async def _side_of(conn: AsyncConnection, ctx: RequestContext, case: dict[str, Any]) -> Side:
    if ctx.actor.account_id is not None and ctx.actor.account_id == case["client_account_id"]:
        return "client"
    if await _is_listing_side(conn, ctx, case["owner_account_id"], case["broker_account_id"], case["listing_id"]):
        from vendii.modules.listing.service import may_handle

        # In a business, the colleague who handles the home (or a manager) speaks for the listing side.
        if await may_handle(conn, ctx, case["listing_id"]):
            return "listing"
    raise NotFound("case not found")


def _parties(case: dict[str, Any], side: str) -> list[uuid.UUID]:
    out: list[uuid.UUID] = []
    if side == "client":
        out = [case["client_account_id"]]
    elif side == "listing":
        out = [case["owner_account_id"]]
        if case["broker_account_id"] and case["broker_account_id"] not in out:
            out.append(case["broker_account_id"])
    return out


async def _mediator_account(conn: AsyncConnection, case: dict[str, Any]) -> list[uuid.UUID]:
    if case["assigned_to"] is None:
        return []
    acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u AND kind = 'individual' "
                                   "ORDER BY created_at LIMIT 1", {"u": case["assigned_to"]})
    return [acc] if acc else []


async def _tell(conn: AsyncConnection, accounts: list[uuid.UUID], kind: str, case: dict[str, Any],
                listing: dict[str, Any], *, email: bool = False, staff: bool = False, dedupe_s: int = 0,
                extra: dict[str, Any] | None = None) -> None:
    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.notify.service import email_account, notify

    params = {"title": listing["title"], "code": case["code"], **(extra or {})}
    seen: set[uuid.UUID] = set()
    for acc in accounts:
        if acc in seen:
            continue
        seen.add(acc)
        link = f"/admin/mediation?case={case['id']}" if staff else f"/account/mediation/{case['id']}"
        await notify(conn, account_id=acc, kind=kind, title_key=f"notify.{kind}", params=params, link=link,
                     dedupe_window_s=dedupe_s)
        if not email:
            continue
        try:  # best effort: the notification is stored, a mail that can't go out never undoes the change
            async with conn.begin_nested():
                await email_account(conn, get_settings(), acc, kind, params, link)
        except Exception as exc:
            log.warning("mediation_email_failed", template=kind, error=str(exc)[:200])


async def _event(conn: AsyncConnection, case_id: uuid.UUID, event: str, params: dict[str, Any] | None = None,
                 *, user_id: uuid.UUID | None = None) -> None:
    await db.execute(conn, """
        INSERT INTO listing.mediation_messages (case_id, side, author_user_id, event, params)
        VALUES (:c, 'system', :u, :e, CAST(:p AS jsonb))""",
                     {"c": case_id, "u": user_id, "e": event, "p": db.jsonb(params or {})})
    await db.execute(conn, "UPDATE listing.mediation_cases SET last_message_at = now() WHERE id = :id", {"id": case_id})


async def _documents(conn: AsyncConnection, settings: Settings, case_id: uuid.UUID,
                     user_id: uuid.UUID | None) -> list[dict[str, Any]]:
    from vendii.modules.listing.verification import _documents as links

    rows = await db.fetch_all(conn, """
        SELECT d.id, d.asset_id, d.side, d.label, d.uploaded_by, d.created_at FROM listing.mediation_documents d
         WHERE d.case_id = :c AND d.removed_at IS NULL ORDER BY d.created_at, d.id""", {"c": case_id})
    files = {f["asset_id"]: f for f in await links(conn, settings, [r["asset_id"] for r in rows], ttl_s=DOC_URL_TTL_S)}
    out = []
    for r in rows:
        f = files.get(r["asset_id"])
        if f is None:
            continue
        out.append({"id": r["id"], "label": r["label"], "side": r["side"], "mine": r["uploaded_by"] == user_id,
                    "kind": f["kind"], "mime_type": f["mime_type"], "url": f["url"], "thumb": f["thumb"],
                    "created_at": r["created_at"]})
    return out


async def _messages(conn: AsyncConnection, case_id: uuid.UUID, user_id: uuid.UUID | None) -> list[dict[str, Any]]:
    rows = await db.fetch_all(conn, """
        SELECT m.id, m.side, m.author_user_id, m.body, m.event, m.params, m.created_at,
               (SELECT a.display_name FROM identity.accounts a WHERE a.user_id = m.author_user_id
                   AND a.kind = 'individual' ORDER BY a.created_at LIMIT 1) AS author_name
          FROM listing.mediation_messages m WHERE m.case_id = :c ORDER BY m.created_at, m.id""", {"c": case_id})
    return [{"id": r["id"], "side": r["side"], "mine": r["author_user_id"] is not None and r["author_user_id"] == user_id,
             "author": r["author_name"] if r["side"] != "system" else None, "body": r["body"], "event": r["event"],
             "params": r["params"] or {}, "created_at": r["created_at"]} for r in rows]


def _person(name: str | None, handle: str | None) -> dict[str, Any]:
    return {"name": name, "handle": handle}


def _summary(case: dict[str, Any], listing: dict[str, Any], side: str, locale: str = "en") -> dict[str, Any]:
    from vendii.modules.listing.rentals import _pick

    read = case["staff_read_at"] if side == "staff" else case[f"{side}_read_at"]
    open_ = case["status"] in OPEN
    return {
        "id": case["id"], "code": case["code"], "kind": case["kind"], "status": case["status"], "stage": case["stage"],
        "side": side,
        "listing": {"id": listing["id"], "code": listing["public_code"], "title": listing["title"],
                    "cover_key": listing["cover_key"], "area": _pick(listing["location_name"], locale)},
        "client": _person(case["client_name"], case["client_handle"]),
        "owner": _person(case["owner_name"], case["owner_handle"]),
        "broker": _person(case["broker_name"], case["broker_handle"]) if case["broker_account_id"] else None,
        "mediator": {"name": case["mediator_name"]} if case["assigned_to"] else None,
        "price": {"amount": case["price_amount"], "currency": case["price_currency"]},
        "agreed_amount": case["agreed_amount"],
        "fee": {"amount": case["fee_amount"], "currency": case["fee_currency"], "paid_by": case["fee_paid_by"],
                "percent": _percent(case["fee_percent"]), "min": case["fee_min"], "max": case["fee_max"],
                "status": case["fee_status"], "reference": case["fee_reference"] if side == "staff" else None},
        "message": case["message"], "respond_by": case["respond_by"], "accepted_at": case["accepted_at"],
        "closed_at": case["closed_at"], "closed_by": case["closed_by"], "close_reason": case["close_reason"],
        "created_at": case["created_at"], "last_message_at": case["last_message_at"],
        "unread": read is None or read < case["last_message_at"],
        "can": {
            "accept": side == "listing" and case["status"] == "requested",
            "decline": side == "listing" and case["status"] == "requested",
            "cancel": side in ("client", "listing") and open_,
            "message": open_,
            "upload": open_ and case["status"] == "active",
        },
    }


async def _full(conn: AsyncConnection, settings: Settings, ctx: RequestContext, case: dict[str, Any],
                side: str) -> dict[str, Any]:
    listing = await _listing_any(conn, case["listing_id"])
    out = _summary(case, listing, side, ctx.actor.locale)
    out["messages"] = await _messages(conn, case["id"], ctx.actor.user_id)
    out["documents"] = await _documents(conn, settings, case["id"], ctx.actor.user_id)
    if side == "staff":
        out["steps"] = next_steps(case["stage"]) if case["status"] == "active" else []
    return out


# --- the listing page -------------------------------------------------------------------------------------------

async def quote(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    """What the listing page shows: whether mediation is offered here, what it costs, and the asker's open case."""
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        kind = kind_of(listing["transaction_type"])
        rule = await _rule(conn, listing) if await _enabled(conn) else None
        listing_side = await _is_listing_side(conn, ctx, listing["account_id"], listing["managed_by_account_id"],
                                              listing_id)
        mine = None
        if ctx.actor.account_id is not None and not listing_side:
            mine = await db.fetch_one(conn, """
                SELECT id, code, status, stage FROM listing.mediation_cases
                 WHERE listing_id = :l AND client_account_id = :a AND status IN ('requested','active')""",
                                      {"l": listing_id, "a": ctx.actor.account_id})
        days = await setting_int(conn, "mediation.response_days", 3, lo=1, hi=14)
    available = rule is not None and listing["status"] in REQUESTABLE
    return {"available": available, "kind": kind, "fee": _fee(rule) if rule else None, "response_days": days,
            "is_listing_side": listing_side, "mine": dict(mine) if mine else None}


async def request(ctx: RequestContext, listing_id: uuid.UUID, body: RequestIn,
                  now: datetime | None = None) -> dict[str, Any]:
    me = ctx.actor.require_account()
    now = now or datetime.now(UTC)
    message = _clean(body.message)
    async with db.transaction(ctx) as conn:
        if not await _enabled(conn):
            raise NotAvailable("mediation is not offered right now", code="mediation_off")
        listing = await _listing(conn, listing_id, lock=True)
        kind = kind_of(listing["transaction_type"])
        if listing["sector_key"] != "real_estate" or kind is None:
            raise NotAvailable("mediation is for homes for sale or long-term rent", code="not_mediated")
        if listing["status"] not in REQUESTABLE:
            raise NotAvailable("this listing is not available", code="listing_closed")
        if await _is_listing_side(conn, ctx, listing["account_id"], listing["managed_by_account_id"], listing_id):
            raise Forbidden("this is your own listing", code="own_listing")
        rule = await _rule(conn, listing)
        if rule is None:
            raise NotAvailable("mediation has no fee set for this listing", code="no_fee")
        cap = await setting_int(conn, "mediation.max_open_cases", 3, lo=1, hi=20)
        if await db.fetch_val(conn, "SELECT count(*) FROM listing.mediation_cases WHERE client_account_id = :a "
                                    "AND status IN ('requested','active')", {"a": me}) >= cap:
            raise Conflict("you have many open cases already", code="too_many_cases", details={"max": cap})
        days = await setting_int(conn, "mediation.response_days", 3, lo=1, hi=14)
        cid = None
        for _ in range(5):
            try:
                async with conn.begin_nested():
                    cid = await db.fetch_val(conn, """
                        INSERT INTO listing.mediation_cases (code, listing_id, kind, client_account_id, client_user_id,
                            owner_account_id, broker_account_id, price_amount, price_currency, fee_rule_id, fee_amount,
                            fee_percent, fee_min, fee_max, fee_currency, fee_paid_by, message, respond_by,
                            client_read_at, last_message_at)
                        VALUES (:code, :l, :k, :a, :u, :o, :b, :pa, :pc, :r, :fa, :fpct, :fmin, :fmax, :fc, :fp, :m,
                                :rb, :now, :now)
                        RETURNING id""",
                        {"code": new_code(), "l": listing_id, "k": kind, "a": me, "u": ctx.actor.user_id,
                         "o": listing["account_id"], "b": listing["managed_by_account_id"],
                         "pa": listing["price_amount"], "pc": listing["price_currency"], "r": rule["id"],
                         "fa": rule["amount"], "fpct": rule["percent"],
                         "fmin": rule["min_fee"] if rule["percent"] is not None else None,
                         "fmax": rule["max_fee"] if rule["percent"] is not None else None,
                         "fc": rule["currency"], "fp": rule["paid_by"], "m": message,
                         "rb": now + timedelta(days=days), "now": now})
                break
            except DBAPIError as exc:
                if _sqlstate(exc) != "23505":
                    raise
                if await db.fetch_val(conn, "SELECT 1 FROM listing.mediation_cases WHERE listing_id = :l "
                                            "AND client_account_id = :a AND status IN ('requested','active')",
                                      {"l": listing_id, "a": me}):
                    raise Conflict("you already asked for mediation on this home", code="case_exists") from None
        if cid is None:
            raise Conflict("try again", code="busy")
        await _event(conn, cid, "requested")
        if message:
            await db.execute(conn, "INSERT INTO listing.mediation_messages (case_id, side, author_user_id, body) "
                                   "VALUES (:c, 'client', :u, :b)", {"c": cid, "u": ctx.actor.user_id, "b": message})
        await audit(conn, ctx, action="mediation.request", target_type="mediation_case", target_id=cid,
                    after={"listing": str(listing_id), "fee": rule["amount"], "currency": rule["currency"],
                           "percent": _percent(rule["percent"])})
        case = await _case(conn, cid)
        await _tell(conn, _parties(case, "listing"), "mediation_requested", case, listing, email=True)
        return _summary(case, listing, "client", ctx.actor.locale)


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = getattr(exc, "orig", None)
    return (getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
            or getattr(getattr(orig, "__cause__", None), "sqlstate", None))


# --- the two sides ----------------------------------------------------------------------------------------------

async def mine(ctx: RequestContext, scope: Literal["open", "past"], limit: int = 50) -> list[dict[str, Any]]:
    """Cases I asked for, and cases on homes I sell, let or manage."""
    me = ctx.actor.require_account()
    statuses = list(OPEN) if scope == "open" else list(CLOSED)
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, CASE_SQL + """
             WHERE (c.client_account_id = :a OR c.owner_account_id = :a OR c.broker_account_id = :a)
               AND c.status = ANY(CAST(:st AS text[]))
             ORDER BY c.last_message_at DESC, c.id DESC LIMIT :lim""", {"a": me, "st": statuses, "lim": limit})
        out = []
        from vendii.modules.listing.service import may_handle

        for r in rows:
            case = dict(r)
            side = "client" if case["client_account_id"] == me else "listing"
            if side == "listing" and not await may_handle(conn, ctx, case["listing_id"]):
                continue
            out.append(_summary(case, await _listing_any(conn, case["listing_id"]), side, ctx.actor.locale))
    return out


async def get(settings: Settings, ctx: RequestContext, case_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id)
        side = await _side_of(conn, ctx, case)
        await db.execute(conn, f"UPDATE listing.mediation_cases SET {side}_read_at = now() WHERE id = :id",
                         {"id": case_id})
        case[f"{side}_read_at"] = datetime.now(UTC)
        return await _full(conn, settings, ctx, case, side)


async def accept(settings: Settings, ctx: RequestContext, case_id: uuid.UUID,
                 now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id, lock=True)
        if await _side_of(conn, ctx, case) != "listing":
            raise Forbidden("only the seller's side answers a request", code="not_yours")
        if case["status"] != "requested":
            raise Conflict("this request was already answered", code="not_open")
        if case["respond_by"] <= now:
            raise Conflict("the time to answer has passed", code="lapsed")
        listing = await _listing_any(conn, case["listing_id"])
        await db.execute(conn, "UPDATE listing.mediation_cases SET status = 'active', stage = 'documents', "
                               "accepted_at = :now WHERE id = :id", {"now": now, "id": case_id})
        await _event(conn, case_id, "accepted", user_id=ctx.actor.user_id)
        await audit(conn, ctx, action="mediation.accept", target_type="mediation_case", target_id=case_id)
        case = await _case(conn, case_id)
        await _tell(conn, _parties(case, "client"), "mediation_accepted", case, listing, email=True)
        return await _full(conn, settings, ctx, case, "listing")


async def decline(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, reason: str | None) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id, lock=True)
        if await _side_of(conn, ctx, case) != "listing":
            raise Forbidden("only the seller's side answers a request", code="not_yours")
        if case["status"] != "requested":
            raise Conflict("this request was already answered", code="not_open")
        listing = await _listing_any(conn, case["listing_id"])
        await _close(conn, case_id, "declined", "listing", _clean(reason))
        await audit(conn, ctx, action="mediation.decline", target_type="mediation_case", target_id=case_id)
        case = await _case(conn, case_id)
        await _tell(conn, _parties(case, "client"), "mediation_declined", case, listing, email=True)
        return await _full(conn, settings, ctx, case, "listing")


async def cancel(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, reason: str | None) -> dict[str, Any]:
    reason = _clean(reason)
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id, lock=True)
        side = await _side_of(conn, ctx, case)
        if case["status"] not in OPEN:
            raise Conflict("this case is closed", code="not_open")
        if case["status"] == "active" and not reason:
            # Once a mediator is working on it, the other side and VENDII need to know why it stops.
            raise ValidationFailed("say why the case stops", code="reason_needed",
                                   details={"fields": [{"field": "reason", "code": "required"}]})
        listing = await _listing_any(conn, case["listing_id"])
        await _close(conn, case_id, "cancelled", side, reason)
        await audit(conn, ctx, action="mediation.cancel", target_type="mediation_case", target_id=case_id,
                    after={"side": side})
        case = await _case(conn, case_id)
        other = "listing" if side == "client" else "client"
        await _tell(conn, _parties(case, other), "mediation_cancelled", case, listing, email=True)
        await _tell(conn, await _mediator_account(conn, case), "mediation_cancelled", case, listing, staff=True)
        return await _full(conn, settings, ctx, case, side)


async def _close(conn: AsyncConnection, case_id: uuid.UUID, status: str, by: str, reason: str | None) -> None:
    await db.execute(conn, """
        UPDATE listing.mediation_cases SET status = :s, closed_at = now(), closed_by = :by, close_reason = :r
         WHERE id = :id""", {"s": status, "by": by, "r": reason, "id": case_id})
    await _event(conn, case_id, status, {"by": by})


async def message(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: MessageIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id, lock=True)
        side = await _side_of(conn, ctx, case)
        return await _post(conn, settings, ctx, case, side, body.body)


async def _post(conn: AsyncConnection, settings: Settings, ctx: RequestContext, case: dict[str, Any], side: str,
                text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        raise ValidationFailed("write a message", code="empty")
    if case["status"] not in OPEN:
        raise Conflict("this case is closed", code="not_open")
    await db.execute(conn, "INSERT INTO listing.mediation_messages (case_id, side, author_user_id, body) "
                           "VALUES (:c, :s, :u, :b)", {"c": case["id"], "s": side, "u": ctx.actor.user_id, "b": text})
    await db.execute(conn, f"UPDATE listing.mediation_cases SET last_message_at = now(), {side}_read_at = now() "
                           "WHERE id = :id", {"id": case["id"]})
    listing = await _listing_any(conn, case["listing_id"])
    for other in ("client", "listing"):
        if other != side:
            await _tell(conn, _parties(case, other), "mediation_message", case, listing,
                        dedupe_s=MESSAGE_NOTIFY_WINDOW_S)
    if side != "staff":
        await _tell(conn, await _mediator_account(conn, case), "mediation_message", case, listing, staff=True,
                    dedupe_s=MESSAGE_NOTIFY_WINDOW_S)
    case = await _case(conn, case["id"])
    return await _full(conn, settings, ctx, case, side)


async def add_document(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: DocumentIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id, lock=True)
        side = await _side_of(conn, ctx, case)
        return await _add_document(conn, settings, ctx, case, side, body)


async def _add_document(conn: AsyncConnection, settings: Settings, ctx: RequestContext, case: dict[str, Any],
                        side: str, body: DocumentIn) -> dict[str, Any]:
    if case["status"] != "active":
        raise Conflict("papers are shared once the case is under way", code="not_active")
    if await db.fetch_val(conn, "SELECT count(*) FROM listing.mediation_documents WHERE case_id = :c "
                                "AND removed_at IS NULL", {"c": case["id"]}) >= MAX_DOCUMENTS:
        raise Conflict(f"up to {MAX_DOCUMENTS} files per case", code="too_many_files", details={"max": MAX_DOCUMENTS})
    ok = await db.fetch_val(conn, """
        SELECT 1 FROM media.assets WHERE id = :id AND purpose = 'deal_document' AND kind IN ('image','document')
           AND status IN ('processing','ready') AND owner_account_id = :a""",
                            {"id": body.asset_id, "a": ctx.actor.account_id})
    if not ok:
        raise ValidationFailed("the file is missing, not yours, or not uploaded", code="bad_media",
                               details={"fields": [{"field": "asset_id", "code": "bad_media"}]})
    label = body.label.strip()
    try:
        async with conn.begin_nested():
            await db.execute(conn, """
                INSERT INTO listing.mediation_documents (case_id, asset_id, side, uploaded_by, label)
                VALUES (:c, :a, :s, :u, :l)""",
                             {"c": case["id"], "a": body.asset_id, "s": side, "u": ctx.actor.user_id, "l": label})
    except DBAPIError as exc:
        if _sqlstate(exc) != "23505":
            raise
        raise Conflict("this file is already shared", code="already_shared") from None
    await _event(conn, case["id"], "document", {"label": label, "side": side}, user_id=ctx.actor.user_id)
    await audit(conn, ctx, action="mediation.document.add", target_type="mediation_case", target_id=case["id"],
                after={"side": side})
    case = await _case(conn, case["id"])
    return await _full(conn, settings, ctx, case, side)


async def remove_document(settings: Settings, ctx: RequestContext, case_id: uuid.UUID,
                          document_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        case = await _case(conn, case_id, lock=True)
        side = await _side_of(conn, ctx, case)
        return await _remove_document(conn, settings, ctx, case, side, document_id)


async def _remove_document(conn: AsyncConnection, settings: Settings, ctx: RequestContext, case: dict[str, Any],
                           side: str, document_id: uuid.UUID) -> dict[str, Any]:
    if case["status"] not in OPEN:
        raise Conflict("this case is closed", code="not_open")
    label = await db.fetch_val(conn, """
        UPDATE listing.mediation_documents SET removed_at = now()
         WHERE id = :id AND case_id = :c AND removed_at IS NULL AND uploaded_by = :u RETURNING label""",
                               {"id": document_id, "c": case["id"], "u": ctx.actor.user_id})
    if label is None:
        raise NotFound("only the person who shared a file can take it back", code="not_yours")
    await _event(conn, case["id"], "document_removed", {"label": label, "side": side}, user_id=ctx.actor.user_id)
    case = await _case(conn, case["id"])
    return await _full(conn, settings, ctx, case, side)


# --- the mediator's desk ----------------------------------------------------------------------------------------

def _require(ctx: RequestContext, perm: str) -> None:
    if not ctx.actor.has_staff(perm):
        raise Forbidden("you do not have access to this section", code="staff_permission", details={"permission": perm})


def _scope(ctx: RequestContext) -> list[str] | None:
    return sorted(ctx.actor.staff_countries) if ctx.actor.staff_countries is not None else None


def _in_scope(ctx: RequestContext, country: str | None) -> None:
    scope = ctx.actor.staff_countries
    if scope is not None and (country is None or str(country).strip() not in scope):
        raise Forbidden("this case is outside your countries", code="out_of_scope")


async def _desk_case(conn: AsyncConnection, ctx: RequestContext, case_id: uuid.UUID,
                     *, lock: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
    case = await _case(conn, case_id, lock=lock)
    listing = await _listing_any(conn, case["listing_id"])
    _in_scope(ctx, listing["country_code"])
    return case, listing


async def desk(ctx: RequestContext, *, status: Literal["requested", "active", "closed", "all"], who: Literal[
        "all", "mine", "unassigned"], q: str | None, limit: int = 100) -> dict[str, Any]:
    _require(ctx, "mediation.read")
    statuses = {"requested": ["requested"], "active": ["active"], "closed": list(CLOSED),
                "all": [*OPEN, *CLOSED]}[status]
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, CASE_SQL + """
              JOIN listing.listings l ON l.id = c.listing_id
             WHERE c.status = ANY(CAST(:st AS text[]))
               AND (CAST(:scope AS text[]) IS NULL OR l.country_code::text = ANY(CAST(:scope AS text[])))
               AND (CAST(:who AS text) = 'all' OR (CAST(:who AS text) = 'mine' AND c.assigned_to = :me)
                    OR (CAST(:who AS text) = 'unassigned' AND c.assigned_to IS NULL))
               AND (CAST(:q AS text) IS NULL OR c.code = upper(CAST(:q AS text))
                    OR l.public_code = upper(CAST(:q AS text)) OR l.title ILIKE '%' || CAST(:q AS text) || '%')
             ORDER BY (c.staff_read_at IS NULL OR c.staff_read_at < c.last_message_at) DESC,
                      c.last_message_at DESC, c.id DESC
             LIMIT :lim""",
            {"st": statuses, "scope": _scope(ctx), "who": who, "me": ctx.actor.user_id,
             "q": (q or "").strip() or None, "lim": min(limit, PAGE)})
        cases = [_summary(dict(r), await _listing_any(conn, r["listing_id"]), "staff", ctx.actor.locale)
                 for r in rows]
        counts = await db.fetch_one(conn, """
            SELECT count(*) FILTER (WHERE c.status = 'requested') AS requested,
                   count(*) FILTER (WHERE c.status = 'active') AS active,
                   count(*) FILTER (WHERE c.status IN ('requested','active') AND c.assigned_to IS NULL) AS unassigned,
                   count(*) FILTER (WHERE c.status IN ('requested','active') AND c.assigned_to = :me) AS mine,
                   count(*) FILTER (WHERE c.status = 'active' AND c.fee_status = 'due') AS fee_due
              FROM listing.mediation_cases c JOIN listing.listings l ON l.id = c.listing_id
             WHERE (CAST(:scope AS text[]) IS NULL OR l.country_code::text = ANY(CAST(:scope AS text[])))""",
                                   {"me": ctx.actor.user_id, "scope": _scope(ctx)})
    return {"cases": cases, "counts": dict(counts) if counts else {}}


async def desk_get(settings: Settings, ctx: RequestContext, case_id: uuid.UUID) -> dict[str, Any]:
    _require(ctx, "mediation.read")
    async with db.transaction(ctx) as conn:
        case, _listing_row = await _desk_case(conn, ctx, case_id)
        await db.execute(conn, "UPDATE listing.mediation_cases SET staff_read_at = now() WHERE id = :id", {"id": case_id})
        case["staff_read_at"] = datetime.now(UTC)
        out = await _full(conn, settings, ctx, case, "staff")
        if out["documents"]:
            # Every look at people's private papers leaves a trace.
            await audit(conn, ctx, action="mediation.view_documents", target_type="mediation_case",
                        target_id=case_id, after={"files": len(out["documents"])})
        out["staff"] = await _mediators(conn, ctx)
    return out


async def _mediators(conn: AsyncConnection, ctx: RequestContext) -> list[dict[str, Any]]:
    """Staff who can take a case: their role gives mediation.write (or everything)."""
    rows = await db.fetch_all(conn, """
        SELECT DISTINCT m.user_id,
               (SELECT a.display_name FROM identity.accounts a WHERE a.user_id = m.user_id AND a.kind = 'individual'
                 ORDER BY a.created_at LIMIT 1) AS name
          FROM admin.staff_members m JOIN admin.staff_roles r ON r.key = m.role_key
         WHERE r.permissions && ARRAY['mediation.write','mediation.*','*']::text[]
         ORDER BY 2 NULLS LAST""")
    return [{"user_id": r["user_id"], "name": r["name"], "me": r["user_id"] == ctx.actor.user_id} for r in rows]


async def assign(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: AssignIn) -> dict[str, Any]:
    from vendii.core.staff import load_staff

    _require(ctx, "mediation.write")
    target = body.user_id or ctx.actor.user_id
    async with db.transaction(ctx) as conn:
        case, listing = await _desk_case(conn, ctx, case_id, lock=True)
        if case["status"] not in OPEN:
            raise Conflict("this case is closed", code="not_open")
        grant = await load_staff(conn, target)  # type: ignore[arg-type]
        perms = grant.permissions if grant else frozenset()
        if not ({"*", "mediation.*", "mediation.write"} & perms):
            raise ValidationFailed("that person can't take mediation cases", code="not_mediator")
        if grant and grant.countries is not None and str(listing["country_code"]).strip() not in grant.countries:
            raise ValidationFailed("that person doesn't cover this country", code="out_of_scope")
        await db.execute(conn, "UPDATE listing.mediation_cases SET assigned_to = :u WHERE id = :id",
                         {"u": target, "id": case_id})
        await _event(conn, case_id, "assigned", user_id=target)
        await audit(conn, ctx, action="mediation.assign", target_type="mediation_case", target_id=case_id,
                    after={"user": str(target)})
        case = await _case(conn, case_id)
        if target != ctx.actor.user_id:
            await _tell(conn, await _mediator_account(conn, case), "mediation_assigned", case, listing, staff=True)
        return await _full(conn, settings, ctx, case, "staff")


async def set_stage(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: StageIn) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    async with db.transaction(ctx) as conn:
        case, listing = await _desk_case(conn, ctx, case_id, lock=True)
        if case["status"] != "active":
            raise Conflict("only a case under way moves between steps", code="not_active")
        if case["stage"] == body.stage:
            return await _full(conn, settings, ctx, case, "staff")
        await db.execute(conn, "UPDATE listing.mediation_cases SET stage = :s WHERE id = :id",
                         {"s": body.stage, "id": case_id})
        await _event(conn, case_id, "stage", {"from": case["stage"], "to": body.stage}, user_id=ctx.actor.user_id)
        await audit(conn, ctx, action="mediation.stage", target_type="mediation_case", target_id=case_id,
                    after={"from": case["stage"], "to": body.stage})
        case = await _case(conn, case_id)
        await _tell(conn, [*_parties(case, "client"), *_parties(case, "listing")], "mediation_stage", case, listing)
        return await _full(conn, settings, ctx, case, "staff")


async def set_fee(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: FeeIn) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    ref = _clean(body.reference)
    if body.status in ("paid", "waived") and not ref:
        # A receipt number for a payment, a reason for a waiver: someone will ask later.
        raise ValidationFailed("add a receipt number or a reason", code="reference_needed",
                               details={"fields": [{"field": "reference", "code": "required"}]})
    async with db.transaction(ctx) as conn:
        case, _ = await _desk_case(conn, ctx, case_id, lock=True)
        if case["status"] not in OPEN:
            raise Conflict("this case is closed", code="not_open")
        await db.execute(conn, "UPDATE listing.mediation_cases SET fee_status = :s, fee_reference = :r WHERE id = :id",
                         {"s": body.status, "r": ref, "id": case_id})
        await _event(conn, case_id, f"fee_{body.status}", user_id=ctx.actor.user_id)
        await audit(conn, ctx, action="mediation.fee", target_type="mediation_case", target_id=case_id,
                    after={"status": body.status, "reference": ref})
        case = await _case(conn, case_id)
        return await _full(conn, settings, ctx, case, "staff")


async def set_agreed(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: AgreedIn) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    async with db.transaction(ctx) as conn:
        case, _ = await _desk_case(conn, ctx, case_id, lock=True)
        if case["status"] != "active":
            raise Conflict("only a case under way takes an agreed price", code="not_active")
        # A percentage fee still due follows the agreed price (or the asking price again when it is cleared).
        fee = case["fee_amount"]
        if case["fee_percent"] is not None and case["fee_status"] == "due":
            base = body.amount if body.amount is not None else case["price_amount"]
            fee = fee_for(base, fixed=None, percent=case["fee_percent"], floor=case["fee_min"],
                          cap=case["fee_max"])
            if fee is None:
                fee = case["fee_amount"]
        await db.execute(conn, "UPDATE listing.mediation_cases SET agreed_amount = :a, fee_amount = :f WHERE id = :id",
                         {"a": body.amount, "f": fee, "id": case_id})
        await _event(conn, case_id, "agreed", {"amount": body.amount, "currency": case["price_currency"]},
                     user_id=ctx.actor.user_id)
        if fee != case["fee_amount"]:
            await _event(conn, case_id, "fee_changed", {"amount": fee, "currency": case["fee_currency"],
                                                        "percent": _percent(case["fee_percent"])},
                         user_id=ctx.actor.user_id)
        await audit(conn, ctx, action="mediation.agreed", target_type="mediation_case", target_id=case_id,
                    after={"amount": body.amount, "fee": fee} if fee != case["fee_amount"] else {"amount": body.amount})
        case = await _case(conn, case_id)
        return await _full(conn, settings, ctx, case, "staff")


async def complete(settings: Settings, ctx: RequestContext, case_id: uuid.UUID) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    async with db.transaction(ctx) as conn:
        case, listing = await _desk_case(conn, ctx, case_id, lock=True)
        if case["status"] != "active":
            raise Conflict("only a case under way can be completed", code="not_active")
        if case["fee_status"] == "due":
            raise Conflict("record the fee as paid or waived first", code="fee_due")
        await db.execute(conn, "UPDATE listing.mediation_cases SET status = 'completed', stage = 'done', "
                               "closed_at = now(), closed_by = 'staff' WHERE id = :id", {"id": case_id})
        await _event(conn, case_id, "completed", user_id=ctx.actor.user_id)
        await audit(conn, ctx, action="mediation.complete", target_type="mediation_case", target_id=case_id)
        case = await _case(conn, case_id)
        await _tell(conn, [*_parties(case, "client"), *_parties(case, "listing")], "mediation_completed", case,
                    listing, email=True)
        return await _full(conn, settings, ctx, case, "staff")


async def close(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, reason: str | None) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    reason = _clean(reason)
    if not reason:
        raise ValidationFailed("say why the case closes", code="reason_needed",
                               details={"fields": [{"field": "reason", "code": "required"}]})
    async with db.transaction(ctx) as conn:
        case, listing = await _desk_case(conn, ctx, case_id, lock=True)
        if case["status"] not in OPEN:
            raise Conflict("this case is closed", code="not_open")
        await _close(conn, case_id, "cancelled", "staff", reason)
        await audit(conn, ctx, action="mediation.close", target_type="mediation_case", target_id=case_id)
        case = await _case(conn, case_id)
        await _tell(conn, [*_parties(case, "client"), *_parties(case, "listing")], "mediation_cancelled", case,
                    listing, email=True)
        return await _full(conn, settings, ctx, case, "staff")


async def desk_message(settings: Settings, ctx: RequestContext, case_id: uuid.UUID, body: MessageIn) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    async with db.transaction(ctx) as conn:
        case, _ = await _desk_case(conn, ctx, case_id, lock=True)
        return await _post(conn, settings, ctx, case, "staff", body.body)


async def desk_add_document(settings: Settings, ctx: RequestContext, case_id: uuid.UUID,
                            body: DocumentIn) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    async with db.transaction(ctx) as conn:
        case, _ = await _desk_case(conn, ctx, case_id, lock=True)
        return await _add_document(conn, settings, ctx, case, "staff", body)


async def desk_remove_document(settings: Settings, ctx: RequestContext, case_id: uuid.UUID,
                               document_id: uuid.UUID) -> dict[str, Any]:
    _require(ctx, "mediation.write")
    async with db.transaction(ctx) as conn:
        case, _ = await _desk_case(conn, ctx, case_id, lock=True)
        return await _remove_document(conn, settings, ctx, case, "staff", document_id)


# --- the periodic job -------------------------------------------------------------------------------------------

async def tick(conn: AsyncConnection) -> int:
    """Lapse requests the seller's side never answered, and delete the shared papers of cases closed long enough."""
    from vendii.modules.listing.rentals import _delete_files

    n = 0
    lapsed = await db.fetch_all(conn, """
        UPDATE listing.mediation_cases SET status = 'expired', closed_at = now(), closed_by = 'system'
         WHERE status = 'requested' AND respond_by <= now()
        RETURNING id, listing_id""")
    for r in lapsed:
        await _event(conn, r["id"], "expired")
        case = await _case(conn, r["id"])
        listing = await _listing_any(conn, r["listing_id"])
        await _tell(conn, _parties(case, "client"), "mediation_expired", case, listing)
    n += len(lapsed)
    days = await setting_int(conn, "mediation.document_retention_days", 365, lo=30, hi=3650)
    stale = await db.fetch_all(conn, """
        SELECT id FROM listing.mediation_cases
         WHERE closed_at IS NOT NULL AND documents_purged_at IS NULL AND closed_at <= now() - make_interval(days => :d)
         ORDER BY closed_at LIMIT 100 FOR UPDATE SKIP LOCKED""", {"d": days})
    for r in stale:
        ids = [d["asset_id"] for d in await db.fetch_all(
            conn, "SELECT asset_id FROM listing.mediation_documents WHERE case_id = :c", {"c": r["id"]})]
        keys: list[str] = []
        if ids:
            keys = [k["k"] for k in await db.fetch_all(conn, """
                SELECT storage_key AS k FROM media.assets WHERE id = ANY(:ids) AND purpose = 'deal_document'
                UNION ALL
                SELECT v.storage_key FROM media.variants v JOIN media.assets a ON a.id = v.asset_id
                 WHERE a.id = ANY(:ids) AND a.purpose = 'deal_document'""", {"ids": ids}) if k["k"]]
        if not await _delete_files(keys):
            break  # storage is down: the next run tries again
        if ids:
            await db.execute(conn, "UPDATE media.assets SET status = 'deleted' WHERE id = ANY(:ids) "
                                   "AND purpose = 'deal_document'", {"ids": ids})
            await db.execute(conn, "UPDATE listing.mediation_documents SET removed_at = coalesce(removed_at, now()) "
                                   "WHERE case_id = :c", {"c": r["id"]})
        await db.execute(conn, "UPDATE listing.mediation_cases SET documents_purged_at = now() WHERE id = :id",
                         {"id": r["id"]})
        n += 1
    return n
