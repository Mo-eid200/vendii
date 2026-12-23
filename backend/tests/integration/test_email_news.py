"""Announcements by email: only people who turned news on, each once, with a way out; and the welcome email goes
once, only to an address its owner proved."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import db  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict  # noqa: E402
from vendii.modules.notify import broadcasts, channels, prefs  # noqa: E402

YES = uuid.UUID("00000000-0000-7000-8000-0000000ee001")   # turned news on
NO = uuid.UUID("00000000-0000-7000-8000-0000000ee002")    # never did
OFF = uuid.UUID("00000000-0000-7000-8000-0000000ee003")   # news on, but every email off
STAFF = uuid.UUID("00000000-0000-7000-8000-0000000ee004")
SETTINGS = Settings()


def run(coro):
    return asyncio.run(coro)


def ctx(user: uuid.UUID = STAFF) -> RequestContext:
    return RequestContext(actor=Actor(kind="staff", user_id=user, locale="en", staff_permissions=frozenset({"*"})), trace_id="t")


@pytest.fixture
def s(monkeypatch):
    sent: list[dict] = []

    async def capture(settings, **kw):
        sent.append(kw)

    monkeypatch.setattr(channels, "send_email", capture)
    monkeypatch.setattr(broadcasts, "PAUSE_S", 0)
    sess = pgsession.Session()
    sess.sent = sent  # type: ignore[attr-defined]
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at, locale) VALUES
        ('{YES}', 'yes@news.test', now(), 'ar'), ('{NO}', 'no@news.test', now(), 'en'),
        ('{OFF}', 'off@news.test', now(), 'en'), ('{STAFF}', 'staff@news.test', now(), 'en');
    """)
    yield sess
    sess.rollback()
    sess.close()


async def _set(user: uuid.UUID, kind: str, on: bool) -> None:
    async with db.engine().begin() as conn:
        await prefs.set_email(conn, user, kind, on)


async def _wants(user: uuid.UUID, kind: str) -> bool:
    async with db.read_only() as conn:
        return await prefs.wants_email(conn, user, kind)


BODY = broadcasts.BroadcastIn(
    name="Cars launch",
    content={"en": broadcasts.Version(subject="Cars are here", body="**Cars** are live.\n\n- Search\n- Sell"),
             "ar": broadcasts.Version(subject="السيارات وصلت", body="السيارات متاحة الآن.", cta_label="تصفّح")},
    cta_url="/cars")


def test_news_is_off_until_turned_on(s) -> None:
    assert not run(_wants(NO, "news"))
    run(_set(YES, "news", True))
    assert run(_wants(YES, "news"))
    async def get():
        async with db.read_only() as conn:
            return await prefs.get(conn, NO)
    assert run(get())["kinds"]["news"] is False


def test_announcement_reaches_only_people_who_opted_in_once_each(s) -> None:
    run(_set(YES, "news", True))
    run(_set(OFF, "news", True))
    run(_set(OFF, "*", False))
    assert run(broadcasts.audience_size(broadcasts.Audience())) == 1
    b = run(broadcasts.create(ctx(), BODY))
    started = run(broadcasts.start(ctx(), b["id"]))
    assert started["status"] == "sending" and started["total"] == 1

    async def tick():
        async with db.engine().begin() as conn:
            return await broadcasts.tick(conn)

    assert run(tick()) == 1
    assert run(tick()) == 0  # nobody twice
    mail = s.sent[0]
    assert mail["to"] == "yes@news.test" and mail["sender"] == "news" and mail["tags"] == {"kind": "news"}
    assert mail["subject"] == "السيارات وصلت" and 'dir="rtl"' in mail["html"]  # the reader's language
    assert "/ar/cars" in mail["html"] and mail["unsubscribe_url"].startswith(SETTINGS.public_api_url)
    assert mail["idempotency_key"] == f"news-{b['id']}-{YES}"
    done = run(broadcasts.get(ctx(), b["id"]))
    assert done["status"] == "sent" and done["sent"] == 1
    with pytest.raises(Conflict):
        run(broadcasts.start(ctx(), b["id"]))


def test_someone_who_turns_news_off_after_the_snapshot_is_skipped(s) -> None:
    run(_set(YES, "news", True))
    b = run(broadcasts.create(ctx(), BODY))
    run(broadcasts.start(ctx(), b["id"]))
    run(_set(YES, "news", False))

    async def tick():
        async with db.engine().begin() as conn:
            return await broadcasts.tick(conn)

    assert run(tick()) == 0 and not s.sent
    assert run(broadcasts.get(ctx(), b["id"]))["skipped"] == 1


def test_a_test_send_goes_only_to_the_staff_member(s) -> None:
    run(_set(YES, "news", True))
    b = run(broadcasts.create(ctx(), BODY))
    assert run(broadcasts.send_test(SETTINGS, ctx(), b["id"], "en")) == {"sent_to": "staff@news.test"}
    assert [m["to"] for m in s.sent] == ["staff@news.test"] and s.sent[0]["subject"].startswith("[TEST]")


def test_cancel_stops_what_is_left(s) -> None:
    run(_set(YES, "news", True))
    b = run(broadcasts.create(ctx(), BODY))
    run(broadcasts.start(ctx(), b["id"]))
    out = run(broadcasts.cancel(ctx(), b["id"]))
    assert out["status"] == "cancelled" and out["skipped"] == 1


def test_bad_button_links_are_refused() -> None:
    with pytest.raises(ValueError, match="button link"):
        broadcasts.BroadcastIn(name="x", content={"en": {"subject": "a", "body": "b"}}, cta_url="javascript:alert(1)")
    with pytest.raises(ValueError, match="button link"):
        broadcasts.BroadcastIn(name="x", content={"en": {"subject": "a", "body": "b"}}, cta_url="//evil.test")


# --- the welcome, and the security alerts --------------------------------------------------------------------------

def _event(kind: str, user: uuid.UUID, payload: dict | None = None):
    from types import SimpleNamespace

    return SimpleNamespace(id="1-0", type=kind, aggregate_type="user", aggregate_id=user, actor_account_id="",
                           payload=payload or {})


def test_welcome_goes_once_and_only_to_a_proven_address(s) -> None:
    from vendii.modules.notify.account_mail import account_mail

    stranger = uuid.UUID("00000000-0000-7000-8000-0000000ee005")
    s.run(f"INSERT INTO identity.users (id, email, locale) VALUES ('{stranger}', 'typed@news.test', 'en');")
    run(account_mail(SETTINGS, _event("identity.user_registered", stranger)))
    assert not s.sent  # nobody proved this address yet
    run(account_mail(SETTINGS, _event("identity.user_registered", YES)))
    assert [m["to"] for m in s.sent] == ["yes@news.test"] and s.sent[0]["tags"] == {"kind": "welcome"}
    s.run("INSERT INTO notify.email_log (to_email, subject, kind, status) VALUES ('yes@news.test', 'w', 'welcome', 'sent');")
    run(account_mail(SETTINGS, _event("identity.email_verified", YES)))
    assert len(s.sent) == 1


def test_security_alert_comes_from_security_and_cannot_be_turned_off(s) -> None:
    from vendii.modules.notify.account_mail import account_mail

    run(_set(NO, "*", False))
    run(account_mail(SETTINGS, _event("identity.security_changed", NO, {"change": "password_changed"})))
    assert len(s.sent) == 1
    m = s.sent[0]
    assert m["to"] == "no@news.test" and m["tags"] == {"kind": "security_alert"}
    assert m["subject"] == "Your VENDII password was changed" and "/account/security" in m["html"]
