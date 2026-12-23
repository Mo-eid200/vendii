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
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed  # noqa: E402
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

    async def capture_mail(settings, **kw):
        sent.append({"mail": True, **kw})

    monkeypatch.setattr(business.channels, "send_email", capture_mail)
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


def _verify_domain(s, biz: RequestContext) -> None:
    out = run(business.request_email_code(SETTINGS, biz, business.EmailRequestIn(email="info@acme-homes.al")))
    run(business.confirm_email_code(SETTINGS, biz, business.EmailConfirmIn(challenge_id=out["challenge_id"],
                                                                         code=s.sent[-1]["code"])))


def _join(s, biz: RequestContext, user: uuid.UUID, acc: uuid.UUID, work_email: str, role: str = "agent") -> dict:
    run(business.invite_member(SETTINGS, biz, business.InviteIn(email=work_email, role=role)))
    token = s.sent[-1]["html"].split("join/team?t=", 1)[1].split('"', 1)[0]
    return run(business.accept_invite(ctx(user, acc), business.InviteTokenIn(token=token)))


def test_colleagues_join_by_an_invitation_to_their_work_address(s) -> None:
    biz = _open(s)
    _verify_domain(s, biz)
    pending = run(business.invite_member(SETTINGS, biz, business.InviteIn(email="Besa@Acme-Homes.al", role="agent",
                                                                          title="Sales")))
    assert [(i["work_email"], i["role"], i["title"], i["company_email"], i["expires_at"]) for i in pending] == \
        [("besa@acme-homes.al", "agent", "Sales", True, None)], "open until accepted, on the company's own domain"
    mail = s.sent[-1]
    assert mail["to"] == "besa@acme-homes.al" and "Acme Homes" in mail["subject"]
    token = mail["html"].split("join/team?t=", 1)[1].split('"', 1)[0]
    assert len(run(business.members(biz))) == 1, "nobody joins until they accept"

    look = run(business.invite_preview(token))
    assert (look["company"], look["role"], look["work_email"], look["state"]) == ("Acme Homes", "agent", "besa@acme-homes.al", "open")

    # Asking again sends a fresh link: the old one stops working, and there is still one invitation.
    again = run(business.invite_member(SETTINGS, biz, business.InviteIn(email="besa@acme-homes.al", role="manager")))
    assert len(again) == 1 and again[0]["role"] == "manager" and again[0]["sent_count"] == 2
    with pytest.raises(NotFound):
        run(business.accept_invite(ctx(COLLEAGUE, C_ACC), business.InviteTokenIn(token=token)))
    fresh = s.sent[-1]["html"].split("join/team?t=", 1)[1].split('"', 1)[0]

    out = run(business.accept_invite(ctx(COLLEAGUE, C_ACC), business.InviteTokenIn(token=fresh)))
    assert out["company"] == "Acme Homes" and out["role"] == "manager"
    team = {m["user_id"]: m for m in run(business.members(biz))}
    assert team[COLLEAGUE]["work_email"] == "besa@acme-homes.al" and team[COLLEAGUE]["work_email_verified_at"]
    assert run(business.invites(biz)) == [], "accepted invitations leave the list"
    assert run(business.accept_invite(ctx(COLLEAGUE, C_ACC), business.InviteTokenIn(token=fresh)))["role"] == "manager", \
        "opening the link twice is harmless"
    with pytest.raises(ValidationFailed) as e:  # but nobody else can use it
        run(business.accept_invite(ctx(OWNER, O_ACC), business.InviteTokenIn(token=fresh)))
    assert e.value.code == "invite_accepted"
    with pytest.raises(Conflict):
        run(business.invite_member(SETTINGS, biz, business.InviteIn(email="besa@acme-homes.al")))


def test_an_invitation_can_be_withdrawn_and_expires(s) -> None:
    biz = _open(s)
    _verify_domain(s, biz)
    [inv] = run(business.invite_member(SETTINGS, biz, business.InviteIn(email="arben@acme-homes.al")))
    token = s.sent[-1]["html"].split("join/team?t=", 1)[1].split('"', 1)[0]
    assert run(business.revoke_invite(biz, inv["id"])) == []
    with pytest.raises(ValidationFailed) as e:
        run(business.accept_invite(ctx(COLLEAGUE, C_ACC), business.InviteTokenIn(token=token)))
    assert e.value.code == "invite_revoked"
    [inv] = run(business.invite_member(SETTINGS, biz, business.InviteIn(email="arben@acme-homes.al")))
    token = s.sent[-1]["html"].split("join/team?t=", 1)[1].split('"', 1)[0]
    s.run(f"UPDATE identity.organization_invites SET expires_at = now() - interval '1 minute' WHERE id = '{inv['id']}'")
    assert run(business.invite_preview(token))["state"] == "expired"
    with pytest.raises(ValidationFailed) as e:
        run(business.accept_invite(ctx(COLLEAGUE, C_ACC), business.InviteTokenIn(token=token)))
    assert e.value.code == "invite_expired"
    run(business.resend_invite(SETTINGS, biz, inv["id"]))
    token = s.sent[-1]["html"].split("join/team?t=", 1)[1].split('"', 1)[0]
    assert run(business.invite_preview(token))["state"] == "open"


def test_any_email_can_be_invited_and_only_a_manager_invites(s) -> None:
    # A business with no website or proved domain can still invite, and to a personal address too.
    out = run(business.create_business(ctx(OWNER, O_ACC), business.BusinessIn(
        kind="business", legal_name="No Site Shpk", trade_name="No Site", logo_media_id=LOGO)))
    nosite = ctx(OWNER, uuid.UUID(str(out["account_id"])))
    [inv] = run(business.invite_member(SETTINGS, nosite, business.InviteIn(email="Besa.K@gmail.com")))
    assert inv["work_email"] == "besa.k@gmail.com" and inv["company_email"] is False and not inv["expired"]
    biz = _open(s)
    _verify_domain(s, biz)
    [gm] = run(business.invite_member(SETTINGS, biz, business.InviteIn(email="arben@gmail.com")))
    assert gm["company_email"] is False
    _join(s, biz, COLLEAGUE, C_ACC, "besa@other.al", role="agent")
    joined = {m["user_id"]: m for m in run(business.members(biz))}
    assert joined[COLLEAGUE]["work_email"] == "besa@other.al" and joined[COLLEAGUE]["company_email"] is False
    colleague = replace(biz, actor=replace(biz.actor, user_id=COLLEAGUE))
    with pytest.raises(Forbidden):  # an agent cannot invite
        run(business.invite_member(SETTINGS, colleague, business.InviteIn(email="x@acme-homes.al")))


def test_team_change_remove_and_leave(s) -> None:
    biz = _open(s)
    _join(s, biz, COLLEAGUE, C_ACC, "besa@acme-homes.al")
    assert {m["role"] for m in run(business.members(biz))} == {"owner", "agent"}
    colleague = replace(biz, actor=replace(biz.actor, user_id=COLLEAGUE))
    run(business.change_member(biz, COLLEAGUE, business.MemberPatch(role="manager")))
    with pytest.raises(Forbidden):  # nobody removes the owner
        run(business.remove_member(biz, OWNER))
    assert run(business.remove_member(colleague, COLLEAGUE)) == []   # leaving on their own
    assert len(run(business.members(biz))) == 1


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
    _join(s, biz, COLLEAGUE, C_ACC, "besa@acme-homes.al")
    assert run(_socket_refusal(COLLEAGUE, C_ACC, acc)) is None
    assert run(_socket_refusal(COLLEAGUE, C_ACC, C_ACC)) is None
    run(business.remove_member(biz, COLLEAGUE))
    assert run(_socket_refusal(COLLEAGUE, C_ACC, acc)) == "cannot act for that account"
    s.run(f"UPDATE identity.users SET status = 'suspended' WHERE id = '{COLLEAGUE}'")
    assert run(_socket_refusal(COLLEAGUE, C_ACC, C_ACC)) == "account not active"


def test_staff_see_every_invitation_with_its_email_status(s) -> None:
    biz = _open(s)
    _verify_domain(s, biz)
    run(business.invite_member(SETTINGS, biz, business.InviteIn(email="arben@acme-homes.al", role="agent")))
    _join(s, biz, COLLEAGUE, C_ACC, "besa@acme-homes.al")
    s.run("INSERT INTO notify.email_log (to_email, subject, kind, status) VALUES "
          "('arben@acme-homes.al', 'x', 'team_invite', 'bounced');")
    view = run(business.staff_invites())
    rows = {r["work_email"]: r for r in view["items"]}
    assert rows["arben@acme-homes.al"]["state"] == "waiting" and rows["arben@acme-homes.al"]["email_status"] == "bounced"
    assert rows["besa@acme-homes.al"]["state"] == "accepted" and rows["besa@acme-homes.al"]["company"] == "Acme Homes"
    assert view["last_30_days"]["waiting"] >= 1 and view["last_30_days"]["accepted"] >= 1
    assert [r["work_email"] for r in run(business.staff_invites(q="arben"))["items"]] == ["arben@acme-homes.al"]
    assert all(r["state"] == "accepted" for r in run(business.staff_invites(state="accepted"))["items"])
    with pytest.raises(ValidationFailed):
        run(business.staff_invites(state="nope"))


def test_an_invitation_to_a_proved_address_shows_in_notifications_and_accepts_inside(s) -> None:
    biz = _open(s)
    _verify_domain(s, biz)
    # Besa's account has proved this work address, so she also sees the invitation inside VENDII.
    s.run(f"UPDATE identity.users SET email = 'besa@acme-homes.al', email_verified_at = now() WHERE id = '{COLLEAGUE}';")
    run(business.invite_member(SETTINGS, biz, business.InviteIn(email="besa@acme-homes.al", role="agent")))
    assert s.run(f"SELECT title_key || ' ' || link FROM notify.notifications WHERE account_id = '{C_ACC}' "
                 "AND kind = 'team_invite'") == "notify.team_invite /account/team-invites"
    besa = ctx(COLLEAGUE, C_ACC)
    [mine] = run(business.my_invites(besa))
    assert (mine["company"], mine["role"], mine["work_email"]) == ("Acme Homes", "agent", "besa@acme-homes.al")
    with pytest.raises(NotFound):  # someone else can't take it by id
        run(business.accept_my_invite(ctx(OWNER, O_ACC), mine["id"]))
    out = run(business.accept_my_invite(besa, mine["id"]))
    assert out["company"] == "Acme Homes" and out["role"] == "agent"
    assert run(business.my_invites(besa)) == []
    assert COLLEAGUE in {m["user_id"] for m in run(business.members(biz))}


def test_an_unproved_address_gets_no_notification_until_it_is_proved(s) -> None:
    biz = _open(s)
    _verify_domain(s, biz)
    s.run(f"UPDATE identity.users SET email = 'besa@acme-homes.al', email_verified_at = NULL WHERE id = '{COLLEAGUE}';")
    run(business.invite_member(SETTINGS, biz, business.InviteIn(email="besa@acme-homes.al")))
    assert s.run(f"SELECT count(*) FROM notify.notifications WHERE account_id = '{C_ACC}'") == "0"
    assert run(business.my_invites(ctx(COLLEAGUE, C_ACC))) == []
    # She proves the address (e.g. signs up with it): the waiting invitation reaches her notifications.
    s.run(f"UPDATE identity.users SET email_verified_at = now() WHERE id = '{COLLEAGUE}';")

    async def go() -> int:
        from vendii.core import db as core_db

        async with core_db.engine().begin() as conn:
            return await business.notify_pending_invites(conn, COLLEAGUE)
    assert run(go()) == 1
    assert s.run(f"SELECT count(*) FROM notify.notifications WHERE account_id = '{C_ACC}' AND kind = 'team_invite'") == "1"
