"""Owner dashboard → Pricing: every price the platform sells, and the launch discounts, on one screen.

Listing promotions (levels, flash deals, ribbons, social add-ons) per duration, business banners per slot and
duration, banner design and social packages per duration. Each save is one transaction and one audit entry
listing exactly what changed, so the owner can see who changed which price and when.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, ValidationFailed
from vendii.core.i18n import pick
from vendii.core.outbox import audit
from vendii.core.platform_settings import launch_discount, setting, setting_int
from vendii.modules.admin.router import Staff

router = APIRouter(prefix="/v1/admin/pricing", tags=["owner dashboard"])

COUNTRY = "AL"
MAX_AMOUNT = 10_000_000  # 100,000 € in cents: a typo guard, not a business rule
KIND_ORDER = ("tier", "flash", "ribbon", "social")
AREAS = ("promotions", "marketing")


def _need(ctx: RequestContext, permission: str) -> None:
    if not ctx.actor.has_staff(permission):
        raise Forbidden("you can't change prices", code="staff_permission", details={"permission": permission})


async def _discount(conn: AsyncConnection, area: str) -> dict[str, Any]:
    pct = await setting_int(conn, f"{area}.launch_discount_pct", 0, lo=0, hi=90)
    until = await setting(conn, f"{area}.launch_discount_until", None)
    running = (await launch_discount(conn, area))["pct"] > 0
    return {"pct": pct, "until": str(until) if until else None, "running": running}


async def snapshot(conn: AsyncConnection, locale: str) -> dict[str, Any]:
    durations = await db.fetch_all(conn, "SELECT key, hours, label_i18n FROM ads.durations WHERE is_active ORDER BY sort_order")
    products = await db.fetch_all(conn, "SELECT key, kind, level, name_i18n, tone, allowed_durations, is_active, channels "
                                        "FROM ads.products ORDER BY sort_order")
    prices = await db.fetch_all(conn, "SELECT product_key, duration_key, amount FROM ads.product_prices "
                                      "WHERE country_code = :c AND sector_key IS NULL AND (active_to IS NULL OR active_to > now())",
                                {"c": COUNTRY})
    price_of = {(p["product_key"], p["duration_key"]): int(p["amount"]) for p in prices}
    groups = []
    for kind in KIND_ORDER:
        items = [{
            "key": p["key"], "name": pick(p["name_i18n"], locale), "tone": p["tone"], "level": p["level"],
            "is_active": p["is_active"], "channels": list(p["channels"] or []),
            "prices": {d["key"]: price_of.get((p["key"], d["key"]))
                       for d in durations if not p["allowed_durations"] or d["key"] in p["allowed_durations"]},
        } for p in products if p["kind"] == kind]
        if items:
            groups.append({"kind": kind, "items": items})

    places = await db.fetch_all(conn, "SELECT key, name_i18n, sizes FROM ads.placements WHERE sold ORDER BY key")
    plans = await db.fetch_all(conn, "SELECT key, placement_key, days, price_amount, is_active FROM ads.banner_plans ORDER BY sort, days")
    order = ["home.after_homes", "home.after_vehicles", "search.top", "search.inline", "listing.sidebar", "listing.below_details"]
    banners = sorted(({
        "placement_key": p["key"], "name": pick(p["name_i18n"], locale), "sizes": p["sizes"],
        "plans": [{"key": x["key"], "days": x["days"], "price": int(x["price_amount"]), "is_active": x["is_active"]}
                  for x in plans if x["placement_key"] == p["key"]],
    } for p in places), key=lambda b: order.index(b["placement_key"]) if b["placement_key"] in order else 99)

    services = await db.fetch_all(conn, "SELECT key, kind, name_i18n, price_amount, is_active, channels FROM ads.marketing_services ORDER BY sort")
    tiers = await db.fetch_all(conn, "SELECT service_key, days, price_amount, is_active FROM ads.marketing_service_prices ORDER BY days")
    design = next((s for s in services if s["key"] == "banner_design"), None)
    social = [{
        "key": s["key"], "name": pick(s["name_i18n"], locale), "is_active": s["is_active"], "channels": list(s["channels"] or []),
        "prices": [{"days": t["days"], "price": int(t["price_amount"]), "is_active": t["is_active"]}
                   for t in tiers if t["service_key"] == s["key"]],
    } for s in services if s["kind"] == "social" and any(t["service_key"] == s["key"] for t in tiers)]

    history = await db.fetch_all(
        conn, "SELECT a.occurred_at, a.after, u.email::text AS who FROM core.audit_log a "
              "LEFT JOIN identity.users u ON u.id = a.actor_user_id WHERE a.action = 'pricing.update' "
              "ORDER BY a.occurred_at DESC LIMIT 15")
    return {
        "currency": "EUR",
        "discounts": {"promotions": await _discount(conn, "promotions"), "marketing": await _discount(conn, "marketing"),
                      "allow_stacking": str(await setting(conn, "promotions.allow_discount_stacking", False)).lower() == "true"},
        "promotions": {"durations": [{"key": d["key"], "hours": d["hours"], "label": pick(d["label_i18n"], locale)} for d in durations],
                       "groups": groups},
        "banners": banners,
        "design": {"key": design["key"], "price": int(design["price_amount"]), "is_active": design["is_active"]} if design else None,
        "social_packages": social,
        "history": [{"at": h["occurred_at"], "who": h["who"], "changes": (h["after"] or {}).get("changes", [])} for h in history],
    }


@router.get("")
async def get_pricing(ctx: Staff) -> dict[str, Any]:
    _need(ctx, "ads.read")
    async with db.read_only() as conn:
        return await snapshot(conn, ctx.actor.locale)


# --- saving ---------------------------------------------------------------------------------------------------

Amount = Annotated[int, Field(ge=0, le=MAX_AMOUNT)]


class PromoPrice(BaseModel):
    product_key: str = Field(max_length=40)
    duration_key: str = Field(max_length=6)
    amount: Amount


class Active(BaseModel):
    key: str = Field(max_length=60)
    is_active: bool


class PlanPrice(BaseModel):
    key: str = Field(max_length=60)
    price: Amount | None = None
    is_active: bool | None = None


class ServicePrice(BaseModel):
    service_key: str = Field(max_length=40)
    days: int = Field(ge=1, le=365)
    price: Amount | None = None
    is_active: bool | None = None


class Discount(BaseModel):
    pct: int = Field(ge=0, le=90)
    until: datetime | None = None


class Discounts(BaseModel):
    promotions: Discount | None = None
    marketing: Discount | None = None
    allow_stacking: bool | None = None


class PricingIn(BaseModel):
    promotion_prices: list[PromoPrice] = Field(default_factory=list, max_length=300)
    products: list[Active] = Field(default_factory=list, max_length=100)
    banner_plans: list[PlanPrice] = Field(default_factory=list, max_length=200)
    design_price: Amount | None = None
    service_prices: list[ServicePrice] = Field(default_factory=list, max_length=100)
    services: list[Active] = Field(default_factory=list, max_length=50)
    discounts: Discounts | None = None


async def _set_setting(conn: AsyncConnection, key: str, value: Any, description: str) -> None:
    await db.execute(conn, "INSERT INTO admin.settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d) "
                           "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", {"k": key, "v": json.dumps(value), "d": description})


@router.put("")
async def save_pricing(body: PricingIn, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "ads.write")
    changes: list[dict[str, Any]] = []
    async with db.transaction(ctx) as conn:
        for p in body.promotion_prices:
            prod = await db.fetch_one(conn, "SELECT allowed_durations FROM ads.products WHERE key = :k", {"k": p.product_key})
            if prod is None or (prod["allowed_durations"] and p.duration_key not in prod["allowed_durations"]):
                raise ValidationFailed(f"{p.product_key} is not sold for {p.duration_key}", code="bad_duration")
            old = await db.fetch_val(conn, "SELECT amount FROM ads.product_prices WHERE product_key = :p AND duration_key = :d "
                                           "AND country_code = :c AND sector_key IS NULL", {"p": p.product_key, "d": p.duration_key, "c": COUNTRY})
            if old is None:
                await db.execute(conn, "INSERT INTO ads.product_prices (product_key, duration_key, country_code, amount, currency) "
                                       "VALUES (:p, :d, :c, :a, 'EUR')", {"p": p.product_key, "d": p.duration_key, "c": COUNTRY, "a": p.amount})
            elif int(old) != p.amount:
                await db.execute(conn, "UPDATE ads.product_prices SET amount = :a WHERE product_key = :p AND duration_key = :d "
                                       "AND country_code = :c AND sector_key IS NULL",
                                 {"p": p.product_key, "d": p.duration_key, "c": COUNTRY, "a": p.amount})
            else:
                continue
            changes.append({"what": f"{p.product_key} · {p.duration_key}", "from": old, "to": p.amount})
        for a in body.products:
            if await db.fetch_val(conn, "UPDATE ads.products SET is_active = :v WHERE key = :k AND is_active <> :v RETURNING 1",
                                  {"k": a.key, "v": a.is_active}):
                changes.append({"what": f"{a.key} · active", "to": a.is_active})
        for b in body.banner_plans:
            old = await db.fetch_one(conn, "SELECT price_amount, is_active FROM ads.banner_plans WHERE key = :k", {"k": b.key})
            if old is None:
                raise ValidationFailed(f"unknown banner plan {b.key}", code="unknown_plan")
            if b.price is not None and int(old["price_amount"]) != b.price:
                await db.execute(conn, "UPDATE ads.banner_plans SET price_amount = :a WHERE key = :k", {"a": b.price, "k": b.key})
                changes.append({"what": f"banner {b.key}", "from": int(old["price_amount"]), "to": b.price})
            if b.is_active is not None and old["is_active"] != b.is_active:
                await db.execute(conn, "UPDATE ads.banner_plans SET is_active = :v WHERE key = :k", {"v": b.is_active, "k": b.key})
                changes.append({"what": f"banner {b.key} · active", "to": b.is_active})
        if body.design_price is not None:
            old_d = await db.fetch_val(conn, "SELECT price_amount FROM ads.marketing_services WHERE key = 'banner_design'")
            if old_d is not None and int(old_d) != body.design_price:
                await db.execute(conn, "UPDATE ads.marketing_services SET price_amount = :a WHERE key = 'banner_design'",
                                 {"a": body.design_price})
                changes.append({"what": "banner_design", "from": int(old_d), "to": body.design_price})
        for sp in body.service_prices:
            old = await db.fetch_one(conn, "SELECT price_amount, is_active FROM ads.marketing_service_prices "
                                           "WHERE service_key = :s AND days = :d", {"s": sp.service_key, "d": sp.days})
            if old is None:
                raise ValidationFailed(f"unknown package price {sp.service_key} · {sp.days}", code="unknown_plan")
            if sp.price is not None and int(old["price_amount"]) != sp.price:
                await db.execute(conn, "UPDATE ads.marketing_service_prices SET price_amount = :a WHERE service_key = :s AND days = :d",
                                 {"a": sp.price, "s": sp.service_key, "d": sp.days})
                changes.append({"what": f"{sp.service_key} · {sp.days}d", "from": int(old["price_amount"]), "to": sp.price})
            if sp.is_active is not None and old["is_active"] != sp.is_active:
                await db.execute(conn, "UPDATE ads.marketing_service_prices SET is_active = :v WHERE service_key = :s AND days = :d",
                                 {"v": sp.is_active, "s": sp.service_key, "d": sp.days})
                changes.append({"what": f"{sp.service_key} · {sp.days}d · active", "to": sp.is_active})
        for a in body.services:
            if await db.fetch_val(conn, "UPDATE ads.marketing_services SET is_active = :v WHERE key = :k AND is_active <> :v RETURNING 1",
                                  {"k": a.key, "v": a.is_active}):
                changes.append({"what": f"{a.key} · active", "to": a.is_active})
        if body.discounts:
            for area in AREAS:
                d: Discount | None = getattr(body.discounts, area)
                if d is None:
                    continue
                before = await _discount(conn, area)
                until = d.until.isoformat() if d.until else None
                if before["pct"] != d.pct:
                    await _set_setting(conn, f"{area}.launch_discount_pct", d.pct, f"Launch discount on {area}, percent (0 = off)")
                    changes.append({"what": f"{area} discount %", "from": before["pct"], "to": d.pct})
                if (before["until"] or None) != until:
                    await _set_setting(conn, f"{area}.launch_discount_until", until, f"Last moment the {area} launch discount applies")
                    changes.append({"what": f"{area} discount until", "from": before["until"], "to": until})
            if body.discounts.allow_stacking is not None:
                cur = str(await setting(conn, "promotions.allow_discount_stacking", False)).lower() == "true"
                if cur != body.discounts.allow_stacking:
                    await _set_setting(conn, "promotions.allow_discount_stacking", body.discounts.allow_stacking,
                                       "Add the launch discount on top of other discounts")
                    changes.append({"what": "discount stacking", "from": cur, "to": body.discounts.allow_stacking})
        if changes:
            await audit(conn, ctx, action="pricing.update", target_type="pricing", target_id=None, after={"changes": changes})
        out = await snapshot(conn, ctx.actor.locale)
    return {**out, "saved": len(changes)}
