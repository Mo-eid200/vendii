"""Who a social sign-in lands on: never someone else's account through an unverified email."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict  # noqa: E402
from vendii.modules.identity import oauth  # noqa: E402

ANA = uuid.UUID("00000000-0000-7000-8000-0000000a0001")
CTX = RequestContext(actor=Actor(kind="user"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""INSERT INTO identity.users (id, email) VALUES ('{ANA}', 'ana@vendii.test');
                 INSERT INTO identity.accounts (kind, user_id, display_name, country_code)
                 VALUES ('individual', '{ANA}', 'Ana', 'AL');""")
    yield sess
    sess.rollback()
    sess.close()


def prof(provider="google", sub="g-1", email="ana@vendii.test", verified=True):
    return oauth.Profile(provider, sub, email, verified, "Ana B")


def test_verified_email_links_to_the_existing_user_and_then_signs_in_by_subject(s) -> None:
    assert run(oauth.link_or_create(None, CTX, prof(), "en")) == ANA
    assert run(oauth.link_or_create(None, CTX, prof(email="changed@x.test"), "en")) == ANA
    assert s.run(f"SELECT count(*) FROM identity.auth_identities WHERE user_id = '{ANA}'") == "1"


def test_unverified_email_never_takes_over_an_account(s) -> None:
    with pytest.raises(Conflict) as e:
        run(oauth.link_or_create(None, CTX, prof(provider="microsoft", sub="m-1", verified=False), "en"))
    assert e.value.code == "email_exists"


def test_new_person_gets_a_new_user_with_an_account(s) -> None:
    uid = run(oauth.link_or_create(None, CTX, prof(sub="g-2", email="new@vendii.test"), "ar"))
    assert uid != ANA
    assert s.run(f"SELECT display_name FROM identity.accounts WHERE user_id = '{uid}'") == "Ana B"
    assert s.run(f"SELECT email_verified_at IS NOT NULL FROM identity.users WHERE id = '{uid}'") == "t"


def test_connecting_an_identity_owned_by_someone_else_is_refused(s) -> None:
    run(oauth.link_or_create(None, CTX, prof(sub="g-3", email="bob@vendii.test"), "en"))
    with pytest.raises(Conflict):
        run(oauth.attach(None, CTX, prof(sub="g-3"), ANA))


def test_linking_an_unverified_signup_clears_what_someone_else_set_up(s) -> None:
    """Pre-registration: someone signed up with Ana's address before her, with their own password, phone and
    authenticator. When Google confirms the address is Ana's, none of that keeps working."""
    s.run(f"""UPDATE identity.users SET password_hash = 'attacker', phone_e164 = '+355690000001',
                   phone_verified_at = now(), mfa_enabled = true WHERE id = '{ANA}';
              INSERT INTO identity.auth_identities (user_id, provider, provider_subject, email)
                VALUES ('{ANA}', 'microsoft', 'm-attacker', 'other@x.test');
              INSERT INTO identity.refresh_tokens (user_id, token_hash, family_id, expires_at)
                VALUES ('{ANA}', 'h-attacker', gen_random_uuid(), now() + interval '30 days');""")
    assert run(oauth.link_or_create(None, CTX, prof(), "en")) == ANA
    row = s.run(f"SELECT concat_ws('|', coalesce(password_hash, '-'), coalesce(phone_e164, '-'), mfa_enabled, "
                f"email_verified_at IS NOT NULL) FROM identity.users WHERE id = '{ANA}'")
    assert row == "-|-|f|t"
    assert s.run(f"SELECT string_agg(provider, ',') FROM identity.auth_identities WHERE user_id = '{ANA}'") == "google"
    assert s.run(f"SELECT count(*) FROM identity.refresh_tokens WHERE user_id = '{ANA}' AND revoked_at IS NULL") == "0"


def test_a_verified_account_keeps_its_password_when_google_is_linked(s) -> None:
    s.run(f"UPDATE identity.users SET password_hash = 'mine', email_verified_at = now() WHERE id = '{ANA}';")
    assert run(oauth.link_or_create(None, CTX, prof(sub="g-9"), "en")) == ANA
    assert s.run(f"SELECT password_hash FROM identity.users WHERE id = '{ANA}'") == "mine"
