"""Invoices and credit notes.

Every captured payment gets an invoice; every refund a credit note. Both are issued by a job that runs every
minute (and right after a capture), so every way a payment can be confirmed — the card gateway's webhook, a test
payment, a manual capture by staff — ends with the same document, exactly once (UNIQUE (payment_id, kind)).

Numbers are gapless per series and year (VND-2026-000001; credit notes VCN-2026-000001), taken under a row lock.
Test payments get TEST-… numbers outside the series and are marked as such, so they never count.

Amounts are minor units. Prices shown to customers are final and include VAT: net = total * 100 / (100 + rate) and
VAT is the rest, so the invoice adds up to what was paid to the cent. Seller and buyer are copied onto the invoice when
it is issued: an invoice never changes because a name or address changed later.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import NotFound
from vendii.core.logging import log
from vendii.core.platform_settings import setting

LOCALE_FALLBACK = "en"


def split_vat(total: int, vat_pct: float, included: bool) -> tuple[int, int, int]:
    """(net, vat, gross) for a total in minor units."""
    if vat_pct <= 0:
        return total, 0, total
    if included:
        net = round(total * 100 / (100 + vat_pct))
        return net, total - net, total
    vat = round(total * vat_pct / 100)
    return total, vat, total + vat


async def _next_number(conn: AsyncConnection, series: str) -> str:
    year = int(await db.fetch_val(conn, "SELECT EXTRACT(YEAR FROM now())::int"))
    n = await db.fetch_val(conn, """
        INSERT INTO payment.invoice_counters (series, year, last) VALUES (:s, :y, 1)
        ON CONFLICT (series, year) DO UPDATE SET last = payment.invoice_counters.last + 1
        RETURNING last""", {"s": series, "y": year})
    return f"{series}-{year}-{int(n):06d}"


def _name(i18n: Any, locale: str = LOCALE_FALLBACK) -> str:
    if isinstance(i18n, dict):
        return str(i18n.get(locale) or i18n.get("en") or next(iter(i18n.values()), ""))
    return str(i18n or "")


async def _lines(conn: AsyncConnection, ref_type: str, ref_id: uuid.UUID) -> tuple[list[dict[str, Any]], int, str | None]:
    """What was bought: lines, the order's discount, the order's public code."""
    if ref_type == "ad_order":
        o = await db.fetch_one(conn, "SELECT o.public_code, o.discount, l.public_code AS listing_code, l.title "
                                     "FROM ads.orders o JOIN listing.listings l ON l.id = o.listing_id WHERE o.id = :id",
                               {"id": ref_id})
        items = await db.fetch_all(conn, """
            SELECT p.name_i18n, d.label_i18n, i.amount FROM ads.order_items i
              JOIN ads.products p ON p.key = i.product_key JOIN ads.durations d ON d.key = i.duration_key
             WHERE i.order_id = :id ORDER BY i.amount DESC""", {"id": ref_id})
        about = f" — {o['title'][:60]} ({o['listing_code']})" if o else ""
        lines = [{"description": f"{_name(i['name_i18n'])} · {_name(i['label_i18n'])}{about}", "quantity": 1,
                  "amount": int(i["amount"])} for i in items]
        return lines, int(o["discount"]) if o else 0, o["public_code"] if o else None
    if ref_type == "marketing_order":
        o = await db.fetch_one(conn, """
            SELECT m.public_code, m.kind, m.subtotal, m.discount, m.total, m.service_days, m.starts_at, m.ends_at,
                   bp.name_i18n AS plan_name, s.name_i18n AS service_name, m.with_design
              FROM ads.marketing_orders m
              LEFT JOIN ads.banner_plans bp ON bp.key = m.plan_key
              LEFT JOIN ads.marketing_services s ON s.key = m.service_key
             WHERE m.id = :id""", {"id": ref_id})
        if o is None:
            return [], 0, None
        what = _name(o["plan_name"]) if o["kind"] == "banner" else _name(o["service_name"])
        if o["service_days"]:
            what += f" · {o['service_days']} days"
        if o["with_design"]:
            what += " · design included"
        subtotal = int(o["subtotal"] or o["total"])
        return [{"description": what or "Marketing", "quantity": 1, "amount": subtotal}], int(o["discount"] or 0), o["public_code"]
    if ref_type == "subscription":
        s = await db.fetch_one(conn, "SELECT p.name_i18n, p.price_amount, p.interval, s.current_period_start, "
                                     "s.current_period_end FROM payment.subscriptions s JOIN payment.plans p "
                                     "ON p.key = s.plan_key WHERE s.id = :id", {"id": ref_id})
        if s is None:
            return [], 0, None
        period = ""
        if s["current_period_start"] and s["current_period_end"]:
            period = f" · {s['current_period_start']:%d.%m.%Y}–{s['current_period_end']:%d.%m.%Y}"
        return [{"description": f"{_name(s['name_i18n'])} plan{period}", "quantity": 1,
                 "amount": int(s["price_amount"])}], 0, None
    return [], 0, None


async def _parties(conn: AsyncConnection, account_id: uuid.UUID) -> tuple[dict[str, Any], dict[str, Any]]:
    seller = {
        "name": str(await setting(conn, "legal.company_name", "VENDII")),
        "vat_number": str(await setting(conn, "legal.company_nipt", "")),
        "address": str(await setting(conn, "legal.company_address", "")),
        "email": str(await setting(conn, "billing.seller_email", "billing@vendii.net")),
    }
    b = await db.fetch_one(conn, """
        SELECT a.display_name, a.country_code, o.legal_name AS org_name, o.vat_number AS org_vat,
               bp.legal_name, bp.vat_number, bp.address, bp.city, bp.country_code AS bp_country, bp.email::text AS bp_email,
               coalesce(u.email::text, (SELECT uu.email::text FROM identity.organization_members m
                                         JOIN identity.users uu ON uu.id = m.user_id
                                        WHERE m.organization_id = a.organization_id AND m.removed_at IS NULL
                                          AND m.role = 'owner' LIMIT 1)) AS email
          FROM identity.accounts a
          LEFT JOIN identity.organizations o ON o.id = a.organization_id
          LEFT JOIN identity.users u ON u.id = a.user_id
          LEFT JOIN payment.billing_profiles bp ON bp.account_id = a.id
         WHERE a.id = :a""", {"a": account_id})
    buyer = {
        "name": (b and (b["legal_name"] or b["org_name"] or b["display_name"])) or "",
        "vat_number": (b and (b["vat_number"] or b["org_vat"])) or "",
        "address": ", ".join(x for x in [b and b["address"], b and b["city"]] if x) if b else "",
        "country": (b and (b["bp_country"] or b["country_code"])) or "",
        "email": (b and (b["bp_email"] or b["email"])) or "",
    }
    return seller, buyer


async def issue_for_payment(conn: AsyncConnection, payment_id: uuid.UUID) -> uuid.UUID | None:
    """The invoice for one captured payment (once). Returns its id, or None when there is nothing to issue."""
    p = await db.fetch_one(conn, "SELECT * FROM payment.payments WHERE id = :id FOR UPDATE", {"id": payment_id})
    if p is None or p["status"] not in {"captured", "refunded", "partially_refunded"}:
        return None
    if await db.fetch_val(conn, "SELECT id FROM payment.invoices WHERE payment_id = :p AND kind = 'invoice'", {"p": payment_id}):
        return None
    lines, discount, ref_code = await _lines(conn, p["ref_type"], p["ref_id"])
    total = int(p["amount"])
    meta = p["metadata"] or {}
    if "vat" in meta:            # VAT worked out at checkout (added on top of net prices, or taken out of them)
        vat, vat_pct = int(meta["vat"]), float(meta.get("vat_pct") or 0)
        net = total - vat
        lines_are_net = not meta.get("vat_included")
    else:                        # older payments: prices were final, VAT is inside what was paid
        vat_pct = float(await setting(conn, "billing.vat_pct", 0) or 0)
        net, vat, _gross = split_vat(total, vat_pct, included=True)
        lines_are_net = False
    goal = net if lines_are_net else total       # what the lines minus the discount must come to
    if not lines:
        lines = [{"description": p["purpose"].replace("_", " ").capitalize(), "quantity": 1, "amount": goal + discount}]
    subtotal = sum(int(ln["amount"]) for ln in lines)
    if subtotal - discount != goal:           # a stale order line never makes an invoice that doesn't add up
        discount = max(0, subtotal - goal)
        if subtotal - discount != goal:
            lines, subtotal, discount = [{"description": lines[0]["description"], "quantity": 1, "amount": goal}], goal, 0
    seller, buyer = await _parties(conn, p["payer_account_id"])
    test = p["provider"] == "test"
    series = str(await setting(conn, "billing.invoice_series", "VND"))
    number = f"TEST-{uuid.uuid4().hex[:10].upper()}" if test else await _next_number(conn, series)
    iid = await db.fetch_val(conn, """
        INSERT INTO payment.invoices (number, kind, account_id, payment_id, ref_type, ref_id, ref_code, currency, lines,
                                      subtotal, discount, net, vat_pct, vat_amount, total, seller, buyer, provider, test)
        VALUES (:n, 'invoice', :a, :p, :rt, :ri, :rc, :cur, CAST(:lines AS jsonb), :sub, :disc, :net, :vp, :vat, :tot,
                CAST(:seller AS jsonb), CAST(:buyer AS jsonb), :prov, :test)
        ON CONFLICT (payment_id, kind) DO NOTHING RETURNING id""",
        {"n": number, "a": p["payer_account_id"], "p": payment_id, "rt": p["ref_type"], "ri": p["ref_id"], "rc": ref_code,
         "cur": p["currency"], "lines": db.jsonb(lines), "sub": subtotal, "disc": discount, "net": net, "vp": vat_pct,
         "vat": vat, "tot": total, "seller": db.jsonb(seller), "buyer": db.jsonb(buyer), "prov": p["provider"], "test": test})
    if iid:
        await db.execute(conn, "UPDATE payment.payments SET tax_amount = :v WHERE id = :p", {"v": vat, "p": payment_id})
    return iid if iid is None else uuid.UUID(str(iid))


async def credit_for_payment(conn: AsyncConnection, payment_id: uuid.UUID) -> uuid.UUID | None:
    """The credit note for a refunded payment (once): the full invoice, or the refunded part when known."""
    p = await db.fetch_one(conn, "SELECT * FROM payment.payments WHERE id = :id", {"id": payment_id})
    if p is None or p["status"] not in {"refunded", "partially_refunded"}:
        return None
    inv = await db.fetch_one(conn, "SELECT * FROM payment.invoices WHERE payment_id = :p AND kind = 'invoice'", {"p": payment_id})
    if inv is None or await db.fetch_val(conn, "SELECT 1 FROM payment.invoices WHERE payment_id = :p AND kind = 'credit_note'",
                                         {"p": payment_id}):
        return None
    meta = p["metadata"] or {}
    if p["status"] == "partially_refunded":
        amount = int(meta.get("refund_amount") or 0)
        if amount <= 0 or amount > inv["total"]:
            log.warning("credit_note_needs_amount", payment=str(payment_id))
            return None
    else:
        amount = int(inv["total"])
    net, vat, _ = split_vat(amount, float(inv["vat_pct"]), included=True)
    series = str(await setting(conn, "billing.invoice_series", "VND"))
    number = f"TEST-CN-{uuid.uuid4().hex[:8].upper()}" if inv["test"] else await _next_number(conn, f"{series[:1]}CN")
    lines = [{"description": f"Refund of invoice {inv['number']}", "quantity": 1, "amount": -amount}]
    cid: uuid.UUID | None = await db.fetch_val(conn, """
        INSERT INTO payment.invoices (number, kind, credit_for, account_id, payment_id, ref_type, ref_id, ref_code, currency,
                                      lines, subtotal, discount, net, vat_pct, vat_amount, total, seller, buyer, provider, test)
        SELECT :n, 'credit_note', id, account_id, payment_id, ref_type, ref_id, ref_code, currency, CAST(:lines AS jsonb),
               :sub, 0, :net, vat_pct, :vat, :tot, seller, buyer, provider, test
          FROM payment.invoices WHERE id = :inv
        ON CONFLICT (payment_id, kind) DO NOTHING RETURNING id""",
        {"n": number, "lines": db.jsonb(lines), "sub": -amount, "net": -net, "vat": -vat, "tot": -amount, "inv": inv["id"]})
    return cid


async def tick(conn: AsyncConnection) -> int:
    """Issue what is missing: invoices for captured payments, credit notes for refunds; email new ones."""
    from vendii.config import get_settings

    made = 0
    for r in await db.fetch_all(conn, """
        SELECT p.id FROM payment.payments p
         WHERE p.status IN ('captured', 'refunded', 'partially_refunded')
           AND NOT EXISTS (SELECT 1 FROM payment.invoices i WHERE i.payment_id = p.id AND i.kind = 'invoice')
         ORDER BY p.created_at LIMIT 200"""):
        if await issue_for_payment(conn, r["id"]):
            made += 1
    for r in await db.fetch_all(conn, """
        SELECT p.id FROM payment.payments p
         WHERE p.status IN ('refunded', 'partially_refunded')
           AND EXISTS (SELECT 1 FROM payment.invoices i WHERE i.payment_id = p.id AND i.kind = 'invoice')
           AND NOT EXISTS (SELECT 1 FROM payment.invoices i WHERE i.payment_id = p.id AND i.kind = 'credit_note')
         LIMIT 200"""):
        if await credit_for_payment(conn, r["id"]):
            made += 1
    await email_new(conn, get_settings())
    return made


async def email_new(conn: AsyncConnection, settings: Any) -> None:
    from vendii.modules.notify.service import email_account

    for inv in await db.fetch_all(conn, "SELECT id, account_id, number, kind, total, currency FROM payment.invoices "
                                        "WHERE emailed_at IS NULL AND NOT test AND issued_at > now() - interval '3 days' "
                                        "ORDER BY issued_at LIMIT 50"):
        amount = f"{abs(inv['total']) / 100:.2f} {inv['currency']}"
        try:
            await email_account(conn, settings, inv["account_id"],
                                "invoice_issued" if inv["kind"] == "invoice" else "credit_note_issued",
                                {"number": inv["number"], "amount": amount}, f"/account/invoices/{inv['id']}")
        except Exception as exc:  # the invoice stands; the email is retried next minute
            log.warning("invoice_email_failed", invoice=str(inv["id"]), error=str(exc)[:200])
            continue
        await db.execute(conn, "UPDATE payment.invoices SET emailed_at = now() WHERE id = :id", {"id": inv["id"]})


# --- reading ------------------------------------------------------------------------------------------------

COLS = ("id, number, kind, credit_for, ref_type, ref_code, currency, lines, subtotal, discount, net, vat_pct, vat_amount, "
        "total, seller, buyer, provider, test, issued_at")


async def mine(ctx: RequestContext) -> list[dict[str, Any]]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, f"SELECT {COLS} FROM payment.invoices WHERE account_id = :a "
                                        "ORDER BY issued_at DESC LIMIT 500", {"a": acc})
    return [dict(r) for r in rows]


async def one(ctx: RequestContext, invoice_id: uuid.UUID, *, staff: bool = False) -> dict[str, Any]:
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, f"SELECT {COLS}, account_id FROM payment.invoices WHERE id = :id",
                                 {"id": invoice_id})
    if row is None or (not staff and str(row["account_id"]) != str(ctx.actor.require_account())):
        raise NotFound("invoice not found")
    out = dict(row)
    out.pop("account_id", None)
    return out


async def staff_list(ctx: RequestContext, *, q: str | None, include_test: bool, limit: int = 200) -> dict[str, Any]:
    where = ["(:t OR NOT test)"]
    params: dict[str, Any] = {"t": include_test, "lim": min(max(limit, 1), 500)}
    if q:
        where.append("(number ILIKE :q OR buyer->>'name' ILIKE :q OR buyer->>'email' ILIKE :q OR ref_code ILIKE :q)")
        params["q"] = f"%{q}%"
    sql_where = " AND ".join(where)
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, f"SELECT {COLS} FROM payment.invoices WHERE {sql_where} "
                                        "ORDER BY issued_at DESC LIMIT :lim", params)
        sums = await db.fetch_all(conn, """
            SELECT currency, sum(total) AS total, sum(vat_amount) AS vat, count(*) FILTER (WHERE kind = 'invoice') AS invoices,
                   count(*) FILTER (WHERE kind = 'credit_note') AS credit_notes
              FROM payment.invoices WHERE NOT test AND issued_at >= date_trunc('month', now()) GROUP BY currency""")
    return {"items": [dict(r) for r in rows], "this_month": [dict(s) for s in sums]}


# --- billing details ----------------------------------------------------------------------------------------

PROFILE_FIELDS = ("legal_name", "vat_number", "address", "city", "country_code", "email")


async def get_profile(ctx: RequestContext) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT legal_name, vat_number, address, city, country_code, email::text AS email "
                                       "FROM payment.billing_profiles WHERE account_id = :a", {"a": acc})
    return dict(row) if row else {k: None for k in PROFILE_FIELDS}


async def save_profile(ctx: RequestContext, data: dict[str, Any]) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    vals = {k: (str(data.get(k)).strip() or None) if data.get(k) is not None else None for k in PROFILE_FIELDS}
    async with db.transaction(ctx) as conn:
        await db.execute(conn, """
            INSERT INTO payment.billing_profiles (account_id, legal_name, vat_number, address, city, country_code, email)
            VALUES (:a, :legal_name, :vat_number, :address, :city, :country_code, :email)
            ON CONFLICT (account_id) DO UPDATE SET legal_name = EXCLUDED.legal_name, vat_number = EXCLUDED.vat_number,
              address = EXCLUDED.address, city = EXCLUDED.city, country_code = EXCLUDED.country_code, email = EXCLUDED.email""",
                         {"a": acc, **vals})
    return vals
