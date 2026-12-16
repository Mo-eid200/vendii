"""Staying signed in: a reload that races a refresh must not sign the user out; real token theft still does."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import NotFound, Unauthenticated  # noqa: E402
from vendii.modules.identity import service  # noqa: E402

ANA = uuid.UUID("00000000-0000-7000-8000-0000000b0001")
CTX = RequestContext(actor=Actor(kind="user"), trace_id="t", country="AL")
SETTINGS = Settings()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""INSERT INTO identity.users (id, email) VALUES ('{ANA}', 'ana-rt@vendii.test');
                 INSERT INTO identity.accounts (kind, user_id, display_name, country_code)
                 VALUES ('individual', '{ANA}', 'Ana', 'AL');""")
    yield sess
    sess.rollback()
    sess.close()


async def _first_session() -> str:
    from vendii.core import db

    async with db.transaction(CTX) as conn:
        issued = await service._issue(conn, SETTINGS, ANA)
    return issued.refresh_token


def test_reusing_a_just_rotated_token_continues_the_session(s) -> None:
    first = run(_first_session())
    second = run(service.refresh(SETTINGS, CTX, first))
    # The browser reloaded before it stored `second` and sends `first` again.
    third = run(service.refresh(SETTINGS, CTX, first))
    assert third.refresh_token not in {first, second.refresh_token}
    assert s.run(f"SELECT count(*) FROM identity.refresh_tokens WHERE user_id = '{ANA}' AND revoked_at IS NULL") == "2"


def test_reusing_an_old_rotated_token_ends_the_whole_family(s) -> None:
    first = run(_first_session())
    run(service.refresh(SETTINGS, CTX, first))
    s.run(f"UPDATE identity.refresh_tokens SET revoked_at = now() - interval '10 minutes' "
          f"WHERE user_id = '{ANA}' AND revoked_at IS NOT NULL")
    with pytest.raises(Unauthenticated) as e:
        run(service.refresh(SETTINGS, CTX, first))
    assert e.value.code == "session_reused"
    assert s.run(f"SELECT count(*) FROM identity.refresh_tokens WHERE user_id = '{ANA}' AND revoked_at IS NULL") == "0"


# ---------------------------------------------------------------- password reset

def _reset_code(s, channel: str, dest: str) -> service.s.OtpVerifyIn:
    from vendii.core import security

    cid = uuid.uuid4()
    code = "123456"
    h = security.otp_hash(SETTINGS.otp_hmac_key.get_secret_value(), cid, code)
    s.run(f"INSERT INTO identity.otp_challenges (id, channel, destination, purpose, code_hash, expires_at) "
          f"VALUES ('{cid}', '{channel}', '{dest}', 'reset_password', '{h}', now() + interval '5 minutes')")
    return service.s.OtpVerifyIn(challenge_id=cid, code=code, new_password="a-new-long-password")


def test_a_password_reset_ends_every_other_session(s) -> None:
    run(_first_session())
    out = run(service.verify_otp(SETTINGS, CTX, _reset_code(s, "email", "ana-rt@vendii.test")))
    assert isinstance(out, service.IssuedSession)
    # only the session the reset just issued is left
    assert s.run(f"SELECT count(*) FROM identity.refresh_tokens WHERE user_id = '{ANA}' AND revoked_at IS NULL") == "1"


def test_a_password_reset_still_asks_for_the_authenticator(s) -> None:
    # Ana proved her email long ago: the authenticator she set up stays in the way of a reset.
    s.run(f"UPDATE identity.users SET email_verified_at = now() - interval '30 days' WHERE id = '{ANA}'")
    s.run(f"INSERT INTO identity.mfa_factors (user_id, kind, verified_at) VALUES ('{ANA}', 'totp', now())")
    out = run(service.verify_otp(SETTINGS, CTX, _reset_code(s, "email", "ana-rt@vendii.test")))
    assert isinstance(out, service.MfaChallenge)


def test_a_reset_that_first_proves_the_email_clears_an_authenticator_someone_else_set_up(s) -> None:
    # The email was never proven, so whoever signed up with it may not be its owner: the owner's first code
    # to that address wins the account, without anything the earlier person set up still standing in the way.
    s.run(f"INSERT INTO identity.mfa_factors (user_id, kind, verified_at) VALUES ('{ANA}', 'totp', now())")
    out = run(service.verify_otp(SETTINGS, CTX, _reset_code(s, "email", "ana-rt@vendii.test")))
    assert isinstance(out, service.IssuedSession)
    assert s.run(f"SELECT count(*) FROM identity.mfa_factors WHERE user_id = '{ANA}'") == "0"
    assert s.run(f"SELECT email_verified_at IS NOT NULL FROM identity.users WHERE id = '{ANA}'") == "t"


def test_an_unverified_phone_cannot_reset_a_password(s) -> None:
    s.run(f"UPDATE identity.users SET phone_e164 = '+355691234567' WHERE id = '{ANA}'")
    with pytest.raises(NotFound) as e:
        run(service.verify_otp(SETTINGS, CTX, _reset_code(s, "sms", "+355691234567")))
    assert e.value.code == "no_account"


def test_a_password_reset_sends_no_sign_out_message_to_open_tabs(monkeypatch) -> None:
    """Tabs in the browser that reset the password share the new refresh cookie: a sign-out message would make them
    log that new session out. Other devices stop at their next request instead."""
    from vendii.core import redis as vredis
    from vendii.core import revocation
    from vendii.modules.notify import service as notify_service

    stored: dict[str, str] = {}
    pushed: list[str] = []

    class FakeRedis:
        async def set(self, key, value, ex=None):
            stored[key] = value

    async def push(acc, event):
        pushed.append(acc)

    monkeypatch.setattr(vredis, "redis", lambda: FakeRedis())
    monkeypatch.setattr(notify_service, "push_realtime", push)
    run(revocation.revoke_user("u1", ["a1"], 900, keep_new=True))
    assert "revoked:user:u1" in stored and pushed == []
    run(revocation.revoke_user("u2", ["a2"], 900))      # a suspension still ends every tab at once
    assert pushed == ["a2"]
