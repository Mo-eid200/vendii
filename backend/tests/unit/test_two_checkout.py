"""2Checkout (Verifone): signed buy-links, IPN signature check and the read receipt."""

from __future__ import annotations

import hashlib
import hmac
from urllib.parse import parse_qsl, urlsplit

import pytest

from vendii.config import Settings
from vendii.core.errors import NotAvailable, ValidationFailed
from vendii.modules.promotions import payments


def _settings(**kw: object) -> Settings:
    return Settings(twocheckout_merchant_code="250000", twocheckout_buy_link_secret="word",  # type: ignore[arg-type]
                    twocheckout_secret_key="key", **kw)  # type: ignore[arg-type]


def _lp(values: list[str]) -> str:
    return "".join(f"{len(v.encode())}{v}" for v in values)


def test_buy_link_locks_price_currency_and_reference() -> None:
    order = {"id": "0190-abc", "total": 1250, "currency": "EUR", "kind": "promotion", "label": "Top · 7 days"}
    started = payments.two_checkout_link(_settings(), order, "https://vendii.net/en/ok", now=1_800_000_000)
    q = dict(parse_qsl(urlsplit(started.redirect_url or "").query))
    assert q["price"] == "12.50" and q["currency"] == "EUR" and q["order-ext-ref"] == "k=promotion|o=0190-abc"
    assert q["expiration"] == str(1_800_000_000 + 3600) and "test" not in q
    signed = [q[k] for k in sorted(q) if k in payments._TCO_SIGNED]
    assert q["signature"] == hmac.new(b"word", _lp(signed).encode(), hashlib.sha256).hexdigest()
    assert payments.tco_parse_ref(q["order-ext-ref"]) == {"k": "promotion", "o": "0190-abc"}


def test_buy_link_needs_keys() -> None:
    with pytest.raises(NotAvailable):
        payments.two_checkout_link(Settings(), {"id": 1, "total": 100, "currency": "EUR"}, "https://x")


def test_test_mode_marks_links() -> None:
    started = payments.two_checkout_link(_settings(twocheckout_test_orders=True), {"id": 1, "total": 100, "currency": "EUR"}, "u")
    assert dict(parse_qsl(urlsplit(started.redirect_url or "").query))["test"] == "1"


def _signed_ipn(fields: list[tuple[str, str]]) -> list[tuple[str, str]]:
    sig = hmac.new(b"key", _lp([v for _, v in fields]).encode(), hashlib.sha256).hexdigest()
    return [*fields, ("SIGNATURE_SHA2_256", sig)]


def test_ipn_signature_is_checked() -> None:
    items = _signed_ipn([("REFNO", "123"), ("ORDERSTATUS", "COMPLETE"), ("IPN_PID[]", "1"), ("IPN_TOTALGENERAL", "12.50")])
    payments.verify_tco_ipn(items, "key")
    with pytest.raises(ValidationFailed):
        payments.verify_tco_ipn([(k, "99.00" if k == "IPN_TOTALGENERAL" else v) for k, v in items], "key")
    with pytest.raises(ValidationFailed):
        payments.verify_tco_ipn(items[:-1], "key")


def test_receipt_format() -> None:
    items = [("IPN_PID[]", "7"), ("IPN_PNAME[]", "Top"), ("IPN_DATE", "20261209120000")]
    r = payments.tco_receipt(items, "key", date="20261209120001")
    digest = hmac.new(b"key", _lp(["7", "Top", "20261209120000", "20261209120001"]).encode(), hashlib.sha256).hexdigest()
    assert r == f'<sig algo="sha256" date="20261209120001">{digest}</sig>'


def test_payments_open_only_when_a_payment_can_go_through() -> None:
    import asyncio

    assert asyncio.run(payments.payments_open(_settings(), "2checkout", None)) is True
    assert asyncio.run(payments.payments_open(Settings(), "2checkout", None)) is False   # keys missing
    assert asyncio.run(payments.payments_open(Settings(), "stripe", None)) is False
    assert asyncio.run(payments.payments_open(_settings(), "paypal", None)) is False     # unknown provider
