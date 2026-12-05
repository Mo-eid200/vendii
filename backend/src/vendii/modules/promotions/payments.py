"""Payment providers for promotion orders.

* test   — no money moves; the seller presses "Pay (test)". Refused when VENDII_ENV=prod.
* stripe — Stripe Checkout (hosted page). Needs VENDII_STRIPE_SECRET_KEY and the webhook secret.
Add more providers (Paysera, PayPal, a local bank's gateway) by implementing `start()` and the webhook.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import Any

from vendii.config import Settings
from vendii.core.errors import NotAvailable, UpstreamFailed, ValidationFailed

STRIPE_API = "https://api.stripe.com/v1"
SIGNATURE_TOLERANCE_S = 300


@dataclass
class Started:
    provider: str
    provider_ref: str | None
    redirect_url: str | None     # None → the page shows the test-payment button


async def start(settings: Settings, provider: str, *, order: dict[str, Any], success_url: str,
                cancel_url: str) -> Started:
    if provider == "test":
        if settings.is_prod:
            raise NotAvailable("test payments are switched off in production", code="test_payments_off")
        return Started("test", None, None)
    if provider == "stripe":
        return await _stripe_checkout(settings, order, success_url, cancel_url)
    raise NotAvailable(f"payment provider {provider!r} is not set up", code="provider_unavailable")


async def _stripe_checkout(settings: Settings, order: dict[str, Any], success_url: str, cancel_url: str) -> Started:
    import httpx

    key = settings.stripe_secret_key.get_secret_value()
    if not key:
        raise NotAvailable("card payments are not configured yet", code="provider_unavailable")
    form = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": str(order["id"]),
        "metadata[order_id]": str(order["id"]),
        "metadata[kind]": str(order.get("kind") or "promotion"),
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
    """Stripe-Signature: t=<unix>,v1=<hex hmac-sha256 of "t.payload">. Raises if invalid or stale."""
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
