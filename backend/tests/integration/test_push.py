"""Push on PostgreSQL: every device behind an account gets the notification in its owner's language,
dead devices are forgotten, flaky ones dropped after repeated failures."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import db  # noqa: E402
from vendii.modules.notify import push  # noqa: E402

USER = uuid.UUID("00000000-0000-7000-8000-0000000a0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000a0011")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email, locale) VALUES ('{USER}', 'push@p.test', 'sq');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES ('{ACC}', 'individual', '{USER}', 'P', 'AL');
      INSERT INTO notify.push_subscriptions (user_id, platform, endpoint, p256dh, auth) VALUES
        ('{USER}', 'web', 'https://push.example/ok', 'k', 'a'),
        ('{USER}', 'web', 'https://push.example/gone', 'k', 'a'),
        ('{USER}', 'web', 'https://push.example/flaky', 'k', 'a');""")
    yield sess
    sess.rollback()
    sess.close()


def test_delivery_cleanup_and_language(s, monkeypatch) -> None:
    got: list[dict] = []

    async def fake(settings, sub, payload):
        got.append(payload)
        return {"https://push.example/ok": (True, False), "https://push.example/gone": (False, True),
                "https://push.example/flaky": (False, False)}[sub["endpoint"]]

    monkeypatch.setattr(push, "_deliver", fake)

    async def go():
        async with db.engine().begin() as conn:
            n = await push.send_to_account(conn, None, ACC, {"id": "n1", "kind": "new_message", "title_key": "notify.new_message",
                                                             "params": {}, "link": "/inbox"})
            left = await db.fetch_all(conn, "SELECT endpoint, failures FROM notify.push_subscriptions WHERE user_id = :u ORDER BY endpoint",
                                      {"u": USER})
        return n, left

    n, left = run(go())
    assert n == 1 and {p["locale"] for p in got} == {"sq"}
    assert [r["endpoint"] for r in left] == ["https://push.example/flaky", "https://push.example/ok"]
    assert left[0]["failures"] == 1
    for _ in range(4):
        run(go())
    assert "https://push.example/flaky" not in [r["endpoint"] for r in run(go())[1]]
