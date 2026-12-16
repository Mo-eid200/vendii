"""Turning emails off: one kind, all of them, and from the link at the foot of an email without signing in."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import db  # noqa: E402
from vendii.core.errors import ValidationFailed  # noqa: E402
from vendii.modules.notify import prefs  # noqa: E402

ANA = uuid.UUID("00000000-0000-7000-8000-0000000e5001")
SETTINGS = Settings()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"INSERT INTO identity.users (id, email) VALUES ('{ANA}', 'ana@prefs.test');")
    yield sess
    sess.rollback()
    sess.close()


async def _wants(kind: str) -> bool:
    async with db.read_only() as conn:
        return await prefs.wants_email(conn, ANA, kind)


async def _set(kind: str, on: bool) -> None:
    async with db.engine().begin() as conn:
        await prefs.set_email(conn, ANA, kind, on)


def test_one_kind_off_then_back_on(s) -> None:
    assert run(_wants("new_message"))
    run(_set("new_message", False))
    assert not run(_wants("new_message")) and run(_wants("saved_search_match"))
    run(_set("new_message", True))
    assert run(_wants("new_message"))


def test_all_off_keeps_codes_and_invoices(s) -> None:
    run(_set(prefs.ALL, False))
    assert not run(_wants("saved_search_match")) and not run(_wants("listing_expiring"))
    assert run(_wants("otp")) and run(_wants("invoice_issued"))
    with pytest.raises(ValidationFailed):
        run(_set("invoice_issued", False))


def test_the_link_in_an_email_is_signed_for_that_person_and_kind() -> None:
    tok = prefs.token(SETTINGS, ANA, "saved_search_match")
    assert prefs.read_token(SETTINGS, tok) == (ANA, "saved_search_match")
    other = uuid.UUID("00000000-0000-7000-8000-0000000e5002")
    forged = tok.replace(str(ANA), str(other))
    for bad in (forged, tok.replace("saved_search_match", "new_message"), "nonsense", tok[:-1] + "0"):
        with pytest.raises(ValidationFailed):
            prefs.read_token(SETTINGS, bad)


def test_the_email_carries_the_unsubscribe_link() -> None:
    from vendii.modules.notify.templates import render

    mail = render("saved_search_match", "ar", {"name": "x", "count": 2, "n": 2, "title": "x"},
                  unsubscribe_url="https://vendii.net/ar/unsubscribe?t=abc")
    assert "unsubscribe?t=abc" in mail.html and "unsubscribe?t=abc" in mail.text
