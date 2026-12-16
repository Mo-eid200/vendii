"""Social sign-in checks (ID token, redirects, PKCE) and the masked phone number."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.modules.identity import oauth  # noqa: E402
from vendii.modules.profiles.service import mask_phone  # noqa: E402

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWKS = {"keys": [{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())), "kid": "k1", "alg": "RS256"}]}
ISS = "https://accounts.google.com"


def token(**over):
    now = int(time.time())
    claims = {"iss": ISS, "aud": "client-1", "sub": "123", "iat": now, "exp": now + 600, "nonce": "n-1",
              "email": "Ana@Example.com", "email_verified": True, "name": "Ana"} | over
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})


def verify(tok, **kw):
    args = {"jwks": JWKS, "audience": "client-1", "issuer": oauth.ENDPOINTS["google"].issuer, "nonce": "n-1"} | kw
    return oauth.verify_id_token(tok, **args)


def test_valid_google_token_gives_a_verified_profile() -> None:
    prof = oauth.profile_from("google", verify(token()))
    assert (prof.subject, prof.email, prof.email_verified, prof.name) == ("123", "ana@example.com", True, "Ana")


@pytest.mark.parametrize(("over", "code"), [
    ({"aud": "someone-else"}, "bad_token"),
    ({"exp": int(time.time()) - 3600}, "bad_token"),
    ({"iss": "https://evil.example"}, "bad_issuer"),
    ({"nonce": "replayed"}, "bad_nonce"),
])
def test_tampered_tokens_are_refused(over, code) -> None:
    with pytest.raises(oauth.OAuthError) as e:
        verify(token(**over))
    assert e.value.code == code


def test_token_signed_by_another_key_is_refused() -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode({"iss": ISS, "aud": "client-1", "sub": "1", "iat": int(time.time()),
                         "exp": int(time.time()) + 60, "nonce": "n-1"}, other, algorithm="RS256", headers={"kid": "k1"})
    with pytest.raises(oauth.OAuthError):
        verify(forged)


def test_unsigned_token_is_refused() -> None:
    none = jwt.encode({"iss": ISS, "aud": "client-1", "sub": "1", "nonce": "n-1"}, None, algorithm="none")
    with pytest.raises(oauth.OAuthError):
        verify(none)


def test_microsoft_issuer_must_be_a_tenant_and_email_is_never_trusted() -> None:
    iss = "https://login.microsoftonline.com/9188040d-6c67-4c5b-b112-36a304b66dad/v2.0"
    claims = verify(token(iss=iss), issuer=oauth.ENDPOINTS["microsoft"].issuer)
    assert oauth.profile_from("microsoft", claims).email_verified is False
    with pytest.raises(oauth.OAuthError):
        verify(token(iss="https://login.microsoftonline.com/evil/v2.0"), issuer=oauth.ENDPOINTS["microsoft"].issuer)


def test_apple_name_comes_from_the_form_post() -> None:
    claims = {"sub": "a1", "email": "x@privaterelay.appleid.com", "email_verified": "true"}
    prof = oauth.profile_from("apple", claims, {"name": {"firstName": "Arta", "lastName": "Hoxha"}})
    assert (prof.name, prof.email_verified) == ("Arta Hoxha", True)


@pytest.mark.parametrize(("raw", "out"), [
    ("/account", "/account"), ("//evil.com", "/"), ("https://evil.com", "/"), ("/\\evil.com", "/"), (None, "/"), ("", "/"),
])
def test_next_is_always_a_local_path(raw, out) -> None:
    assert oauth.safe_next(raw) == out


def test_authorize_url_uses_pkce_and_nonce() -> None:
    settings = Settings.model_construct(public_api_url="https://api.vendii.test", google_client_id="client-1",
                                        apple_client_id="com.vendii.web", microsoft_client_id="ms-1")
    verifier, challenge = oauth.pkce_pair()
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = parse_qs(urlparse(oauth.authorize_url(settings, "google", state="s", nonce="n", challenge=challenge,
                                              locale="ar")).query)
    assert q["code_challenge_method"] == ["S256"] and q["nonce"] == ["n"] and q["state"] == ["s"]
    assert q["redirect_uri"] == ["https://api.vendii.test/v1/auth/oauth/google/callback"]
    apple = parse_qs(urlparse(oauth.authorize_url(settings, "apple", state="s", nonce="n", challenge=challenge,
                                                  locale="en")).query)
    assert apple["response_mode"] == ["form_post"]


def test_providers_appear_only_when_configured() -> None:
    assert oauth.enabled(Settings.model_construct()) == []
    s = Settings.model_construct(google_client_id="g", google_client_secret=__import__("pydantic").SecretStr("x"))
    assert oauth.enabled(s) == ["google"]


def test_apple_client_secret_is_an_es256_jwt() -> None:
    from cryptography.hazmat.primitives import serialization

    k = ec.generate_private_key(ec.SECP256R1())
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()).decode()
    from pydantic import SecretStr

    s = Settings.model_construct(apple_team_id="TEAM", apple_client_id="com.vendii.web", apple_key_id="KID",
                                 apple_private_key=SecretStr(pem))
    tok = oauth.apple_client_secret(s, now=1_700_000_000)
    assert jwt.get_unverified_header(tok)["kid"] == "KID"
    claims = jwt.decode(tok, k.public_key(), algorithms=["ES256"], audience="https://appleid.apple.com",
                        options={"verify_exp": False})
    assert claims["iss"] == "TEAM" and claims["sub"] == "com.vendii.web"


@pytest.mark.parametrize(("raw", "masked"), [
    ("+355691234567", "+35569 ••• ••67"),
    ("+393401234567", "+39340 ••• ••67"),
    ("+12025550199", "+1202 ••• ••99"),
    ("+3551234", "+•••••••"),
])
def test_phone_numbers_are_masked(raw, masked) -> None:
    assert mask_phone(raw) == masked
    assert re.sub(r"\D", "", mask_phone(raw)) != re.sub(r"\D", "", raw)


def test_a_sign_in_must_finish_in_the_browser_that_started_it() -> None:
    data = {"p": "google", "link": None, "b": oauth.browser_tag("cookie-1")}
    oauth.check_browser(data, "cookie-1")
    for cookie in (None, "", "someone-else"):
        with pytest.raises(oauth.OAuthError):
            oauth.check_browser(data, cookie)
    with pytest.raises(oauth.OAuthError):  # a state without a browser tag can't be finished either
        oauth.check_browser({"p": "google", "link": None, "b": None}, "cookie-1")
    # connecting a provider to a signed-in account is tied to that user, not to a cookie
    oauth.check_browser({"p": "google", "link": "00000000-0000-7000-8000-000000000001", "b": None}, None)


def test_sign_in_start_sets_the_browser_cookie_on_the_api_host(monkeypatch) -> None:
    import asyncio

    from vendii.modules.identity import router

    async def fake_start(settings, p, **kw):
        assert kw["browser"]
        return "https://accounts.google.com/o/oauth2/v2/auth?x=1"

    monkeypatch.setattr(oauth, "start", fake_start)
    settings = Settings.model_construct(public_api_url="https://api.vendii.test", public_web_url="https://vendii.test")
    first = asyncio.run(router.oauth_start("google", settings, next="/account", locale="en"))
    assert first.headers["location"] == "https://api.vendii.test/v1/auth/oauth/google/start?next=%2Faccount&locale=en&hop=1"
    assert "set-cookie" not in first.headers
    second = asyncio.run(router.oauth_start("google", settings, next="/account", locale="en", hop=1))
    assert second.headers["location"].startswith("https://accounts.google.com/")
    cookie = second.headers["set-cookie"]
    assert cookie.startswith(f"{oauth.BROWSER_COOKIE}=") and "HttpOnly" in cookie and "Secure" in cookie
    assert "SameSite=none" in cookie and "Path=/v1/auth/oauth" in cookie


def test_whatsapp_codes_are_offered_only_when_the_cloud_api_is_set_up() -> None:
    from pydantic import SecretStr

    from vendii.config import Settings
    from vendii.modules.notify.channels import whatsapp_ready

    assert whatsapp_ready(Settings(env="prod")) is False
    assert whatsapp_ready(Settings(env="prod", whatsapp_token=SecretStr("t"), whatsapp_phone_number_id="1")) is True
    assert whatsapp_ready(Settings(env="dev")) is True  # dev prints the code instead of sending it


def test_asking_for_a_whatsapp_code_when_it_is_not_set_up_is_a_clear_answer_not_a_crash(monkeypatch) -> None:
    import asyncio

    import pytest

    from vendii.config import Settings
    from vendii.core.context import Actor, RequestContext
    from vendii.core.errors import NotAvailable
    from vendii.modules.identity import schemas as s
    from vendii.modules.identity import service

    async def no_limit(*a, **k):
        return None

    async def same(ctx, phone):
        return "+355691234567"

    monkeypatch.setattr(service, "rate_limit", no_limit)
    monkeypatch.setattr(service, "normalize_for", same)
    ctx = RequestContext(actor=Actor(kind="user"), trace_id="t", country="AL")
    body = s.OtpRequestIn(channel="whatsapp", destination="0691234567", purpose="login")
    with pytest.raises(NotAvailable) as exc:
        asyncio.run(service.request_otp(Settings(env="prod"), ctx, body))
    assert exc.value.code == "whatsapp_unavailable"
