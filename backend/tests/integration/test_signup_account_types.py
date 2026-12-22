"""Signing up as a person or as a company: a company is a business account from the first screen."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from pydantic import ValidationError

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.modules.identity import business, service  # noqa: E402
from vendii.modules.identity import schemas as s  # noqa: E402

CTX = RequestContext(actor=Actor(kind="user"), trace_id="t", country="AL")
SETTINGS = Settings()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def db(monkeypatch):
    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(service, "rate_limit", nothing)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    yield sess
    sess.rollback()
    sess.close()


def _user_of(sess, account_id: uuid.UUID) -> str:
    return sess.run(f"SELECT user_id FROM identity.accounts WHERE id = '{account_id}'")


def test_a_person_signs_up_with_a_personal_account_only(db) -> None:
    out = run(service.register(SETTINGS, CTX, s.RegisterIn(
        email="lena@example.com", password="a-long-password", display_name="Lena Hoxha")))
    assert out.business_account_id is None
    user = _user_of(db, out.account_id)
    assert db.run(f"SELECT string_agg(kind::text, ',') FROM identity.accounts WHERE user_id = '{user}'") == "individual"
    assert db.run(f"SELECT count(*) FROM identity.organization_members WHERE user_id = '{user}'") == "0"


def test_a_company_signs_up_as_a_business_it_owns(db) -> None:
    out = run(service.register(SETTINGS, CTX, s.RegisterIn(
        email="mo@acme-homes.al", password="a-long-password", display_name="Mohamed Eid",
        account_type="business", company_name="  Acme   Homes ")))
    assert out.business_account_id is not None
    user = uuid.UUID(_user_of(db, out.account_id))
    # The person keeps their own name; the company is a business account they own.
    assert db.run(f"SELECT display_name FROM identity.accounts WHERE id = '{out.account_id}'") == "Mohamed Eid"
    assert db.run(f"SELECT kind || '|' || display_name FROM identity.accounts WHERE id = '{out.business_account_id}'") \
        == "organization|Acme Homes"
    mine = run(business.my_businesses(RequestContext(
        actor=Actor(kind="user", user_id=user, account_id=out.account_id), trace_id="t", country="AL")))
    assert [(str(b["account_id"]), b["role"]) for b in mine] == [(str(out.business_account_id), "owner")]
    # The company page opens on it, with the logo still to add.
    biz = run(business.get_business(RequestContext(
        actor=Actor(kind="user", user_id=user, account_id=out.business_account_id), trace_id="t", country="AL")))
    assert biz["my_role"] == "owner" and biz["legal_name"] == "Acme Homes" and biz["has_logo"] is False


def test_a_company_sign_up_needs_the_company_name() -> None:
    with pytest.raises(ValidationError):
        s.RegisterIn(email="x@acme.al", password="a-long-password", display_name="Mo", account_type="business")
    with pytest.raises(ValidationError):
        s.RegisterIn(email="x@acme.al", password="a-long-password", display_name="Mo", account_type="business",
                     company_name=" ")
