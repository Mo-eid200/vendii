"""Plans, monthly allowances, passes, the Q-pip team workspace (SSO, webhook → notifications, sync) and
chat translation paid from AI credits."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import uuid

import jwt
import pytest
from pydantic import SecretStr

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Forbidden, NotFound, QuotaExceeded  # noqa: E402
from vendii.modules.ai import llm  # noqa: E402
from vendii.modules.billing import quota  # noqa: E402
from vendii.modules.billing import service as billing  # noqa: E402
from vendii.modules.integrations import qpip, workspace  # noqa: E402
from vendii.modules.messaging import agent, presence, translate  # noqa: E402
from vendii.modules.messaging import service as messaging  # noqa: E402
from vendii.modules.negotiation import service as negotiation  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

OWNER, MEMBER, BUYER = (uuid.UUID(f"00000000-0000-7000-8000-0000000e000{i}") for i in (1, 2, 3))
O_ACC, M_ACC, B_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000e001{i}") for i in (1, 2, 3))
ORG, ORG_ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0021"), uuid.UUID("00000000-0000-7000-8000-0000000e0022")
LID = uuid.UUID("00000000-0000-7000-8000-0000000e0031")
SETTINGS = Settings.model_construct(env="dev", ai_base_url="", ai_model="", ai_api_key=SecretStr(""),
                                    qpip_base_url="http://q-pip:8080", qpip_public_url="https://chat.vendii.test",
                                    qpip_platform_key=SecretStr("k" * 32), qpip_webhook_url="http://api:8000/v1/hook",
                                    public_web_url="http://localhost:3000")
HOOK_SECRET = "whsec_test_secret"


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    pushed: list[tuple[str, dict]] = []

    async def nothing(*a, **k):
        return None

    async def push(account, event):
        pushed.append((str(account), event))

    async def offline(*a, **k):
        return (False, False)

    monkeypatch.setattr(vredis, "rate_limit", nothing)
    monkeypatch.setattr(notify_service, "push_realtime", push)
    monkeypatch.setattr(presence, "live_state", offline)
    sess = pgsession.Session()
    sess.pushed = pushed  # type: ignore[attr-defined]
    pgsession.patch_db(sess)
    sess.begin()
    sess.run("UPDATE admin.settings SET value = '0' WHERE key = 'billing.vat_pct'")  # amounts below are net; VAT has its own tests
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at, locale) VALUES
        ('{OWNER}', 'owner@p.test', now(), 'sq'), ('{MEMBER}', 'member@p.test', now(), 'ar'),
        ('{BUYER}', 'buyer@p.test', now(), 'en');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{O_ACC}', 'individual', '{OWNER}', 'Arta', 'AL'), ('{M_ACC}', 'individual', '{MEMBER}', 'Mona', 'AL'),
        ('{B_ACC}', 'individual', '{BUYER}', 'Bledi', 'AL');
      INSERT INTO identity.organizations (id, kind, legal_name, trade_name, country_code)
        VALUES ('{ORG}', 'real_estate_agency', 'Arta Homes Sh.p.k.', 'Arta Homes', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code)
        VALUES ('{ORG_ACC}', 'organization', '{ORG}', 'Arta Homes', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
        ('{ORG}', '{OWNER}', 'owner'), ('{ORG}', '{MEMBER}', 'member');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9996, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_negotiable, location_id, status, published_at, attributes)
      SELECT '{LID}', '{O_ACC}', '{OWNER}', 'owner', 'real_estate', c.id, 'sale', 9996, 'AL', 'Flat in Blloku',
        'Nice flat', 'en', 12000000, 'EUR', 12000000, true, l.id, 'active', now(), '{{"area_m2": 96}}'
        FROM catalog.categories c, geo.locations l WHERE c.path = 'real_estate.residential.apartments'
         AND l.country_code = 'AL' LIMIT 1;
    """)
    yield sess
    sess.rollback()
    sess.close()


def used(s, account, metric):
    return int(s.run(f"SELECT coalesce(sum(used), 0) FROM payment.usage WHERE account_id = '{account}' AND metric = '{metric}'"))


async def _consume(account, metric, ref, strict=False):
    async with __import__("vendii.core.db", fromlist=["db"]).engine().begin() as conn:
        return await quota.consume(conn, account, metric, ref=ref, strict=strict)


# --- allowances ------------------------------------------------------------------------------------------------

def test_free_plan_allowance_is_counted_once_per_ref_and_alerts_once(s) -> None:
    for i in range(3):
        assert run(_consume(B_ACC, "agent_negotiations", f"negotiation:{i}:buyer"))
    assert run(_consume(B_ACC, "agent_negotiations", "negotiation:0:buyer"))  # same negotiation: not counted again
    assert used(s, B_ACC, "agent_negotiations") == 3
    assert run(_consume(B_ACC, "agent_negotiations", "negotiation:9:buyer")) is False
    with pytest.raises(QuotaExceeded) as e:
        run(_consume(B_ACC, "agent_negotiations", "negotiation:10:buyer", strict=True))
    assert e.value.status == 402 and e.value.details["limit"] == 3
    assert s.run(f"SELECT count(*) FROM notify.notifications WHERE account_id = '{B_ACC}' AND kind = 'quota_reached'") == "1"


def test_setting_an_agent_on_a_negotiation_uses_one_and_refuses_when_used_up(s) -> None:
    out = run(negotiation.open_negotiation(ctx(BUYER, B_ACC), negotiation.OpenIn(listing_id=LID, amount=10_000_000)))
    nid = uuid.UUID(str(out["negotiation_id"]))
    body = negotiation.MandateIn(reservation_amount=11_000_000, opening_amount=10_000_000)
    run(negotiation.set_mandate(SETTINGS, ctx(BUYER, B_ACC), nid, body))
    run(negotiation.set_mandate(SETTINGS, ctx(BUYER, B_ACC), nid, body))  # changed again: still one
    assert used(s, B_ACC, "agent_negotiations") == 1
    s.run(f"UPDATE payment.usage SET used = 3 WHERE account_id = '{B_ACC}' AND metric = 'agent_negotiations'")
    s.run(f"DELETE FROM payment.usage_events WHERE account_id = '{B_ACC}'")
    with pytest.raises(QuotaExceeded):
        run(negotiation.set_mandate(SETTINGS, ctx(BUYER, B_ACC), nid, body))


# --- passes ------------------------------------------------------------------------------------------------------

def test_buying_pro_raises_limits_renewing_extends_and_expiry_falls_back_to_free(s) -> None:
    c = ctx(BUYER, B_ACC)
    mine = run(billing.mine(c))
    assert mine["plan"]["key"] == "free" and mine["meters"]["agent_negotiations"]["limit"] == 3
    assert {o["key"] for o in mine["options"]} == {"free", "agent", "pro"}
    out = run(billing.subscribe(SETTINGS, c, "pro", "en"))
    assert out["provider"] == "test" and out["redirect_url"] is None
    run(billing.pay_test(SETTINGS, c, out["subscription_id"]))
    mine = run(billing.mine(c))
    assert mine["plan"]["key"] == "pro" and mine["meters"]["agent_negotiations"]["limit"] == 30
    end1 = s.run(f"SELECT current_period_end FROM payment.subscriptions WHERE account_id = '{B_ACC}' AND status = 'active'")
    again = run(billing.subscribe(SETTINGS, c, "pro", "en"))
    run(billing.pay_test(SETTINGS, c, again["subscription_id"]))
    assert s.run(f"SELECT count(*) FROM payment.subscriptions WHERE account_id = '{B_ACC}' AND status = 'active'") == "1"
    assert s.run(f"SELECT current_period_start = CAST('{end1}' AS timestamptz) FROM payment.subscriptions "
                 f"WHERE account_id = '{B_ACC}' AND status = 'active'") == "t"
    assert s.run(f"SELECT count(*) FROM core.outbox_events WHERE event_type = 'subscription.activated' "
                 f"AND aggregate_id = '{B_ACC}'") == "2"
    assert run(billing.cancel(c))["ends_at"]
    s.run(f"UPDATE payment.subscriptions SET current_period_end = now() - interval '1 minute' WHERE account_id = '{B_ACC}' "
          "AND status = 'active'")
    assert run(_tick()) >= 1
    assert run(billing.mine(c))["plan"]["key"] == "free"
    assert s.run(f"SELECT count(*) FROM notify.notifications WHERE account_id = '{B_ACC}' AND kind = 'plan_ended'") == "1"


def test_agent_plan_gives_20_negotiations_and_sits_between_free_and_pro(s) -> None:
    c = ctx(BUYER, B_ACC)
    options = run(billing.mine(c))["options"]
    assert [o["key"] for o in options] == ["free", "agent", "pro"]  # the next step up after Free is the small one
    agent = next(o for o in options if o["key"] == "agent")
    assert agent["agent_negotiations"] == 20 and agent["price_amount"] > 0
    out = run(billing.subscribe(SETTINGS, c, "agent", "en"))
    run(billing.pay_test(SETTINGS, c, out["subscription_id"]))
    mine = run(billing.mine(c))
    assert mine["plan"]["key"] == "agent" and mine["meters"]["agent_negotiations"] == {"used": 0, "limit": 20, "left": 20}


async def _tick():
    async with __import__("vendii.core.db", fromlist=["db"]).engine().begin() as conn:
        return await billing.tick(conn)


def test_only_owner_or_admin_buys_for_a_business_and_plans_match_the_account_kind(s) -> None:
    from vendii.core.errors import ValidationFailed

    with pytest.raises(Forbidden):
        run(billing.subscribe(SETTINGS, ctx(MEMBER, ORG_ACC), "business", "en"))
    with pytest.raises(ValidationFailed):
        run(billing.subscribe(SETTINGS, ctx(OWNER, ORG_ACC), "pro", "en"))
    assert run(billing.subscribe(SETTINGS, ctx(OWNER, ORG_ACC), "business", "en"))["total"] == 2900


# --- team workspace ------------------------------------------------------------------------------------------------

@pytest.fixture
def fake_qpip(monkeypatch):
    calls: list[tuple] = []

    async def ensure(settings, account_id, **kw):
        calls.append(("ensure", str(account_id), kw))
        return {"company": {"id": "t_arta", "status": "active", "plan": {"id": kw["plan_id"]}}, "created": True,
                "sso_secret": "sso-secret-0123456789abcdef-0123456789", "webhook": {"id": "wh_1", "url": SETTINGS.qpip_webhook_url,
                                                                          "secret": HOOK_SECRET}}

    async def update(settings, account_id, **patch):
        calls.append(("update", str(account_id), patch))
        return {}

    async def set_person(settings, account_id, user_id, *, disabled):
        calls.append(("person", str(user_id), disabled))
        return {"found": True, "disabled": disabled}

    monkeypatch.setattr(qpip, "ensure_company", ensure)
    monkeypatch.setattr(qpip, "update_company", update)
    monkeypatch.setattr(qpip, "set_person", set_person)
    return calls


def _signed(body: dict, secret: str = HOOK_SECRET, ts: int | None = None) -> tuple[bytes, str, str]:
    raw = json.dumps(body).encode()
    t = str(ts or int(time.time()))
    return raw, t, "sha256=" + hmac.new(secret.encode(), f"{t}.".encode() + raw, hashlib.sha256).hexdigest()


def test_workspace_sso_roles_webhook_to_bell_and_member_removal(s, fake_qpip) -> None:
    with pytest.raises(Forbidden):  # members cannot turn it on
        run(workspace.enable(SETTINGS, ctx(MEMBER, M_ACC), ORG_ACC))
    ws = run(workspace.enable(SETTINGS, ctx(OWNER, O_ACC), ORG_ACC))
    assert ws["workspace"]["tenant_id"] == "t_arta" and ws["workspace"]["plan_id"] == "free"
    assert fake_qpip[0][2]["allowed_origins"] == ["http://localhost:3000"]
    # The admin Q-pip makes is the owner who signs in with SSO, not a second copy of them.
    assert fake_qpip[0][2]["admin_external_id"] == f"user:{OWNER}"
    assert "sso-secret" not in s.run("SELECT encode(sso_secret_enc, 'escape') FROM integrations.qpip_workspaces")

    tok = run(workspace.token(SETTINGS, ctx(MEMBER, M_ACC), ORG_ACC))
    claims = jwt.decode(tok["token"], "sso-secret-0123456789abcdef-0123456789", algorithms=["HS256"], audience=tok["tenant_id"])
    assert claims["sub"] == f"user:{MEMBER}" and claims["role"] == "employee" and claims["lang"] == "ar"
    assert claims["exp"] - claims["iat"] == 300
    owner_claims = jwt.decode(run(workspace.token(SETTINGS, ctx(OWNER, O_ACC), ORG_ACC))["token"],
                              "sso-secret-0123456789abcdef-0123456789", algorithms=["HS256"], audience=tok["tenant_id"])
    assert owner_claims["role"] == "admin"
    assert owner_claims["jti"] != claims["jti"], "every SSO token is single use"
    with pytest.raises(NotFound):  # not in the business
        run(workspace.token(SETTINGS, ctx(BUYER, B_ACC), ORG_ACC))

    event = {"id": "evt_1", "type": "notification", "tenant_id": "t_arta", "data": {
        "recipient": {"external_id": f"user:{MEMBER}"}, "online": False,
        "conversation": {"id": "c_1", "title": "Sales"}, "message": {"preview": "Client at 5pm"},
        "sender": {"name": "Arta"}}}
    raw, ts, sig = _signed(event)
    assert run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig)) == {"status": "notified"}
    assert run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig)) == {"status": "duplicate"}
    row = s.query(f"SELECT kind, link, params FROM notify.notifications WHERE account_id = '{M_ACC}'", {})[0]
    assert row["kind"] == "team_message" and "c=c_1" in row["link"]
    assert any(a == str(M_ACC) and e["type"] == "notification" for a, e in s.pushed)
    raw2, ts2, sig2 = _signed({**event, "id": "evt_2"}, secret="wrong")
    with pytest.raises(Forbidden):  # forged
        run(workspace.handle_webhook(SETTINGS, raw2, timestamp=ts2, signature=sig2))
    raw2, ts2, sig2 = _signed({**event, "id": "evt_3"}, ts=int(time.time()) - 3600)
    with pytest.raises(Forbidden):  # replayed long after
        run(workspace.handle_webhook(SETTINGS, raw2, timestamp=ts2, signature=sig2))

    # Removed from the business: no token, no notifications.
    s.run(f"UPDATE identity.organization_members SET removed_at = now() WHERE user_id = '{MEMBER}'")
    with pytest.raises(NotFound):
        run(workspace.token(SETTINGS, ctx(MEMBER, M_ACC), ORG_ACC))
    raw, ts, sig = _signed({**event, "id": "evt_4"})
    assert run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig)) == {"status": "not_a_member"}
    assert run(workspace.sign_out_person(SETTINGS, ORG_ACC, MEMBER)) == "disabled"


def test_workspace_follows_the_business_plan_and_needs_one_that_includes_it(s, fake_qpip) -> None:
    run(workspace.enable(SETTINGS, ctx(OWNER, O_ACC), ORG_ACC))
    assert run(workspace.sync_plan(SETTINGS, ORG_ACC)) == "unchanged"
    out = run(billing.subscribe(SETTINGS, ctx(OWNER, ORG_ACC), "business", "en"))
    run(billing.pay_test(SETTINGS, ctx(OWNER, ORG_ACC), out["subscription_id"]))
    assert run(workspace.sync_plan(SETTINGS, ORG_ACC)) == "synced"
    assert fake_qpip[-1] == ("update", str(ORG_ACC), {"plan_id": "business", "status": "active"})
    s.run(f"UPDATE identity.accounts SET status = 'suspended' WHERE id = '{ORG_ACC}'")
    run(workspace.sync_plan(SETTINGS, ORG_ACC))
    assert fake_qpip[-1][2]["status"] == "suspended"
    assert s.run(f"SELECT status FROM integrations.qpip_workspaces WHERE account_id = '{ORG_ACC}'") == "suspended"
    s.run(f"UPDATE identity.accounts SET status = 'active' WHERE id = '{ORG_ACC}'")
    s.run("UPDATE payment.plans SET entitlements = entitlements || '{\"workspace\": false}' WHERE key = 'business'")
    with pytest.raises(QuotaExceeded):  # a plan without the workspace cannot turn it on
        run(workspace.enable(SETTINGS, ctx(OWNER, O_ACC), ORG_ACC))


# --- AI credits: translation and assistant replies ----------------------------------------------------------------

def test_messages_are_translated_for_readers_of_another_language_until_credits_run_out(s, monkeypatch) -> None:
    calls = []

    async def fake_translate(settings, text, target, **kw):
        calls.append(target)
        return {"text": f"[{target}] {text}", "source_lang": "en", "skipped": False}

    monkeypatch.setattr(qpip, "translate", fake_translate)
    s.run(f"UPDATE identity.users SET locale = 'sq' WHERE id = '{OWNER}'")
    out = run(messaging.start_listing_conversation(ctx(BUYER, B_ACC), messaging.StartIn(
        listing_id=LID, body="Is the flat still available?", client_message_id=uuid.uuid4().hex)))
    cid = uuid.UUID(str(out["conversation_id"]))
    mid = uuid.UUID(s.run(f"SELECT id FROM messaging.messages WHERE conversation_id = '{cid}'"))
    assert run(translate.on_message(SETTINGS, cid, mid)) == {"sq": "translated"}
    assert s.run(f"SELECT text FROM messaging.message_translations WHERE message_id = '{mid}'") == \
        "[sq] Is the flat still available?"
    assert used(s, O_ACC, "ai_credits") == 1
    assert any(e["type"] == "message.translated" for _, e in s.pushed)
    run(translate.on_message(SETTINGS, cid, mid))  # redelivered event: no second charge, no second call
    assert used(s, O_ACC, "ai_credits") == 1 and calls == ["sq"]
    s.run(f"UPDATE payment.usage SET used = 100 WHERE account_id = '{O_ACC}' AND metric = 'ai_credits'")
    out2 = run(messaging.send(ctx(BUYER, B_ACC), cid, messaging.SendIn(body="Can I visit on Friday?",
                                                                               client_message_id=uuid.uuid4().hex)))
    assert run(translate.on_message(SETTINGS, cid, uuid.UUID(str(out2["id"])))) == {"sq": "no_credits"}


def test_ai_replies_use_credits_and_fall_back_to_rules_when_they_run_out(s, monkeypatch) -> None:
    async def fake_chat(settings, system, messages, **kw):
        return {"reply": "Yes, it is still available.", "handoff": False}

    monkeypatch.setattr(llm, "enabled", lambda settings: True)
    monkeypatch.setattr(llm, "chat_json", fake_chat)
    out = run(agent.preview(SETTINGS, ctx(OWNER, O_ACC), "Is it available?", LID))
    assert out["reply"] == "Yes, it is still available." and used(s, O_ACC, "ai_credits") == 1
    s.run(f"UPDATE payment.usage SET used = 100 WHERE account_id = '{O_ACC}' AND metric = 'ai_credits'")
    out = run(agent.preview(SETTINGS, ctx(OWNER, O_ACC), "Is it available?", LID))
    assert out["reply"] != "Yes, it is still available." and used(s, O_ACC, "ai_credits") == 100
