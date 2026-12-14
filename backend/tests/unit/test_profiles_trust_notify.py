"""Pure logic added for multi-country, trust, notifications and profiles."""

from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal

import pytest
from PIL import Image
from pydantic import ValidationError

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.core import security  # noqa: E402
from vendii.core.country import CountryInfo, pick_country  # noqa: E402
from vendii.core.phone import normalize_phone  # noqa: E402
from vendii.modules.admin.countries import convert  # noqa: E402
from vendii.modules.geo.fx import rates_to_eur  # noqa: E402
from vendii.modules.media.processing import process  # noqa: E402
from vendii.modules.notify.channels import whatsapp_otp_payload  # noqa: E402
from vendii.modules.notify.templates import render  # noqa: E402
from vendii.modules.profiles import schemas as ps  # noqa: E402
from vendii.modules.profiles.service import completeness, cover_set, image_set, open_now  # noqa: E402
from vendii.modules.trust.engine import Facts, compute  # noqa: E402
from vendii.modules.trust.service import duplicate_probability  # noqa: E402


def _country(code: str, active: bool = True) -> CountryInfo:
    return CountryInfo(code, "EUR", "en", ("en",), "+383", "0", "m2", "km", "Europe/Belgrade", active,
                       "live" if active else "draft", None, 1800, None)


# --- countries, phones, money --------------------------------------------------------------------------------

def test_pick_country_prefers_first_active_candidate() -> None:
    known = {"AL": _country("AL"), "XK": _country("XK"), "MK": _country("MK", active=False)}
    assert pick_country(["mk", "xk"], known, "AL") == "XK"
    assert pick_country([None, "zz"], known, "AL") == "AL"
    assert pick_country([" xk "], known, "AL") == "XK"


@pytest.mark.parametrize(("raw", "prefix", "want"), [
    ("069 123 4567", "+355", "+355691234567"),
    ("044 123 456", "+383", "+38344123456"),
    ("+39 333 1234567", "+355", "+393331234567"),
    ("0039 333 1234567", "+355", "+393331234567"),
])
def test_normalize_phone_uses_country_prefix(raw: str, prefix: str, want: str) -> None:
    assert normalize_phone(raw, prefix) == want


def test_fx_rates_invert_and_skip_missing() -> None:
    rates = rates_to_eur({"rates": {"ALL": 100, "USD": 1.25, "MKD": 0}}, {"ALL", "USD", "MKD", "EUR"})
    assert rates == {"ALL": Decimal("0.01"), "USD": Decimal("0.8")}


def test_convert_rounds_to_nice_numbers() -> None:
    assert convert(None, Decimal(2)) is None
    assert convert(123_456, Decimal("1")) == 123_500
    assert convert(1_234, Decimal("1")) == 1_230
    assert convert(99, Decimal("1")) == 99


# --- security ------------------------------------------------------------------------------------------------

def test_totp_round_trip_and_replay_guard() -> None:
    secret = security.new_totp_secret()
    now = 1_700_000_000.0
    step = int(now // 30)
    code = security.totp(secret, step)
    ok = security.verify_totp(secret, code, now=now)
    assert ok
    assert not security.verify_totp(secret, "000000" if code != "000000" else "111111", now=now)
    assert "otpauth://totp/" in security.otpauth_uri(secret, "owner@vendii.al")
    codes = security.new_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10


# --- notifications ------------------------------------------------------------------------------------------

def test_whatsapp_authentication_template_carries_code_twice() -> None:
    p = whatsapp_otp_payload(phone="+355691234567", code="482913", template="vendii_otp", language="sq")
    assert p["messaging_product"] == "whatsapp" and p["to"] in {"355691234567", "+355691234567"}
    comps = p["template"]["components"]
    body = next(c for c in comps if c["type"] == "body")
    button = next(c for c in comps if c["type"] == "button")
    assert body["parameters"][0]["text"] == "482913"
    assert button["sub_type"] == "url" and str(button["index"]) == "0"
    assert button["parameters"][0]["text"] == "482913"


def test_email_templates_escape_and_fall_back_to_english() -> None:
    mail = render("new_message", "zz", {"name": "<b>Ana</b>", "listing": "Flat"}, cta_url="https://vendii.al/inbox")
    assert "<b>Ana</b>" not in mail.html
    assert "https://vendii.al/inbox" in mail.html
    assert mail.subject and mail.text


# --- trust --------------------------------------------------------------------------------------------------

def test_trust_rewards_verification_history_and_speed() -> None:
    new = compute(Facts())
    good = compute(Facts(phone_verified=True, email_verified=True, identity_verified=True, account_age_days=400,
                         completed_deals=12, review_count=9, review_avg=4.8, conversations_received=40,
                         conversations_answered=39, median_response_minutes=12))
    assert 0 <= new.score < good.score <= 100
    assert {"phone_verified", "id_verified", "fast_responder"} <= set(good.badges)
    flagged = compute(Facts(phone_verified=True, actioned_reports=3, reused_photo_signals=4))
    assert flagged.score < compute(Facts(phone_verified=True)).score


def test_duplicate_probability_is_explainable() -> None:
    a = {"title": "Apartament 2+1 Bllok", "price_eur_minor": 12_000_000, "location_id": 1,
         "attributes": {"bedrooms": 2, "area_m2": 85}}
    b = {"title": "Apartament 2+1 ne Bllok", "price_eur_minor": 12_100_000, "location_id": 1,
         "attributes": {"bedrooms": 2, "area_m2": 86}}
    high, why = duplicate_probability(a, b, image_matches=3, distance_m=20)
    low, _ = duplicate_probability(a, {"title": "Golf 7", "attributes": {"make": "vw"}}, image_matches=0, distance_m=None)
    assert high >= 80 > low
    assert why["image_matches"] == 3 and why["geo_m"] == 20


# --- profiles -----------------------------------------------------------------------------------------------

def _png(w: int, h: int, mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, (w, h), (40, 70, 200, 255) if mode == "RGBA" else (40, 70, 200)).save(out, format="PNG")
    return out.getvalue()


def test_avatar_logo_and_cover_variants() -> None:
    avatar = {v.name: v for v in process(_png(900, 600), "avatar").variants}
    assert (avatar["square_256"].width, avatar["square_256"].height) == (256, 256)
    logo = {v.name: v for v in process(_png(1200, 300, "RGBA"), "logo").variants}
    img = Image.open(io.BytesIO(logo["square_512"].data))
    assert img.size == (512, 512) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] == 0          # wide logo padded, not cropped
    cover = {v.name: v for v in process(_png(2400, 1600), "cover").variants}
    assert (cover["cover_1920"].width, cover["cover_1920"].height) == (1920, 640)
    listing = {v.name for v in process(_png(800, 600)).variants}
    assert not any(n.startswith(("square_", "cover_")) for n in listing)


def test_image_urls() -> None:
    imgs = image_set("https://cdn.vendii.al/", {"square_96": "a/96.webp", "square_512": "a/512.webp"})
    assert imgs.small == "https://cdn.vendii.al/a/96.webp" and imgs.medium is None
    assert cover_set("https://cdn", {}).large is None


def test_open_now() -> None:
    hours = {"mon": [["09:00", "13:00"], ["15:00", "19:00"]]}
    monday = datetime(2026, 12, 7, 10, 30)
    assert open_now(hours, monday) is True
    assert open_now(hours, monday.replace(hour=14)) is False
    assert open_now(hours, datetime(2026, 12, 8, 10, 0)) is False
    assert open_now({}, monday) is None


def test_completeness_differs_by_seller_type() -> None:
    person = completeness({"seller_type": "private"})
    assert person.percent == 0 and person.missing[0] == "add_photo"
    shop = completeness({"seller_type": "dealership", "avatar_media_id": "x", "phone_verified": True,
                         "email_verified": True, "bio": "x" * 50, "handle": "auto-tirana", "languages": ["sq"]})
    assert "add_logo" not in shop.missing and "add_address" in shop.missing
    broker = completeness({"seller_type": "broker"})
    assert "add_license" in broker.missing


def test_profile_patch_validation() -> None:
    ok = ps.ProfilePatch(handle="auto-tirana", opening_hours={"mon": [["09:00", "18:00"]]},
                         social_links={"instagram": "https://instagram.com/autotirana"})
    assert ok.handle == "auto-tirana"
    for bad in ({"handle": "Auto Tirana"}, {"opening_hours": {"monday": [["09:00", "18:00"]]}},
                {"opening_hours": {"mon": [["18:00", "09:00"]]}}, {"social_links": {"myspace": "https://x.y"}}):
        with pytest.raises(ValidationError):
            ps.ProfilePatch(**bad)  # type: ignore[arg-type]


@pytest.mark.parametrize(("url", "ok"), [
    ("https://fcm.googleapis.com/fcm/send/abc", True),
    ("https://updates.push.services.mozilla.com/wpush/v2/abc", True),
    ("https://web.push.apple.com/QH-abc", True),
    ("https://wns2-db5p.notify.windows.com/w/?token=abc", True),
    ("http://fcm.googleapis.com/fcm/send/abc", False),
    ("https://fcm.googleapis.com:8443/x", False),
    ("https://user@fcm.googleapis.com/x", False),
    ("https://evilfcm.googleapis.com.attacker.test/x", False),
    ("https://169.254.169.254/latest/meta-data", False),
    ("https://internal.vendii.test/admin", False),
])
def test_web_push_goes_only_to_the_browsers_push_services(url: str, ok: bool) -> None:
    from vendii.modules.notify.push import is_push_service

    assert is_push_service(url) is ok
