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
from vendii.core.errors import Unauthenticated  # noqa: E402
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
