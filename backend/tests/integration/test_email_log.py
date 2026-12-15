"""Email log: delivery news from Resend, and addresses we stop writing to after a hard bounce or a complaint."""

from __future__ import annotations

import asyncio

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.modules.billing.invoices import split_vat  # noqa: E402
from vendii.modules.notify import email_log  # noqa: E402


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    yield sess
    sess.rollback()
    sess.close()


def test_sent_then_delivered(s) -> None:
    run(email_log.record("a@x.test", "Hello", "listing_published", provider_id="re_1", status="sent"))
    assert run(email_log.delivery_event({"type": "email.delivered", "data": {"email_id": "re_1", "to": ["a@x.test"]}}))
    assert s.query("SELECT status FROM notify.email_log WHERE provider_id = 're_1'", None)[0]["status"] == "delivered"


def test_hard_bounce_and_complaint_suppress_but_sign_in_codes_still_go(s) -> None:
    run(email_log.record("b@x.test", "Hi", "invoice_issued", provider_id="re_2", status="sent"))
    run(email_log.delivery_event({"type": "email.bounced", "data": {"email_id": "re_2", "to": ["b@x.test"],
                                                                    "bounce": {"type": "Permanent", "message": "no such user"}}}))
    run(email_log.delivery_event({"type": "email.complained", "data": {"email_id": "re_3", "to": ["c@x.test"]}}))
    assert run(email_log.suppressed("b@x.test", "invoice_issued")) and run(email_log.suppressed("c@x.test", None))
    assert not run(email_log.suppressed("b@x.test", "otp"))
    assert s.query("SELECT status FROM notify.email_log WHERE provider_id = 're_2'", None)[0]["status"] == "bounced"


def test_a_soft_bounce_does_not_suppress(s) -> None:
    run(email_log.delivery_event({"type": "email.bounced", "data": {"email_id": "re_4", "to": ["d@x.test"],
                                                                    "bounce": {"type": "Transient"}}}))
    assert not run(email_log.suppressed("d@x.test", None))


def test_incoming_mail_is_not_a_delivery_event(s) -> None:
    assert not run(email_log.delivery_event({"type": "email.received", "data": {"email_id": "x"}}))


def test_vat_inside_the_price_adds_up() -> None:
    assert split_vat(1200, 20, True) == (1000, 200, 1200)
    assert split_vat(999, 20, True) == (832, 167, 999)
    assert split_vat(500, 0, True) == (500, 0, 500)
