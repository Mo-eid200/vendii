"""A business's internal groups: made by owners and admins from the team, kept in VENDII and sent to its team chat."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace

import pytest
from pydantic import SecretStr

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, ValidationFailed  # noqa: E402
from vendii.modules.identity import business, groups  # noqa: E402
from vendii.modules.integrations import qpip  # noqa: E402

OWNER, BESA, ARBEN, OUTSIDER = (uuid.UUID(f"00000000-0000-7000-8000-0000000d000{i}") for i in (1, 2, 3, 4))
ACC = {u: uuid.UUID(f"00000000-0000-7000-8000-0000000d001{i}") for i, u in enumerate((OWNER, BESA, ARBEN, OUTSIDER), 1)}
LOGO = uuid.UUID("00000000-0000-7000-8000-00000000d0f1")
SETTINGS = Settings.model_construct(env="dev", qpip_base_url="http://q-pip:8080", qpip_public_url="https://chat.vendii.test",
                                    qpip_platform_key=SecretStr("k" * 32), public_web_url="https://vendii.test")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    calls: list[tuple] = []

    async def nothing(*a, **k):
        return None

    async def upsert(settings, account_id, key, **kw):
        calls.append(("put", key, kw))
        return {"conversation_id": "c_1", "created": True, "members": len(kw["members"])}

    async def close(settings, account_id, key):
        calls.append(("close", key))
        return {"conversation_id": "c_1", "removed": 1}

    monkeypatch.setattr(business, "rate_limit", nothing)
    monkeypatch.setattr(qpip, "upsert_group", upsert)
    monkeypatch.setattr(qpip, "close_group", close)
    sess = pgsession.Session()
    sess.calls = calls  # type: ignore[attr-defined]
    pgsession.patch_db(sess)
    sess.begin()
    users = ", ".join(f"('{u}', 'p{i}@mail.test', now())" for i, u in enumerate(ACC, 1))
    accounts = ", ".join(f"('{a}', 'individual', '{u}', '{n}', 'AL')" for (u, a), n in zip(ACC.items(), ("Arta", "Besa", "Arben", "Out"), strict=True))
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at) VALUES {users};
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES {accounts};
      INSERT INTO media.assets (id, kind, purpose, owner_account_id, uploaded_by, status, mime_type, bytes, storage_key, sha256)
        VALUES ('{LOGO}', 'image', 'avatar', '{ACC[OWNER]}', '{OWNER}', 'ready', 'image/png', 1000, 'logo/g', 'g');""")
    yield sess
    sess.rollback()
    sess.close()


def _company(s) -> RequestContext:
    out = run(business.create_business(ctx(OWNER, ACC[OWNER]), business.BusinessIn(
        kind="real_estate_agency", legal_name="Acme Shpk", trade_name="Acme Homes", website="https://acme-homes.al",
        logo_media_id=LOGO)))
    biz = ctx(OWNER, uuid.UUID(str(out["account_id"])))
    org = s.run(f"SELECT organization_id FROM identity.accounts WHERE id = '{biz.actor.account_id}'")
    s.run(f"""INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
              ('{org}', '{BESA}', 'manager'), ('{org}', '{ARBEN}', 'agent')""")
    return biz


def test_groups_wait_until_the_team_chat_is_on_then_follow_it(s) -> None:
    biz = _company(s)
    g = run(groups.save_group(SETTINGS, biz, groups.GroupIn(name="Sales, Tirana", description="Branch",
            members=[groups.GroupMemberIn(user_id=BESA, admin=True), groups.GroupMemberIn(user_id=ARBEN)])))
    assert g["name"] == "Sales, Tirana" and {m["user_id"]: m["admin"] for m in g["members"]} == {str(BESA): True, str(ARBEN): False}
    assert s.calls == [], "no workspace yet: the group waits"
    assert run(groups.list_groups(SETTINGS, biz))["workspace"] == "off"

    s.run(f"""INSERT INTO integrations.qpip_workspaces (account_id, tenant_id, plan_id, sso_secret_enc)
              VALUES ('{biz.actor.account_id}', 't_acme', 'free', '\\x00')""")
    assert run(groups.sync_account(SETTINGS, biz.actor.account_id)) == 1
    kind, key, body = s.calls[-1]
    assert kind == "put" and key == f"group:{g['id']}" and body["title"] == "Sales, Tirana"
    assert {m["external_id"]: (m["admin"], m["person_role"]) for m in body["members"]} == {
        f"user:{BESA}": (True, "agent"), f"user:{ARBEN}": (False, "agent")}

    # Arben leaves the company: he leaves the group, and the chat follows.
    run(business.remove_member(biz, ARBEN))
    run(groups.sync_account(SETTINGS, biz.actor.account_id))
    assert [m["external_id"] for m in s.calls[-1][2]["members"]] == [f"user:{BESA}"]

    run(groups.archive_group(SETTINGS, biz, uuid.UUID(str(g["id"]))))
    assert s.calls[-1] == ("close", f"group:{g['id']}")
    assert run(groups.list_groups(SETTINGS, biz))["items"] == []


def test_only_the_team_in_groups_names_are_unique_and_only_owners_or_admins_manage(s) -> None:
    biz = _company(s)
    with pytest.raises(ValidationFailed) as e:
        run(groups.save_group(SETTINGS, biz, groups.GroupIn(name="Mixed", members=[groups.GroupMemberIn(user_id=OUTSIDER)])))
    assert e.value.code == "not_a_member"
    r = run(groups.save_group(SETTINGS, biz, groups.GroupIn(name="Rentals", members=[groups.GroupMemberIn(user_id=BESA)])))
    same = run(groups.save_group(SETTINGS, biz, groups.GroupIn(name="Rentals", description="Long lets",
               members=[groups.GroupMemberIn(user_id=BESA), groups.GroupMemberIn(user_id=ARBEN, admin=True)]),
               uuid.UUID(str(r["id"]))))
    assert same["description"] == "Long lets" and len(same["members"]) == 2, "editing keeps its own name"
    with pytest.raises(Conflict):
        run(groups.save_group(SETTINGS, biz, groups.GroupIn(name=" rentals ", members=[groups.GroupMemberIn(user_id=ARBEN)])))
    manager = replace(biz, actor=replace(biz.actor, user_id=BESA))
    with pytest.raises(Forbidden):
        run(groups.list_groups(SETTINGS, manager))
