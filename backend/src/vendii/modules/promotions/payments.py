"""Payment providers for promotion orders.

* test   — no money moves; the seller presses "Pay (test)". On the live site only staff may use it, and only while
  the owner keeps payments.allow_test_in_production on; everyone else is told payments are not available yet.
* stripe — Stripe Checkout (hosted page). Needs VENDII_STRIPE_SECRET_KEY and the webhook secret.
* 2checkout — 2Checkout (Verifone) ConvertPlus hosted checkout with a signed buy-link; paid orders are confirmed by
  the IPN at /v1/payments/2checkout/ipn (signature checked, amount re-checked) — the same setup as OpenQCore.
Add more providers (Paysera, PayPal, a local bank's gateway) by implementing `start()` and the webhook.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import Any

from vendii.config import Settings
from vendii.core.context import Actor
from vendii.core.errors import NotAvailable, UpstreamFailed, ValidationFailed

STRIPE_API = "https://api.stripe.com/v1"
SIGNATURE_TOLERANCE_S = 300


@dataclass
class Started:
    provider: str
    provider_ref: str | None
    redirect_url: str | None     # None → the page shows the test-payment button


PAYMENTS_UNAVAILABLE = "payments_unavailable"


def payments_unavailable() -> NotAvailable:
    return NotAvailable("online payments are not available yet — please try again soon", code=PAYMENTS_UNAVAILABLE)


async def payments_open(settings: Settings, provider: str, actor: Actor | None) -> bool:
    """Can this person pay right now? The same answer start() would give, without starting anything, so pages
    show the paid options only when a payment can really go through."""
    if provider == "test":
        from vendii.core.platform_settings import test_payments_allowed

        return await test_payments_allowed(settings.is_prod, actor)
    if provider == "stripe":
        return bool(settings.stripe_secret_key.get_secret_value() and settings.stripe_webhook_secret.get_secret_value())
    if provider == "2checkout":
        return bool(settings.twocheckout_merchant_code and settings.twocheckout_buy_link_secret.get_secret_value()
                    and settings.twocheckout_secret_key.get_secret_value())
    return False


async def start(settings: Settings, provider: str, *, order: dict[str, Any], success_url: str,
                cancel_url: str, actor: Actor | None = None) -> Started:
    """Fails closed: with no working gateway the checkout is refused before anything is sold."""
    if provider == "test":
        from vendii.core.platform_settings import test_payments_allowed

        if not await test_payments_allowed(settings.is_prod, actor):
            raise payments_unavailable()
        return Started("test", None, None)
    if provider == "stripe":
        return await _stripe_checkout(settings, order, success_url, cancel_url)
    if provider == "2checkout":
        return two_checkout_link(settings, order, success_url)
    raise payments_unavailable()


async def _stripe_checkout(settings: Settings, order: dict[str, Any], success_url: str, cancel_url: str) -> Started:
    import httpx

    key = settings.stripe_secret_key.get_secret_value()
    if not key or not settings.stripe_webhook_secret.get_secret_value():
        raise payments_unavailable()  # a payment we could never confirm must not be taken
    form = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": str(order["id"]),
        "metadata[order_id]": str(order["id"]),
        "metadata[kind]": str(order.get("kind") or "promotion"),
        # Copied onto the charge so refunds and disputes can find the order again.
        "payment_intent_data[metadata][order_id]": str(order["id"]),
        "payment_intent_data[metadata][kind]": str(order.get("kind") or "promotion"),
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": order["currency"].lower(),
        "line_items[0][price_data][unit_amount]": str(order["total"]),
        "line_items[0][price_data][product_data][name]": order.get("label") or f"VENDII promotion {order['public_code']}",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        resp = await client.post(f"{STRIPE_API}/checkout/sessions", data=form, auth=(key, ""),
                                 headers={"Idempotency-Key": f"vendii-order-{order['id']}"})
    if resp.status_code >= 300:
        raise UpstreamFailed("the payment page could not be opened — try again", code="provider_failed")
    body = resp.json()
    return Started("stripe", body.get("id"), body.get("url"))


def verify_stripe_signature(payload: bytes, header: str, secret: str, *, now: float | None = None) -> None:
    """Stripe-Signature: t=<unix>,v1=<hex hmac-sha256 of "t.payload">. Raises if invalid or stale.
    With no secret configured every webhook is refused: an empty key would let anyone sign one."""
    if not secret:
        raise NotAvailable("Stripe is not configured", code="provider_unavailable")
    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        ts = int(parts["t"][0])
    except (KeyError, ValueError) as exc:
        raise ValidationFailed("bad signature header", code="bad_signature") from exc
    if abs((now or time.time()) - ts) > SIGNATURE_TOLERANCE_S:
        raise ValidationFailed("stale signature", code="bad_signature")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", [])):
        raise ValidationFailed("signature mismatch", code="bad_signature")


# ---------------------------------------------------------------- 2Checkout (Verifone)

TCO_BUY_URL = "https://secure.2checkout.com/checkout/buy/"
# ConvertPlus parameters that are part of the buy-link signature when present.
_TCO_SIGNED = {"return-url", "return-type", "expiration", "order-ext-ref", "customer-ref", "customer-ext-ref", "currency",
               "prod", "price", "qty", "tangible", "type", "opt", "description", "recurrence", "duration",
               "renewal-price", "item-ext-ref"}
_TCO_SIGNATURE_FIELDS = {"HASH", "SIGNATURE_SHA2_256", "SIGNATURE_SHA3_256"}


def _length_prefixed(values: list[str]) -> str:
    """2Checkout's HMAC source: every value prefixed by its UTF-8 byte length."""
    return "".join(f"{len((v or '').encode())}{v or ''}" for v in values)


def tco_ref(kind: str, order_id: Any) -> str:
    return f"k={kind}|o={order_id}"


def tco_parse_ref(ref: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (ref or "").split("|"):
        k, sep, v = part.partition("=")
        if sep:
            out[k] = v
    return out


def two_checkout_link(settings: Settings, order: dict[str, Any], success_url: str, *, now: float | None = None) -> Started:
    """A signed ConvertPlus buy-link for one dynamic product: the signature locks the price, currency and our order
    reference, and the link stops working after an hour. The IPN still re-checks the amount before anything starts."""
    from vendii.core.money import minor_units

    merchant = settings.twocheckout_merchant_code
    secret = settings.twocheckout_buy_link_secret.get_secret_value()
    if not merchant or not secret or not settings.twocheckout_secret_key.get_secret_value():
        raise payments_unavailable()  # without the IPN key a paid order could never be confirmed
    currency = str(order["currency"]).upper()
    exp = minor_units(currency)
    price = f"{int(order['total']) / (10 ** exp):.{exp}f}"
    ref = tco_ref(str(order.get("kind") or "promotion"), order["id"])
    params: dict[str, str] = {
        "merchant": merchant, "dynamic": "1", "type": "PRODUCT",
        "prod": str(order.get("label") or f"VENDII promotion {order.get('public_code', '')}")[:100],
        "price": price, "currency": currency, "qty": "1", "tpl": "default",
        "return-type": "redirect", "return-url": success_url, "order-ext-ref": ref,
        "expiration": str(int(now or time.time()) + 3600),
    }
    if order.get("email"):
        params["email"] = str(order["email"])
    if settings.twocheckout_test_orders:
        params["test"] = "1"
    signed = [params[k] for k in sorted(params) if k in _TCO_SIGNED and params[k] != ""]
    params["signature"] = hmac.new(secret.encode(), _length_prefixed(signed).encode(), hashlib.sha256).hexdigest()
    from urllib.parse import urlencode

    return Started("2checkout", ref, f"{TCO_BUY_URL}?{urlencode(params)}")


def tco_first(items: list[tuple[str, str]], *keys: str) -> str:
    """First non-empty value of any key (array fields arrive as KEY[] or KEY[0])."""
    wanted = {w for k in keys for w in (k, f"{k}[]", f"{k}[0]")}
    return next((v for k, v in items if k in wanted and v not in (None, "")), "")


def verify_tco_ipn(items: list[tuple[str, str]], secret: str) -> None:
    """Every received value in order (signature fields left out), length-prefixed, HMAC-SHA256 (or SHA3-256) with
    the account secret key must equal SIGNATURE_SHA2_256 (or SIGNATURE_SHA3_256)."""
    if not secret:
        raise NotAvailable("2Checkout is not configured", code="provider_unavailable")
    source = _length_prefixed([v for k, v in items if k.split("[")[0] not in _TCO_SIGNATURE_FIELDS]).encode()
    sha2 = tco_first(items, "SIGNATURE_SHA2_256")
    sha3 = tco_first(items, "SIGNATURE_SHA3_256")
    if sha2:
        ok = hmac.compare_digest(hmac.new(secret.encode(), source, hashlib.sha256).hexdigest(), sha2.lower())
    elif sha3:
        ok = hmac.compare_digest(hmac.new(secret.encode(), source, hashlib.sha3_256).hexdigest(), sha3.lower())
    else:
        ok = False
    if not ok:
        raise ValidationFailed("signature mismatch", code="bad_signature")


def tco_receipt(items: list[tuple[str, str]], secret: str, *, date: str | None = None) -> str:
    """The read receipt 2Checkout waits for (otherwise it keeps re-sending the IPN)."""
    from datetime import UTC, datetime

    date = date or datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    source = _length_prefixed([tco_first(items, "IPN_PID"), tco_first(items, "IPN_PNAME"), tco_first(items, "IPN_DATE"), date])
    digest = hmac.new(secret.encode(), source.encode(), hashlib.sha256).hexdigest()
    return f'<sig algo="sha256" date="{date}">{digest}</sig>'
