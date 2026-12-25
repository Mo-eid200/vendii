"""The bookings ledger: one row per booking that moves money, kept in step with the booking.

Every booking module calls `sync_*` after it changes a booking's status or money (book, pay, cancel, return,
completion). The row says what the customer paid, the gateway's fee, VENDII's fee on top of it, and what the
merchant gets (card) or owes (cash), with the date the payout or the fee falls due. Merchants read it on their
Payments page; staff record payouts and fees received. Nothing here moves money by itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pydantic
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int
from vendii.modules.payouts import rules

HELD = ("held", "pending")
OPEN = ("held", "pending", "due", "owed")
FINAL = ("paid", "settled")
RENTAL_OVER = ("completed",)
RENTAL_LIVE = ("confirmed", "active", "returned", "disputed")


async def _fees(conn: AsyncConnection) -> tuple[int, int, int]:
    bps = await setting_int(conn, "payments.gateway_fee_bps", 290, lo=0, hi=2000)
    fixed = await setting_int(conn, "payments.gateway_fee_fixed", 30, lo=0, hi=100_000)
    days = await setting_int(conn, "payments.payout_business_days", 10, lo=1, hi=30)
    return bps, fixed, days


def _local_day(now: datetime, tz: str | None) -> date:
    try:
        return now.astimezone(ZoneInfo(tz or "UTC")).date()
    except (KeyError, ValueError):
        return now.astimezone(UTC).date()


def _money(amount: int, currency: str) -> str:
    """"€126.00 EUR"-free plain form for messages: "126.00 EUR" (each app shows it in the reader's format)."""
    from vendii.core.money import MINOR_UNITS

    digits = MINOR_UNITS.get(currency, 2)
    major = abs(amount) / 10 ** digits
    return f"{'-' if amount < 0 else ''}{major:,.{digits}f} {currency}"


async def sync_car_rental(conn: AsyncConnection, settings: Settings | None, rental_id: uuid.UUID,
                          now: datetime | None = None) -> dict[str, Any] | None:
    """Bring the ledger row of one car rental in step with it, and tell the merchant when it starts or falls due."""
    now = now or datetime.now(UTC)
    r = await db.fetch_one(conn, """
        SELECT r.id, r.code, r.listing_id, r.renter_account_id, r.host_account_id, lower(r.period) AS ps,
               upper(r.period) AS pe, r.status,
               r.payment_method, r.payment_status, r.paid_test, r.total, r.refund_amount, r.platform_fee, r.currency,
               l.title, l.country_code, coalesce(co.timezone, 'UTC') AS timezone
          FROM booking.car_rentals r
          JOIN listing.listings l ON l.id = r.listing_id
          LEFT JOIN geo.countries co ON co.code = l.country_code
         WHERE r.id = :id""", {"id": rental_id})
    if r is None:
        return None
    pct = await setting_int(conn, "car_rentals.platform_fee_pct", 10, lo=0, hi=50)
    bps, fixed, days = await _fees(conn)
    over = r["status"] in RENTAL_OVER or (r["status"] == "cancelled" and (r["total"] - r["refund_amount"]) > 0)
    entry: rules.Entry | None
    if r["payment_method"] == "card":
        paid = r["payment_status"] in ("paid", "partly_refunded", "refunded")
        entry = rules.card_entry(booked=r["total"], refunded=r["refund_amount"], platform_fee=r["platform_fee"],
                                 bps=bps, fixed=fixed, over=over) if paid else None
    else:
        if r["status"] in RENTAL_LIVE or r["status"] in RENTAL_OVER:
            entry = rules.cash_entry(booked=r["total"], platform_fee=r["platform_fee"], over=r["status"] in RENTAL_OVER)
        else:
            entry = None
    return await _upsert(conn, settings, source="car_rental", row=r, entry=entry, pct=pct, bps=bps, fixed=fixed,
                         days=days, now=now, link=f"/account/car-rentals?id={r['id']}")


STAY_OVER = ("completed",)
STAY_LIVE = ("confirmed", "checked_in")


async def sync_stay(conn: AsyncConnection, settings: Settings | None, reservation_id: uuid.UUID,
                    now: datetime | None = None) -> dict[str, Any] | None:
    """Bring the ledger row of one Stays reservation in step with it. The stay runs from check-in at the property's
    check-in time to check-out at its check-out time, in the property's time zone."""
    now = now or datetime.now(UTC)
    r = await db.fetch_one(conn, """
        SELECT r.id, r.code, r.listing_id, r.guest_account_id AS renter_account_id, r.host_account_id, r.status,
               (lower(r.stay) + coalesce(p.check_in_from, time '14:00')) AT TIME ZONE coalesce(co.timezone, 'UTC') AS ps,
               (upper(r.stay) + coalesce(p.check_out_until, time '11:00')) AT TIME ZONE coalesce(co.timezone, 'UTC') AS pe,
               r.payment_method, r.payment_status, r.paid_test, r.total, r.refund_amount, r.kept_amount,
               r.platform_fee, r.currency, l.title, l.country_code, coalesce(co.timezone, 'UTC') AS timezone
          FROM booking.stay_reservations r
          JOIN listing.listings l ON l.id = r.listing_id
          LEFT JOIN booking.stay_properties p ON p.listing_id = r.listing_id
          LEFT JOIN geo.countries co ON co.code = l.country_code
         WHERE r.id = :id""", {"id": reservation_id})
    if r is None:
        return None
    pct = await setting_int(conn, "stays.platform_fee_pct", 12, lo=0, hi=50)
    bps, fixed, days = await _fees(conn)
    kept = int(r["kept_amount"] or 0)
    over = r["status"] in STAY_OVER or (r["status"] in ("cancelled", "no_show") and kept > 0)
    entry: rules.Entry | None
    if r["payment_method"] == "card":
        paid = r["payment_status"] in ("paid", "partly_refunded", "refunded")
        entry = rules.card_entry(booked=r["total"], refunded=r["refund_amount"], platform_fee=r["platform_fee"],
                                 bps=bps, fixed=fixed, over=over) if paid else None
    elif r["status"] in STAY_LIVE or r["status"] in STAY_OVER:
        entry = rules.cash_entry(booked=r["total"], platform_fee=r["platform_fee"], over=r["status"] in STAY_OVER)
    else:
        entry = None
    return await _upsert(conn, settings, source="stay", row=dict(r), entry=entry, pct=pct, bps=bps, fixed=fixed,
                         days=days, now=now, link=f"/account/stays?id={r['id']}")


async def _upsert(conn: AsyncConnection, settings: Settings | None, *, source: str, row: dict[str, Any],
                  entry: rules.Entry | None, pct: int, bps: int, fixed: int, days: int, now: datetime,
                  link: str) -> dict[str, Any] | None:
    cur = await db.fetch_one(conn, "SELECT * FROM booking.payouts WHERE source = :s AND source_id = :id FOR UPDATE",
                             {"s": source, "id": row["id"]})
    if cur is not None and cur["status"] in FINAL:
        return dict(cur)                 # staff recorded it: the booking can't change it any more
    if entry is None:
        if cur is None:
            return None
        if cur["status"] == "cancelled":
            return dict(cur)
        entry = rules.Entry("cancelled", cur["booked"], cur["refunded"], 0, 0, 0, 0)
    due_on = cur["due_on"] if cur is not None else None
    if entry.status in ("due", "owed") and due_on is None:
        due_on = rules.add_business_days(_local_day(now, row["timezone"]), days)
    if entry.status not in ("due", "owed"):
        due_on = None
    method = row["payment_method"]
    values = {
        "s": source, "sid": row["id"], "code": row["code"], "m": row["host_account_id"], "c": row["renter_account_id"],
        "l": row["listing_id"], "t": row["title"] or "", "cc": row["country_code"], "ps": row["ps"], "pe": row["pe"],
        "me": method,
        "cur": row["currency"], "b": entry.booked, "r": entry.refunded, "g": entry.gross, "gw": entry.gateway_fee,
        "pf": entry.platform_fee, "n": entry.net, "pct": pct, "bps": bps if method == "card" else 0,
        "fx": fixed if method == "card" else 0, "test": bool(row.get("paid_test")), "st": entry.status, "due": due_on,
    }
    out = await db.fetch_one(conn, """
        INSERT INTO booking.payouts (source, source_id, code, merchant_account_id, customer_account_id, listing_id,
                                     title, country_code, service_period, method, currency, booked, refunded, gross,
                                     gateway_fee, platform_fee, net, platform_fee_pct, gateway_fee_bps,
                                     gateway_fee_fixed, test, status, due_on)
        VALUES (:s, :sid, :code, :m, :c, :l, :t, :cc, tstzrange(CAST(:ps AS timestamptz), CAST(:pe AS timestamptz), '[)'), :me, :cur, :b, :r, :g, :gw, :pf, :n, :pct, :bps, :fx, :test,
                :st, :due)
        ON CONFLICT (source, source_id) DO UPDATE SET
          title = EXCLUDED.title, service_period = EXCLUDED.service_period, method = EXCLUDED.method,
          booked = EXCLUDED.booked, refunded = EXCLUDED.refunded, gross = EXCLUDED.gross,
          gateway_fee = EXCLUDED.gateway_fee, platform_fee = EXCLUDED.platform_fee, net = EXCLUDED.net,
          platform_fee_pct = EXCLUDED.platform_fee_pct, gateway_fee_bps = EXCLUDED.gateway_fee_bps,
          gateway_fee_fixed = EXCLUDED.gateway_fee_fixed, test = EXCLUDED.test, status = EXCLUDED.status,
          due_on = EXCLUDED.due_on
        RETURNING *""", values)
    assert out is not None
    await _tell(conn, settings, out, before=cur, link=link)
    return dict(out)


async def _tell(conn: AsyncConnection, settings: Settings | None, p: dict[str, Any], *,
                before: dict[str, Any] | None, link: str) -> None:
    """A message to the merchant with the money of a booking: when it starts, and when its payout or fee falls due."""
    from vendii.modules.notify.service import email_account, notify

    params = {"code": p["code"], "title": p["title"], "amount": _money(p["gross"], p["currency"]),
              "gateway": _money(p["gateway_fee"], p["currency"]), "fee": _money(p["platform_fee"], p["currency"]),
              "net": _money(abs(p["net"]), p["currency"]), "due": str(p["due_on"])[:10] if p["due_on"] else ""}
    details = [("code", p["code"]), ("booking_amount", params["amount"])]
    if p["method"] == "card":
        details += [("gateway_fee", params["gateway"]), ("vendii_fee", params["fee"]), ("you_receive", params["net"])]
    else:
        details += [("paid_in_cash", params["amount"]), ("vendii_fee_owed", params["fee"])]
    kind: str | None = None
    if p["notified_at"] is None and p["status"] in OPEN:
        kind = "payout_card_booked" if p["method"] == "card" else "payout_cash_booked"
        await db.execute(conn, "UPDATE booking.payouts SET notified_at = now() WHERE id = :id", {"id": p["id"]})
    if p["due_notified_at"] is None and p["status"] in ("due", "owed"):
        kind = "payout_due" if p["status"] == "due" else "payout_fee_owed"
        details.append(("due_on", params["due"]))
        await db.execute(conn, "UPDATE booking.payouts SET due_notified_at = now() WHERE id = :id", {"id": p["id"]})
    if before is not None and before["status"] in OPEN and p["status"] == "cancelled":
        kind = "payout_cancelled"
    if kind is None:
        return
    page = f"/account/payments?id={p['id']}"
    await notify(conn, account_id=p["merchant_account_id"], kind=kind, title_key=f"notify.{kind}", params=params,
                 link=page)
    if settings is not None and kind != "payout_cancelled":
        try:  # best effort: a mail that can't go out never undoes the booking
            async with conn.begin_nested():
                await email_account(conn, settings, p["merchant_account_id"], kind, params, page, details=details)
        except Exception:
            from vendii.core.logging import log

            log.warning("payout_email_failed", payout=str(p["id"]), kind=kind)


# --- what merchants see -------------------------------------------------------------------------------------------

ROW_SQL = "SELECT p.*, lower(p.service_period) AS starts_at, upper(p.service_period) AS ends_at FROM booking.payouts p"


def _out(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": p["id"], "source": p["source"], "source_id": p["source_id"], "code": p["code"], "title": p["title"],
        "listing_id": p["listing_id"], "method": p["method"], "currency": p["currency"], "booked": p["booked"],
        "refunded": p["refunded"], "gross": p["gross"], "gateway_fee": p["gateway_fee"],
        "platform_fee": p["platform_fee"], "net": p["net"], "platform_fee_pct": float(p["platform_fee_pct"]),
        "gateway_fee_bps": p["gateway_fee_bps"], "gateway_fee_fixed": p["gateway_fee_fixed"], "test": p["test"],
        "status": p["status"], "due_on": p["due_on"], "paid_at": p["paid_at"], "reference": p["reference"],
        "starts_at": p.get("starts_at"), "ends_at": p.get("ends_at"), "created_at": p["created_at"],
    }


async def mine(ctx: RequestContext, *, status: str | None = None, source: str | None = None, limit: int = 50,
               offset: int = 0) -> dict[str, Any]:
    """The acting account's bookings ledger, newest first, with totals per currency for each state."""
    me = ctx.actor.account_id
    async with db.read_only() as conn:
        await _money_people_only(conn, ctx)
        rows = await db.fetch_all(conn, ROW_SQL + """
             WHERE p.merchant_account_id = :me AND (CAST(:st AS text) IS NULL OR status = :st)
               AND (CAST(:src AS text) IS NULL OR source = :src)
             ORDER BY p.created_at DESC, p.id DESC LIMIT :lim OFFSET :off""",
            {"me": me, "st": status, "src": source, "lim": limit + 1, "off": offset})
        sums = await db.fetch_all(conn, """
            SELECT currency, status, count(*) AS n, sum(gross) AS gross, sum(gateway_fee) AS gateway,
                   sum(platform_fee) AS fee, sum(net) AS net, min(due_on) AS next_due
              FROM booking.payouts WHERE merchant_account_id = :me AND status <> 'cancelled'
             GROUP BY currency, status ORDER BY currency, status""", {"me": me})
        days = await setting_int(conn, "payments.payout_business_days", 10, lo=1, hi=30)
    totals: dict[str, dict[str, Any]] = {}
    for s in sums:
        t = totals.setdefault(s["currency"], {"currency": s["currency"]})
        t[s["status"]] = {"count": int(s["n"]), "gross": int(s["gross"] or 0), "gateway_fee": int(s["gateway"] or 0),
                          "platform_fee": int(s["fee"] or 0), "net": int(s["net"] or 0), "next_due": s["next_due"]}
    return {"items": [_out(dict(r)) for r in rows[:limit]], "has_more": len(rows) > limit,
            "totals": list(totals.values()), "payout_business_days": days}


async def get(ctx: RequestContext, payout_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, ROW_SQL + " WHERE p.id = :id", {"id": payout_id})
        if row is not None and row["merchant_account_id"] == ctx.actor.account_id:
            await _money_people_only(conn, ctx)
        elif not ctx.actor.has_staff("finance.read"):
            row = None
    if row is None:
        raise NotFound("payment not found")
    return _out(dict(row))


async def _money_people_only(conn: AsyncConnection, ctx: RequestContext) -> None:
    """A company's money is for its owner and admins; a person's own account is theirs."""
    from vendii.modules.listing.agency import org_role

    role = await org_role(conn, ctx.actor.account_id, ctx.actor.user_id)
    if role is not None and role["role"] not in ("owner", "admin"):
        raise Forbidden("only the company's owner and admins see its payments", code="payments_admins_only")


# --- what staff record ------------------------------------------------------------------------------------------

class RecordIn(pydantic.BaseModel):
    action: Literal["paid", "settled"]
    reference: str = pydantic.Field(min_length=1, max_length=200)
    note: str | None = pydantic.Field(default=None, max_length=2000)


async def record(ctx: RequestContext, payout_id: uuid.UUID, body: RecordIn,
                 now: datetime | None = None) -> dict[str, Any]:
    """Staff note that a payout went to the merchant (card), or that the fee a merchant owed came in (cash)."""
    async with db.transaction(ctx) as conn:
        return await record_in(conn, ctx, payout_id, body.action, body.reference, body.note, now)


async def record_in(conn: AsyncConnection, ctx: RequestContext, payout_id: uuid.UUID, action: str, reference: str,
                    note: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    reference = (reference or "").strip()
    if not reference:
        from vendii.core.errors import ValidationFailed

        raise ValidationFailed("give the bank or cash reference", code="reference_required", details={"field": "reference"})
    row = await db.fetch_one(conn, "SELECT * FROM booking.payouts WHERE id = :id FOR UPDATE", {"id": payout_id})
    if row is None:
        raise NotFound("payment not found")
    want = "due" if action == "paid" else "owed"
    if row["status"] != want:
        raise Conflict(f"only a {want} entry can be marked {action}", code="payout_not_ready")
    await db.execute(conn, """
        UPDATE booking.payouts SET status = :st, paid_at = :now, reference = :ref, note = :note WHERE id = :id""",
        {"st": action, "now": now, "ref": reference[:200], "note": note, "id": payout_id})
    await audit(conn, ctx, action=f"payout.{action}", target_type="payout", target_id=payout_id,
                after={"reference": reference, "net": row["net"], "currency": row["currency"]})
    from vendii.modules.notify.service import notify

    out = await db.fetch_one(conn, ROW_SQL + " WHERE p.id = :id", {"id": payout_id})
    assert out is not None
    if action == "paid":
        await notify(conn, account_id=out["merchant_account_id"], kind="payout_paid", title_key="notify.payout_paid",
                     params={"code": out["code"], "title": out["title"], "net": _money(out["net"], out["currency"])},
                     link=f"/account/payments?id={out['id']}")
    return _out(dict(out))
