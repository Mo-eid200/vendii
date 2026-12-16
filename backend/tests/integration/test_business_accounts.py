"""One user, a personal account and business accounts: open a business, prove the company domain, run a team."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Forbidden, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.identity import business  # noqa: E402

OWNER, COLLEAGUE = (uuid.UUID(f"00000000-0000-7000-8000-0000000c000{i}") for i in (1, 2))
O_ACC, C_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000c001{i}") for i in (1, 2))
SETTINGS = Settings()


LOGO = uuid.UUID("00000000-0000-7000-8000-00000000b0f1")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    sent: list[dict] = []

    async def nothing(*a, **k):
        return None

    async def capture(settings, **kw):
        sent.append(kw)

    monkeypatch.setattr(business, "rate_limit", nothing)
    monkeypatch.setattr(business.channels, "send_otp", capture)
    sess = pgsession.Session()
    sess.sent = sent  # type: ignore[attr-defined]
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at) VALUES
        ('{OWNER}', 'owner@biz.test', now()), ('{COLLEAGUE}', 'colleague@biz.test', now());
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{O_ACC}', 'individual', '{OWNER}', 'Arta', 'AL'), ('{C_ACC}', 'individual', '{COLLEAGUE}', 'Besa', 'AL');
      INSERT INTO media.assets (id, kind, purpose, owner_account_id, uploaded_by, status, mime_type, bytes, storage_key, sha256)
        VALUES ('{LOGO}', 'image', 'avatar', '{O_ACC}', '{OWNER}', 'ready', 'image/png', 1000, 'logo/acme', 'acme');""")
    yield sess
    sess.rollback()
    sess.close()


def _open(s) -> RequestContext:
    out = run(business.create_business(ctx(OWNER, O_ACC), business.BusinessIn(
        kind="real_estate_agency", legal_name="Acme Shpk", trade_name="Acme Homes", website="https://www.acme-homes.al",
        logo_media_id=LOGO)))
    assert out["my_role"] == "owner" and out["display_name"] == "Acme Homes" and not out["domain_verified"]
    return ctx(OWNER, uuid.UUID(str(out["account_id"])))


def test_open_a_business_next_to_the_personal_account(s) -> None:
    biz = _open(s)
    mine = run(business.my_businesses(ctx(OWNER, O_ACC)))
    assert [m["display_name"] for m in mine] == ["Acme Homes"]
    assert run(business.get_business(biz))["members"] == 1
    with pytest.raises(NotFound):  # the personal account is not a business
        run(business.get_business(ctx(OWNER, O_ACC)))


def test_company_email_must_be_on_the_company_domain(s) -> None:
    biz = _open(s)
    for bad, code in (("me@gmail.com", "free_mail_domain"), ("me@other.al", "domain_mismatch")):
        with pytest.raises(ValidationFailed) as e:
            run(business.request_email_code(SETTINGS, biz, business.EmailRequestIn(email=bad)))
        assert e.value.code == code
    assert business.domain_matches("sales.acme-homes.al", "acme-homes.al")
    assert business.website_domain("www.acme-homes.al/contact") == "acme-homes.al"


def test_code_verifies_the_domain_and_wrong_codes_count(s) -> None:
    biz = _open(s)
    out = run(business.request_email_code(SETTINGS, biz, business.EmailRequestIn(email="Info@Acme-Homes.al")))
    code = s.sent[-1]["code"]
    assert s.sent[-1]["destination"] == "info@acme-homes.al"
    wrong = "000000" if code != "000000" else "111111"
    with pytest.raises(ValidationFailed) as e:
        run(business.confirm_email_code(SETTINGS, biz, business.EmailConfirmIn(challenge_id=out["challenge_id"], code=wrong)))
    assert e.value.code == "otp_wrong"
    assert s.run(f"SELECT attempts FROM identity.otp_challenges WHERE id = '{out['challenge_id']}'") == "1"
    done = run(business.confirm_email_code(SETTINGS, biz, business.EmailConfirmIn(challenge_id=out["challenge_id"], code=code)))
    assert done["domain_verified"] and done["email_domain"] == "acme-homes.al"
    assert s.run(f"SELECT count(*) FROM trust.signals WHERE subject_id = '{biz.actor.account_id}' "
                 "AND signal_key = 'business_domain_verified'") == "1"


def test_team_add_change_remove_and_leave(s) -> None:
    biz = _open(s)
    team = run(business.add_member(biz, business.MemberIn(email="colleague@biz.test", role="agent")))
    assert {m["role"] for m in team} == {"owner", "agent"}
    colleague = replace(biz, actor=replace(biz.actor, user_id=COLLEAGUE))
    with pytest.raises(Forbidden):  # an agent cannot manage the team
        run(business.add_member(colleague, business.MemberIn(email="owner@biz.test")))
    run(business.change_member(biz, COLLEAGUE, business.MemberPatch(role="manager")))
    with pytest.raises(Forbidden):  # nobody removes the owner
        run(business.remove_member(biz, OWNER))
    assert run(business.remove_member(colleague, COLLEAGUE)) == []   # leaving on their own
    assert len(run(business.members(biz))) == 1
    with pytest.raises(NotFound):
        run(business.add_member(biz, business.MemberIn(email="nobody@biz.test")))


def test_a_business_needs_its_logo(s) -> None:
    with pytest.raises(ValidationFailed) as err:
        run(business.create_business(ctx(OWNER, O_ACC), business.BusinessIn(legal_name="No Logo Shpk")))
    assert err.value.code == "logo_required"


def test_renaming_a_verified_business_needs_a_new_check(s) -> None:
    biz = _open(s)
    s.run(f"UPDATE identity.organizations SET verified_at = now() WHERE id = "
          f"(SELECT organization_id FROM identity.accounts WHERE id = '{biz.actor.account_id}')")
    out = run(business.update_business(biz, business.BusinessPatch(phone="+355691234567")))
    assert out["verified"] is True  # contact details don't touch the verification
    out = run(business.update_business(biz, business.BusinessPatch(trade_name="Acme Homes")))
    assert out["verified"] is True  # same name sent again
    out = run(business.update_business(biz, business.BusinessPatch(trade_name="Another Bank")))
    assert out["verified"] is False and out["display_name"] == "Another Bank"



def test_renaming_a_verified_business_from_its_public_profile_needs_a_new_check_too(s) -> None:
    from vendii.modules.profiles import schemas as ps
    from vendii.modules.profiles import service as profiles

    biz = _open(s)
    org = f"(SELECT organization_id FROM identity.accounts WHERE id = '{biz.actor.account_id}')"
    s.run(f"UPDATE identity.organizations SET verified_at = now() WHERE id = {org}")
    run(profiles.update_my_profile(SETTINGS, biz, ps.ProfilePatch(tagline="Homes in Tirana", display_name="Acme Homes")))
    assert s.run(f"SELECT verified_at IS NOT NULL FROM identity.organizations WHERE id = {org}") == "t"
    run(profiles.update_my_profile(SETTINGS, biz, ps.ProfilePatch(display_name="Another Bank")))
    assert s.run(f"SELECT verified_at IS NOT NULL FROM identity.organizations WHERE id = {org}") == "f"


def test_moving_the_website_to_another_domain_from_the_profile_voids_the_domain_check(s) -> None:
    from vendii.modules.profiles import schemas as ps
    from vendii.modules.profiles import service as profiles

    biz = _open(s)
    org = f"(SELECT organization_id FROM identity.accounts WHERE id = '{biz.actor.account_id}')"
    s.run(f"UPDATE identity.organizations SET email_domain = 'acme.al', domain_verified_at = now() WHERE id = {org}")
    run(profiles.update_my_profile(SETTINGS, biz, ps.ProfilePatch(website="https://www.acme.al/about")))
    assert s.run(f"SELECT domain_verified_at IS NOT NULL FROM identity.organizations WHERE id = {org}") == "t"
    run(profiles.update_my_profile(SETTINGS, biz, ps.ProfilePatch(website="https://bigbank.example")))
    assert s.run(f"SELECT domain_verified_at IS NOT NULL FROM identity.organizations WHERE id = {org}") == "f"


def test_a_live_channel_for_a_business_ends_when_the_member_leaves_the_team(s) -> None:
    from vendii.modules.messaging.router import _socket_refusal

    biz = _open(s)
    acc = biz.actor.account_id
    assert run(_socket_refusal(COLLEAGUE, C_ACC, acc)) == "cannot act for that account"
    run(business.add_member(biz, business.MemberIn(email="colleague@biz.test", role="agent")))
    assert run(_socket_refusal(COLLEAGUE, C_ACC, acc)) is None
    assert run(_socket_refusal(COLLEAGUE, C_ACC, C_ACC)) is None
    run(business.remove_member(biz, COLLEAGUE))
    assert run(_socket_refusal(COLLEAGUE, C_ACC, acc)) == "cannot act for that account"
    s.run(f"UPDATE identity.users SET status = 'suspended' WHERE id = '{COLLEAGUE}'")
    assert run(_socket_refusal(COLLEAGUE, C_ACC, C_ACC)) == "account not active"
