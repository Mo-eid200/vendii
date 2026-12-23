"""Team inbox on PostgreSQL: signed webhook, filing by mailbox (catch-all for unknown addresses), threading,
replies from the mailbox's own address with In-Reply-To / References, compose, status."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import time
import uuid
from typing import Any

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import NotFound, ValidationFailed  # noqa: E402
from vendii.modules.inbox import service  # noqa: E402

STAFF = uuid.UUID("00000000-0000-7000-8000-0000000c0001")
SETTINGS = Settings.model_construct(env="dev", public_web_url="https://vendii.test")
CTX = RequestContext(actor=Actor(kind="staff", user_id=STAFF, account_id=None, locale="en",
                                 staff_permissions=frozenset({"inbox.read", "inbox.write"})), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


class FakeResend:
    def __init__(self) -> None:
        self.mail: dict[str, dict[str, Any]] = {}
        self.sent: list[dict[str, Any]] = []

    async def received(self, email_id: str) -> dict[str, Any]:
        return self.mail[email_id]

    async def attachment(self, email_id: str, attachment_id: str) -> dict[str, Any]:
        return {"download_url": f"https://files.example/{email_id}/{attachment_id}"}

    async def send(self, payload: dict[str, Any]) -> str:
        self.sent.append(payload)
        return f"out-{len(self.sent)}"


@pytest.fixture
def s(monkeypatch):
    fake = FakeResend()
    service.use_client(fake)

    async def no_email(*a, **k):
        return None

    import vendii.modules.notify.channels as channels

    monkeypatch.setattr(channels, "send_email", no_email)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"INSERT INTO identity.users (id, email) VALUES ('{STAFF}', 'desk@vendii.test');")
    sess.fake = fake  # type: ignore[attr-defined]
    yield sess
    service.use_client(None)
    sess.rollback()
    sess.close()


def deliver(fake: FakeResend, email_id: str, **mail: Any) -> uuid.UUID | None:
    fake.mail[email_id] = mail
    return run(service.ingest(SETTINGS, {"type": "email.received", "data": {"email_id": email_id}}))


def test_signature() -> None:
    secret = "whsec_" + base64.b64encode(b"k" * 24).decode()
    body, ts = b'{"type":"email.received"}', str(int(time.time()))
    sig = base64.b64encode(hmac.new(b"k" * 24, f"m1.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    service.verify(body, {"svix-id": "m1", "svix-timestamp": ts, "svix-signature": f"v1,{sig}"}, secret)
    with pytest.raises(service.WebhookRejected):
        service.verify(body + b"x", {"svix-id": "m1", "svix-timestamp": ts, "svix-signature": f"v1,{sig}"}, secret)
    with pytest.raises(service.WebhookRejected):
        service.verify(body, {}, "")


def test_filed_threaded_answered(s) -> None:
    fake: FakeResend = s.fake
    t1 = deliver(fake, "in-1", **{"from": "Ana Hoxha <ana@mail.al>", "to": ["support@vendii.net"], "subject": "Payment question",
                                  "text": "Hello, how do I pay?", "message_id": "<a1@mail.al>"})
    assert t1 is not None
    assert deliver(fake, "in-1", **fake.mail["in-1"]) is None  # same Resend id twice: filed once
    th = run(service.thread(CTX, t1, mark_read=True))
    assert th["mailbox"] == "support@vendii.net" and th["counterpart_email"] == "ana@mail.al" and th["unread"] is False
    out = run(service.reply(SETTINGS, CTX, t1, "You can pay by card.\n\nThanks!"))
    sent = fake.sent[-1]
    assert sent["from"] == "VENDII Support <support@vendii.net>" and sent["to"] == ["ana@mail.al"]
    assert sent["subject"] == "Re: Payment question" and sent["headers"]["In-Reply-To"] == "<a1@mail.al>"
    assert out["status"] == "pending" and [m["direction"] for m in out["messages"]] == ["in", "out"]
    # her answer threads into the same conversation and reopens it
    t2 = deliver(fake, "in-2", **{"from": "ana@mail.al", "to": "support@vendii.net", "subject": "Re: Payment question",
                                  "text": "Great", "headers": {"In-Reply-To": "<a1@mail.al>"}})
    assert t2 == t1
    th = run(service.thread(CTX, t1))
    assert th["status"] == "open" and th["unread"] is True and th["message_count"] == 3


def test_unknown_address_goes_to_catch_all_and_compose(s) -> None:
    fake: FakeResend = s.fake
    tid = deliver(fake, "in-3", **{"from": "x@y.com", "to": ["hello@vendii.net"], "subject": "Hi", "text": "?"})
    assert run(service.thread(CTX, tid))["mailbox"] == "info@vendii.net"
    boxes = {b["address"]: b for b in run(service.mailboxes())}
    assert boxes["info@vendii.net"]["unread"] == 1 and boxes["support@vendii.net"]["unread"] == 0
    new = run(service.compose(SETTINGS, CTX, "marketing@vendii.net", "Shop@Example.com", "Your campaign", "It's live."))
    assert new["counterpart_email"] == "shop@example.com" and fake.sent[-1]["from"] == "VENDII Marketing <marketing@vendii.net>"
    upd = run(service.update(CTX, tid, "spam", None, None))
    assert upd["status"] == "spam"
    assert all(t["id"] != tid for t in run(service.threads(None, None, None)))
    assert any(t["id"] == tid for t in run(service.threads(None, "spam", None)))


OTHER = uuid.UUID("00000000-0000-7000-8000-0000000c0002")
CTX2 = RequestContext(actor=Actor(kind="staff", user_id=OTHER, account_id=None, locale="en",
                                  staff_permissions=frozenset({"inbox.read", "inbox.write"})), trace_id="t2", country="AL")


def test_assign_counts_notes_and_saved_replies(s) -> None:
    fake: FakeResend = s.fake
    s.run(f"INSERT INTO identity.users (id, email) VALUES ('{OTHER}', 'agent@vendii.test');"
          f"INSERT INTO admin.staff_members (user_id, role_key) VALUES ('{STAFF}', 'support'), ('{OTHER}', 'support');")
    a = deliver(fake, "in-10", **{"from": "a@x.com", "to": ["support@vendii.net"], "subject": "One", "text": "1"})
    b = deliver(fake, "in-11", **{"from": "b@x.com", "to": ["support@vendii.net"], "subject": "Two", "text": "2"})
    assert a and b
    assert {p["email"] for p in run(service.people())} >= {"desk@vendii.test", "agent@vendii.test"}
    c = run(service.counts(STAFF))
    assert c["unassigned"] == 2 and c["mine"] == 0 and c["unread"] == 2

    th = run(service.update(CTX, a, None, None, None, "me"))
    assert th["assignee_user_id"] == STAFF and th["assignee_name"] == "desk@vendii.test"
    assert [t["id"] for t in run(service.threads(None, None, None, assignee="me", me=STAFF))] == [a]
    assert [t["id"] for t in run(service.threads(None, None, None, assignee="none", me=STAFF))] == [b]
    run(service.update(CTX, b, None, None, None, str(OTHER)))  # hand it to a colleague
    assert run(service.counts(OTHER))["mine"] == 1 and run(service.counts(STAFF))["unassigned"] == 0
    assert run(service.update(CTX, b, None, None, None, None))["assignee_user_id"] is None  # back to nobody
    assert run(service.update(CTX, a, "closed", None, None))["assignee_user_id"] == STAFF  # untouched when left out
    with pytest.raises(ValidationFailed):  # not someone on the team
        run(service.update(CTX, a, None, None, None, str(uuid.uuid4())))

    notes = run(service.add_note(CTX, a, "  She already paid by bank transfer.  "))
    assert [n["body"] for n in notes] == ["She already paid by bank transfer."]
    th = run(service.thread(CTX, a))
    assert th["notes"][0]["author"] == "desk@vendii.test" and len(fake.sent) == 0  # a note never goes out
    assert [t["note_count"] for t in run(service.threads(None, "closed", None)) if t["id"] == a] == [1]
    with pytest.raises(NotFound):  # only its author removes it
        run(service.delete_note(CTX2, notes[0]["id"]))
    assert run(service.delete_note(CTX, notes[0]["id"])) == {"deleted": True}

    every = run(service.save_reply(CTX, "Payment steps", "Hi {name}, open Billing…", None))
    mine = run(service.save_reply(CTX, "Ad sizes", "Banners are 1200×300.", "marketing@vendii.net"))
    assert {r["title"] for r in run(service.saved_replies("support@vendii.net"))} == {"Payment steps"}
    assert {r["title"] for r in run(service.saved_replies("marketing@vendii.net"))} == {"Payment steps", "Ad sizes"}
    upd = run(service.save_reply(CTX, "Payment steps v2", "Updated", None, every["id"]))
    assert upd["title"] == "Payment steps v2"
    assert run(service.delete_reply(CTX, mine["id"])) == {"deleted": True}
    assert len(run(service.saved_replies(None))) == 1
