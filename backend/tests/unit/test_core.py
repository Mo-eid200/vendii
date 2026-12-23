from __future__ import annotations

import itertools
import time
import uuid
from decimal import Decimal

import jwt
import pytest

from vendii.core import i18n, ids, security
from vendii.core.money import Money, MoneyError, parse_human_amount

# --- ids -----------------------------------------------------------------------------------------

def test_uuid7_layout_and_order():
    a = ids.uuid7()
    assert a.version == 7 and a.variant == uuid.RFC_4122
    assert abs(ids.uuid7_time_ms(a) - time.time_ns() // 1_000_000) < 1000
    seq = [ids.uuid7() for _ in range(5000)]
    out_of_order = sum(1 for x, y in itertools.pairwise(seq) if y <= x)
    assert out_of_order < 25  # only same-microsecond ties may fall either way


def test_uuid7_sub_ms_precision_orders_within_a_millisecond():
    base = 1_760_000_000_000_000_000
    assert ids.uuid7(base + 100_000) < ids.uuid7(base + 900_000)


def test_codes():
    code = ids.random_code(8)
    assert len(code) == 8 and set(code) <= set(ids.CROCKFORD)
    assert ids.normalize_code(" re8k-2qxo ") == "RE8K2QX0"


# --- money ---------------------------------------------------------------------------------------

def test_money_basics():
    m = Money.from_major("1499.995", "EUR")
    assert m == Money(150000, "EUR")  # banker's rounding to the even cent
    assert Money(10000, "EUR").percent_bps(250) == Money(250, "EUR")
    assert [s.amount for s in Money(100, "EUR").allocate([1, 1, 1])] == [34, 33, 33]
    with pytest.raises(MoneyError):
        Money(1, "EUR") + Money(1, "ALL")
    with pytest.raises(MoneyError):
        Money(1.5, "EUR")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("150.000 €", Decimal(150000)),
        ("150,000", Decimal(150000)),
        ("1.250.000", Decimal(1250000)),
        ("150k", Decimal(150000)),
        ("1.2m", Decimal(1200000)),
        ("85 mije", Decimal(85000)),
        ("price 99,50", Decimal("99.50")),
        ("12.5", Decimal("12.5")),
        ("no numbers", None),
    ],
)
def test_parse_human_amount(text, expected):
    assert parse_human_amount(text) == expected


# --- i18n ----------------------------------------------------------------------------------------

def test_label_fallback():
    label = {"en": "Apartments", "sq": "Apartamente"}
    assert i18n.pick(label, "sq-AL") == "Apartamente"
    assert i18n.pick(label, "ar") == "Apartments"
    assert i18n.pick({"it": "Solo"}, "ar") == "Solo"
    assert i18n.pick(None, "en") == ""


def test_negotiate_accept_language():
    assert i18n.negotiate("sq-AL,sq;q=0.9,en;q=0.8") == "sq"
    assert i18n.negotiate("fr-FR, ar;q=0.5, en;q=0.4") == "ar"
    assert i18n.negotiate("de;q=0, en;q=0.1") == "en"
    assert i18n.negotiate(None) == "en"
    assert i18n.direction("ar") == "rtl" and i18n.direction("sq") == "ltr"


# --- security ------------------------------------------------------------------------------------

SECRET = "x" * 40


def test_access_token_roundtrip_and_rejections():
    uid, acc, fam = ids.uuid7(), ids.uuid7(), ids.uuid7()
    tok = security.issue_access_token(secret=SECRET, issuer="vendii", ttl_s=60, user_id=uid,
                                      account_id=acc, session_family=fam, staff=("moderator",))
    claims = security.decode_access_token(tok, secret=SECRET, issuer="vendii")
    assert (claims.user_id, claims.account_id, claims.staff) == (uid, acc, ("moderator",))
    with pytest.raises(jwt.InvalidSignatureError):
        security.decode_access_token(tok, secret="y" * 40, issuer="vendii")
    old = security.issue_access_token(secret=SECRET, issuer="vendii", ttl_s=60, user_id=uid, account_id=acc,
                                      session_family=fam, now=int(time.time()) - 3600)
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_access_token(old, secret=SECRET, issuer="vendii")
    none_alg = jwt.encode({"sub": str(uid)}, key=None, algorithm="none")
    with pytest.raises(jwt.InvalidTokenError):
        security.decode_access_token(none_alg, secret=SECRET, issuer="vendii")


def test_otp_is_bound_to_challenge():
    c1, c2 = ids.uuid7(), ids.uuid7()
    code = security.new_otp()
    assert len(code) == 6 and code.isdigit()
    h = security.otp_hash("k", c1, code)
    assert security.otp_matches("k", c1, code, h)
    assert not security.otp_matches("k", c2, code, h)


def test_sealed_reservation_amount():
    key = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    sealed = security.seal_amount(key, 12_500_000, context="mandate-1")
    assert b"12500000" not in sealed
    assert security.open_amount(key, sealed, context="mandate-1") == 12_500_000
    with pytest.raises(Exception):
        security.open_amount(key, sealed, context="mandate-2")


def test_opaque_tokens_hash():
    token, digest = security.new_opaque_token()
    assert security.sha256_hex(token) == digest and token not in digest


def test_launch_warnings_point_at_settings_that_are_wrong_on_a_public_server() -> None:
    from vendii.config import Settings

    assert Settings.model_construct(env="dev").launch_warnings() == []
    loose = Settings.model_construct(env="staging", trusted_proxies=0, cookie_secure=False)
    text = " ".join(loose.launch_warnings())
    for name in ("development secrets", "TRUSTED_PROXIES", "MinIO", "PUBLIC_API_URL", "PUBLIC_WEB_URL", "WEB_ORIGINS",
                 "COOKIE_SECURE"):
        assert name in text
    tidy = Settings.model_construct(
        env="prod", trusted_proxies=1, s3_access_key_id="r2-key", public_api_url="https://api.vendii.net",
        public_web_url="https://vendii.net", web_origins=["https://vendii.net"], cookie_secure=True,
    )
    tidy.s3_secret_access_key = tidy.s3_secret_access_key.__class__("r2-secret")
    assert tidy.launch_warnings() == []
