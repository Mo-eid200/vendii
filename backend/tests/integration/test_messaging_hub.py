"""The messaging hub on Q-pip: set-up (adopting the support company), who signs in as what, listing chats opened
only by VENDII and closed when the listing ends, a business handing a chat to another person, the hub's webhook,
the floating messages button, and VENDII's own messenger closing chats about listings that ended."""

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
from vendii.core.errors import Forbidden, NotFound, UpstreamFailed, ValidationFailed  # noqa: E402
from vendii.modules.integrations import hub, qpip, workspace  # noqa: E402
from vendii.modules.messaging import presence  # noqa: E402
from vendii.modules.messaging import service as messaging  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

STAFF, AGENT, BUYER, SELLER, MANAGER, SALES = (uuid.UUID(f"00000000-0000-7000-8000-0000000f000{i}") for i in range(1, 7))
ACC = {u: uuid.UUID(str(u)[:-4] + "1" + str(u)[-3:]) for u in (STAFF, AGENT, BUYER, SELLER, MANAGER, SALES)}
ORG, ORG_ACC = uuid.UUID("00000000-0000-7000-8000-0000000f0021"), uuid.UUID("00000000-0000-7000-8000-0000000f0022")
LID, ORG_LID = uuid.UUID("00000000-0000-7000-8000-0000000f0031"), uuid.UUID("00000000-0000-7000-8000-0000000f0032")
SETTINGS = Settings.model_construct(env="dev", qpip_base_url="http://q-pip:8080", qpip_public_url="https://chat.vendii.test",
                                    qpip_platform_key=SecretStr("k" * 32), qpip_webhook_url="http://api:8000/v1/hook",
                                    public_web_url="https://vendii.test", s3_public_url="https://media.vendii.test")
SSO = "hub-sso-secret-0123456789abcdef-0123456789"
HOOK = "whsec_hub_secret"


def ctx(user: uuid.UUID, *, mfa: bool = False, acting: uuid.UUID | None = None) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=acting or ACC[user], locale="en", mfa=mfa),
                          trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def nothing(*a, **k):
        return None

    async def offline(*a, **k):
        return (False, False)

    monkeypatch.setattr(vredis, "rate_limit", nothing)
    monkeypatch.setattr(notify_service, "push_realtime", nothing)
    monkeypatch.setattr(presence, "live_state", offline)
    monkeypatch.setattr("vendii.config.get_settings", lambda: SETTINGS)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    names = {STAFF: "Sara", AGENT: "Ardit", BUYER: "Bledi", SELLER: "Elira", MANAGER: "Mira", SALES: "Sokol"}
    users = ", ".join(f"('{u}', '{n.lower()}@h.test', now(), 'en')" for u, n in names.items())
    accs = ", ".join(f"('{ACC[u]}', 'individual', '{u}', '{n}', 'AL')" for u, n in names.items())
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at, locale) VALUES {users};
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES {accs};
      INSERT INTO identity.organizations (id, kind, legal_name, trade_name, country_code)
        VALUES ('{ORG}', 'dealership', 'Auto Tirana Sh.p.k.', 'Auto Tirana', 'AL');
      INSERT INTO identity.accounts (id, kind, organization_id, display_name, country_code)
        VALUES ('{ORG_ACC}', 'organization', '{ORG}', 'Auto Tirana', 'AL');
      INSERT INTO identity.organization_members (organization_id, user_id, role) VALUES
        ('{ORG}', '{MANAGER}', 'owner'), ('{ORG}', '{SALES}', 'agent');
      INSERT INTO admin.staff_members (user_id, role_key) VALUES ('{STAFF}', 'owner'), ('{AGENT}', 'support');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9995, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_negotiable, location_id, status, published_at, attributes)
      SELECT v.id, v.acc, v.by, 'owner', 'real_estate', c.id, 'sale', 9995, 'AL', v.title, 'Nice', 'en', 12000000, 'EUR',
             12000000, true, l.id, 'active', now(), '{{}}'
        FROM (VALUES ('{LID}'::uuid, '{ACC[SELLER]}'::uuid, '{SELLER}'::uuid, 'Flat in Blloku'),
                     ('{ORG_LID}'::uuid, '{ORG_ACC}'::uuid, '{MANAGER}'::uuid, 'Flat by Auto Tirana')) AS v(id, acc, by, title),
             catalog.categories c, (SELECT id FROM geo.locations WHERE country_code = 'AL' LIMIT 1) l
       WHERE c.path = 'real_estate.residential.apartments';
      UPDATE listing.listings SET public_code = 'RE1001' WHERE id = '{LID}';
      UPDATE admin.settings SET value = '"t_support"' WHERE key = 'qpip.support_tenant_id';
    """)
    yield sess
    sess.rollback()
    sess.close()


@pytest.fixture
def q(monkeypatch):
    """A small Q-pip: the integration API calls VENDII makes, answered like Q-pip does."""
    state: dict = {"calls": [], "deals": {}, "people": {}, "teams": {}, "locked": set(), "hook_shown": False, "posts": []}

    async def call(settings, method, path, body=None, **kw):
        state["calls"].append((method, path, body))
        assert path.startswith(f"/integrations/companies/{qpip.HUB_REF}")
        rest = path[len(f"/integrations/companies/{qpip.HUB_REF}"):]
        if method == "PUT" and rest == "":
            if body.get("adopt_tenant_id") == "t_missing":
                raise UpstreamFailed("Q-pip refused the request (404 NOT_FOUND)", code="workspace_failed",
                                     details={"status": 404, "qpip_code": "NOT_FOUND"})
            hook = {"id": "wh_hub", "url": body.get("webhook_url")}
            if not state["hook_shown"]:
                hook["secret"] = HOOK
                state["hook_shown"] = True
            return {"company": {"id": body.get("adopt_tenant_id") or "t_hub", "status": "active"}, "created": False,
                    "sso_secret": SSO, "webhook": hook}
        if rest == "/teams":
            for t in body["teams"]:
                state["teams"][t["name"]] = t.get("members", state["teams"].get(t["name"], []))
            return {"teams": [{"name": n, "members": len(m)} for n, m in state["teams"].items()]}
        if rest.startswith("/people/"):
            state["people"][rest[8:]] = body
            return {"person": {"external_id": rest[8:], "role": body.get("role")}}
        if rest == "/overview":
            staff = [{"external_id": k, "name": v.get("name"), "role": v["role"]} for k, v in state["people"].items()
                     if v.get("role") in {"agent", "admin"}]
            return {"people": {"staff": len(staff)}, "staff": staff, "teams": []}
        if rest.startswith("/deals/") and rest.endswith("/messages"):
            key = rest[7:-9]
            if key.split(":")[1] in state["locked"]:
                raise UpstreamFailed("Q-pip refused the request (409 LOCKED)", code="chat_closed", details={"status": 409})
            state["posts"].append({"deal": key, **body})
            return {"message": {"id": len(state["posts"])}}
        if rest.startswith("/deals/"):
            key = rest[7:]
            created = key not in state["deals"]
            if created:
                state["deals"][key] = {"id": f"c_{len(state['deals']) + 1}"}
            state["deals"][key].update(context=body["context"], members=body["members"], message=body.get("message"),
                                       scopes=body.get("scopes"))
            return {"conversation_id": state["deals"][key]["id"], "created": created,
                    "locked": body["context"]["ref"] in state["locked"]}
        if rest == "/contexts/close":
            state["locked"].add(body["ref"])
            return {"closed": 1}
        if rest == "/contexts/reopen":
            state["locked"].discard(body["ref"])
            return {"reopened": 1}
        if rest == "/reported":
            return {"deals": []}
        raise AssertionError(f"unexpected call {method} {path}")

    monkeypatch.setattr(qpip, "_call", call)
    return state


def _signed(body: dict, secret: str = HOOK) -> tuple[bytes, str, str]:
    raw = json.dumps(body).encode()
    t = str(int(time.time()))
    return raw, t, "sha256=" + hmac.new(secret.encode(), f"{t}.".encode() + raw, hashlib.sha256).hexdigest()


def _set(s, key: str, value: str) -> None:
    s.run(f"UPDATE admin.settings SET value = '{value}' WHERE key = '{key}'")


# --- set-up -----------------------------------------------------------------------------------------------------

def test_connect_adopts_the_support_company_sets_up_teams_and_staff_and_keeps_secrets_sealed(s, q) -> None:
    out = run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    assert out["connected"] and out["tenant_id"] == "t_support", "the support company made by hand is kept"
    put = next(c for c in q["calls"] if c[0] == "PUT" and c[1].endswith("vendii:hub"))
    assert put[2]["adopt_tenant_id"] == "t_support" and put[2]["allowed_origins"] == ["https://vendii.test"]
    assert set(q["teams"]) == {t["name"] for t in hub.SUPPORT_TEAMS}
    assert q["people"][f"user:{STAFF}"]["role"] == "admin" and q["people"][f"user:{AGENT}"]["role"] == "agent"
    raw = s.run("SELECT encode(sso_secret_enc, 'escape') || encode(webhook_secret_enc, 'escape') FROM integrations.qpip_hub")
    assert SSO not in raw and HOOK not in raw
    assert s.run("SELECT value #>> '{}' FROM admin.settings WHERE key = 'qpip.support_tenant_id'") == "t_support"

    # Connecting again keeps the webhook secret Q-pip showed once, and a person who lost the role goes back to customer.
    s.run(f"DELETE FROM admin.staff_members WHERE user_id = '{AGENT}'")
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    assert q["people"][f"user:{AGENT}"]["role"] == "customer"
    assert s.run("SELECT webhook_secret_enc IS NOT NULL FROM integrations.qpip_hub") == "t"


def test_a_wrong_support_company_id_says_which_setting_to_fix(s, q) -> None:
    s.run("UPDATE admin.settings SET value = '\" t_missing \"' WHERE key = 'qpip.support_tenant_id'")
    with pytest.raises(ValidationFailed) as e:
        run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    assert e.value.code == "support_company_not_found" and "t_missing" in e.value.message
    assert s.run("SELECT count(*) FROM integrations.qpip_hub") == "0", "no second company made behind the owner's back"


def test_a_support_company_id_pasted_on_the_hub_page_wins_and_is_kept(s, q) -> None:
    s.run("UPDATE admin.settings SET value = '\"t_missing\"' WHERE key = 'qpip.support_tenant_id'")
    with pytest.raises(ValidationFailed) as e:
        run(hub.connect(SETTINGS, ctx(STAFF, mfa=True), support_tenant_id="not an id"))
    assert e.value.code == "support_company_id_invalid" and not q["calls"]
    out = run(hub.connect(SETTINGS, ctx(STAFF, mfa=True), support_tenant_id='  "t_KPlgNUjcKORj_ZVd" '))
    assert out["connected"] and out["tenant_id"] == "t_KPlgNUjcKORj_ZVd"
    put = next(c for c in q["calls"] if c[0] == "PUT" and c[1].endswith("vendii:hub"))
    assert put[2]["adopt_tenant_id"] == "t_KPlgNUjcKORj_ZVd", "the pasted id beats the stale setting"
    assert s.run("SELECT value #>> '{}' FROM admin.settings WHERE key = 'qpip.support_tenant_id'") == "t_KPlgNUjcKORj_ZVd"


def test_an_empty_box_on_the_hub_page_makes_a_new_company_whatever_the_setting_says(s, q) -> None:
    s.run("UPDATE admin.settings SET value = '\"t_missing\"' WHERE key = 'qpip.support_tenant_id'")
    out = run(hub.connect(SETTINGS, ctx(STAFF, mfa=True), support_tenant_id="  "))
    put = next(c for c in q["calls"] if c[0] == "PUT" and c[1].endswith("vendii:hub"))
    assert not put[2].get("adopt_tenant_id") and out["tenant_id"] == "t_hub"


def test_who_signs_in_as_what(s, q) -> None:
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))

    def role(user, mfa=False):
        tok = run(hub.token(SETTINGS, ctx(user, mfa=mfa)))
        claims = jwt.decode(tok["token"], SSO, algorithms=["HS256"], audience="t_support")
        assert claims["sub"] == f"user:{user}" and claims["exp"] - claims["iat"] == 300
        return claims["role"]

    assert role(BUYER) == "customer"
    assert role(AGENT) == "customer", "staff powers only after the authenticator code"
    assert role(AGENT, mfa=True) == "agent"
    assert role(STAFF, mfa=True) == "admin"
    assert hub.hub_role(frozenset({"messaging.write", "staff.read"}), mfa_ok=True) == "admin"
    assert hub.hub_role(frozenset({"finance.read"}), mfa_ok=True) == "customer"


# --- listing chats -------------------------------------------------------------------------------------------

def test_listing_chat_goes_to_vendii_messenger_until_the_hub_is_chosen(s, q) -> None:
    with pytest.raises(ValidationFailed):  # VENDII's messenger needs a first message
        run(hub.start_listing_chat(SETTINGS, ctx(BUYER), LID, None, None))
    out = run(hub.start_listing_chat(SETTINGS, ctx(BUYER), LID, "Is it free?", "client-0001"))
    assert out["provider"] == "vendii" and not q["calls"]

    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    with pytest.raises(ValidationFailed):
        run(hub.save_settings(ctx(STAFF, mfa=True), provider_value="mail", dock_value=None))
    assert run(hub.dock(SETTINGS, ctx(BUYER)))["listing_chats"] == "vendii", "the page keeps its message box"
    run(hub.save_settings(ctx(STAFF, mfa=True), provider_value="qpip", dock_value=None))
    assert run(hub.dock(SETTINGS, ctx(BUYER)))["listing_chats"] == "hub", "the page can open the bar at once"
    # "Message the seller" with nothing written yet: the chat opens empty for the buyer to write in the bar.
    empty = run(hub.start_listing_chat(SETTINGS, ctx(BUYER), LID, None, None))
    assert empty["provider"] == "qpip" and empty["created"] is True
    assert q["deals"][hub.deal_key(LID, ACC[BUYER])].get("message") is None, "nothing is sent for the buyer"
    out = run(hub.start_listing_chat(SETTINGS, ctx(BUYER), LID, "Hello", "client-0002"))
    assert out == {"provider": "qpip", "space": "vendii", "conversation_id": "c_1", "created": False, "locked": False}
    deal = q["deals"][hub.deal_key(LID, ACC[BUYER])]
    assert [(m["external_id"], m["side"]) for m in deal["members"]] == [(f"user:{BUYER}", "buyer"), (f"user:{SELLER}", "seller")]
    assert deal["context"]["url"] == "https://vendii.test/l/RE1001" and deal["context"]["price"] == "120,000 EUR"
    assert deal["message"]["from"] == f"user:{BUYER}"
    assert deal["scopes"] == [f"acc:{ACC[BUYER]}", f"acc:{ACC[SELLER]}"], "whose chat it is: the buyer's and the seller's accounts"
    again = run(hub.start_listing_chat(SETTINGS, ctx(BUYER), LID, None, None))
    assert again["conversation_id"] == "c_1" and not again["created"]
    assert s.run("SELECT count(*) FROM integrations.qpip_deals") == "1"
    with pytest.raises(ValidationFailed):  # your own listing
        run(hub.open_listing_chat(SETTINGS, ctx(SELLER), LID))
    s.run(f"INSERT INTO identity.blocks VALUES ('{ACC[SELLER]}', '{ACC[STAFF]}')")
    with pytest.raises(Forbidden):  # blocked by the seller
        run(hub.open_listing_chat(SETTINGS, ctx(STAFF), LID))


def test_a_business_listing_is_answered_by_its_people_and_can_be_handed_over(s, q) -> None:
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    s.run(f"UPDATE listing.listings SET agent_user_id = '{SALES}' WHERE id = '{ORG_LID}'")
    run(hub.open_listing_chat(SETTINGS, ctx(BUYER), ORG_LID, "Hi"))
    key = hub.deal_key(ORG_LID, ACC[BUYER])
    seller = q["deals"][key]["members"][1]
    assert seller["external_id"] == f"user:{SALES}" and seller["name"] == "Sokol · Auto Tirana"

    with pytest.raises(Forbidden):  # an agent cannot hand chats around
        run(hub.reassign(SETTINGS, ctx(SALES), key, MANAGER))
    with pytest.raises(ValidationFailed):  # only to someone in the business
        run(hub.reassign(SETTINGS, ctx(MANAGER), key, BUYER))
    out = run(hub.reassign(SETTINGS, ctx(MANAGER), key, MANAGER))
    assert out["conversation_id"] == "c_1"
    assert q["deals"][key]["members"][1]["external_id"] == f"user:{MANAGER}"
    assert s.run("SELECT answered_by FROM integrations.qpip_deals") == str(MANAGER)
    # The buyer writes again: the person the business chose keeps answering.
    run(hub.open_listing_chat(SETTINGS, ctx(BUYER), ORG_LID))
    assert q["deals"][key]["members"][1]["external_id"] == f"user:{MANAGER}"
    chats = run(hub.business_chats(ctx(MANAGER), ORG_ACC))
    assert len(chats) == 1 and chats[0]["buyer_name"] == "Bledi"
    with pytest.raises(Forbidden):
        run(hub.business_chats(ctx(SALES), ORG_ACC))


def test_chats_close_when_the_listing_ends_and_reopen_when_it_comes_back(s, q) -> None:
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    run(hub.open_listing_chat(SETTINGS, ctx(BUYER), LID, "Hi"))

    async def tick():
        async with __import__("vendii.core.db", fromlist=["db"]).engine().begin() as conn:
            return await hub.tick(conn)

    assert run(tick()) == 0
    s.run(f"UPDATE listing.listings SET status = 'sold' WHERE id = '{LID}'")
    assert run(tick()) == 1
    assert str(LID) in q["locked"]
    assert s.run("SELECT closed_reason FROM integrations.qpip_deals") == "sold"
    assert run(tick()) == 0, "closed once"
    with pytest.raises(NotFound):  # no new chat on a sold listing
        run(hub.open_listing_chat(SETTINGS, ctx(STAFF), LID))
    s.run(f"UPDATE listing.listings SET status = 'active' WHERE id = '{LID}'")
    assert run(tick()) == 1 and str(LID) not in q["locked"]
    assert s.run("SELECT closed_at IS NULL FROM integrations.qpip_deals") == "t"


def test_hub_webhook_rings_the_bell_and_refuses_forgeries(s, q) -> None:
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    event = {"id": "evt_h1", "type": "notification", "tenant_id": "t_support", "data": {
        "recipient": {"external_id": f"user:{BUYER}"}, "online": False, "conversation": {"id": "c_9", "title": "Flat"},
        "sender": {"name": "Elira"}, "message": {"preview": "Yes"}}}
    raw, ts, sig = _signed(event)
    assert run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig)) == {"status": "notified"}
    assert run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig)) == {"status": "duplicate"}
    row = s.query(f"SELECT kind, link FROM notify.notifications WHERE account_id = '{ACC[BUYER]}'", {})[0]
    assert row["kind"] == "new_message" and row["link"] == "/messages?c=c_9"
    raw, ts, sig = _signed({**event, "id": "evt_h2"}, secret="wrong")
    with pytest.raises(Forbidden):
        run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig))


def test_a_listing_chat_rings_the_bell_of_the_account_it_belongs_to(s, q) -> None:
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    _set(s, "messaging.provider", '"qpip"')
    # Bledi writes to Auto Tirana's listing as himself; Mira answers for the company.
    out = run(hub.start_listing_chat(SETTINGS, ctx(BUYER), ORG_LID, "Hi", "client-0101"))

    def ring(evt: str, who: uuid.UUID) -> None:
        raw, ts, sig = _signed({"id": evt, "type": "notification", "tenant_id": "t_support", "data": {
            "recipient": {"external_id": f"user:{who}"}, "online": True, "conversation": {"id": out["conversation_id"]},
            "sender": {"name": "x"}, "message": {"preview": "y"}}})
        assert run(workspace.handle_webhook(SETTINGS, raw, timestamp=ts, signature=sig)) == {"status": "notified"}

    ring("evt_c1", MANAGER)
    ring("evt_c2", BUYER)
    rows = s.query("SELECT account_id::text AS a FROM notify.notifications ORDER BY created_at", {})
    assert [str(r["a"]) for r in rows] == [str(ORG_ACC), str(ACC[BUYER])], "the company's bell for its people, the buyer's own"
    # A second message after the first was read rings again; a burst within half a minute shares one notification.
    s.run("UPDATE notify.notifications SET read_at = now()")
    ring("evt_c3", BUYER)
    assert s.run(f"SELECT count(*) FROM notify.notifications WHERE account_id = '{ACC[BUYER]}' AND read_at IS NULL") == "1"


def test_listing_chats_open_in_the_bar_once_the_hub_is_connected(s, q) -> None:
    import pathlib

    sql = (pathlib.Path(__file__).resolve().parents[2] / "migrations/sql/0051_listing_chats_in_bar.sql").read_text()
    s.run(sql)
    assert s.run("SELECT value::text FROM admin.settings WHERE key = 'messaging.provider'") == '"vendii"', \
        "nothing changes before the hub is connected"
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    s.run(sql)
    assert s.run("SELECT value::text FROM admin.settings WHERE key = 'messaging.provider'") == '"qpip"'
    assert run(hub.dock(SETTINGS, ctx(BUYER)))["listing_chats"] == "hub"
    assert run(hub.start_listing_chat(SETTINGS, ctx(BUYER), LID, None, None))["provider"] == "qpip"


def test_messages_button_shows_once_turned_on_with_the_hub_and_team_spaces(s, q, monkeypatch) -> None:
    assert run(hub.dock(SETTINGS, ctx(MANAGER)))["enabled"] is False, "nothing to show before the hub is connected"
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    assert run(hub.dock(SETTINGS, ctx(MANAGER)))["enabled"] is True, "on by default once the hub is connected"
    run(hub.save_settings(ctx(STAFF, mfa=True), provider_value=None, dock_value=False))
    off = run(hub.dock(SETTINGS, ctx(MANAGER)))
    assert off["enabled"] is False and off["spaces"], "the owner can turn the bar off; /messages still works"
    assert s.run("SELECT updated_by FROM admin.settings WHERE key = 'messaging.dock'") == str(STAFF)
    run(hub.save_settings(ctx(STAFF, mfa=True), provider_value=None, dock_value=True))
    # The owner opening the bar for a company without a workspace makes it (the plan includes it); a member who
    # is not an admin doesn't, and a failure never stops the bar.
    made: list[uuid.UUID] = []

    async def enable(settings, c, account_id):
        made.append(account_id)
        raise RuntimeError("q-pip down")

    monkeypatch.setattr(workspace, "enable", enable)
    assert run(hub.dock(SETTINGS, ctx(SALES, acting=ORG_ACC)))["enabled"] is True and made == []
    assert run(hub.dock(SETTINGS, ctx(MANAGER, acting=ORG_ACC)))["enabled"] is True and made == [ORG_ACC]
    s.run(f"""INSERT INTO integrations.qpip_workspaces (account_id, tenant_id, plan_id, sso_secret_enc)
              VALUES ('{ORG_ACC}', 't_auto', 'free', '\\x00')""")
    # On their own account a member of a business sees only their own chats: no workspace, so the two
    # identities never mix.
    personal = run(hub.dock(SETTINGS, ctx(MANAGER)))["spaces"]
    assert [(x["id"], x.get("scope"), x["kind"]) for x in personal] == [("vendii", f"acc:{ACC[MANAGER]}", "hub")]
    # Acting for the business: its team space, and the hub scoped to the business.
    spaces = run(hub.dock(SETTINGS, ctx(MANAGER, acting=ORG_ACC)))["spaces"]
    assert [(x["id"], x["tenant_id"]) for x in spaces] == [("vendii", "t_support"), (f"ws:{ORG_ACC}", "t_auto")]
    assert spaces[0]["scope"] == f"acc:{ORG_ACC}"
    # The bar shows the company being acted for, and the person on their own account.
    assert spaces[0]["as"] == {"name": "Auto Tirana", "avatar": None}
    assert personal[0]["as"] is None
    assert [x["id"] for x in run(hub.dock(SETTINGS, ctx(BUYER)))["spaces"]] == ["vendii"]
    # The hub token lists every account the person may act for, so support can be written for the business.
    tok = run(hub.token(SETTINGS, ctx(MANAGER)))["token"]
    claims = jwt.decode(tok, SSO, algorithms=["HS256"], audience="t_support")
    assert set(claims["scopes"]) == {f"acc:{ACC[MANAGER]}", f"acc:{ORG_ACC}"}
    with pytest.raises(NotFound):
        run(hub.dock_token(SETTINGS, ctx(BUYER), "elsewhere"))
    assert run(hub.dock_token(SETTINGS, ctx(BUYER), "vendii"))["role"] == "customer"


# --- VENDII's own messenger ------------------------------------------------------------------------------------

def test_vendii_messenger_closes_a_listing_chat_when_the_listing_ends(s, q) -> None:
    started = run(messaging.start_listing_conversation(
        ctx(BUYER), messaging.StartIn(listing_id=LID, body="Still for sale?", client_message_id="client-1000")))
    conv = started["conversation_id"]
    reply = messaging.SendIn(body="Yes", client_message_id="client-1001")
    run(messaging.send(ctx(SELLER), conv, reply))
    s.run(f"UPDATE listing.listings SET status = 'sold' WHERE id = '{LID}'")
    with pytest.raises(Forbidden) as e:
        run(messaging.send(ctx(BUYER), conv, messaging.SendIn(body="Can I still see it?", client_message_id="client-1002")))
    assert e.value.code == "listing_chat_closed"
    assert run(messaging.history(ctx(BUYER), conv, None, 20))["closed"] == "sold"
    s.run(f"UPDATE listing.listings SET status = 'active' WHERE id = '{LID}'")
    run(messaging.send(ctx(BUYER), conv, messaging.SendIn(body="Great", client_message_id="client-1003")))
    assert run(messaging.history(ctx(BUYER), conv, None, 20))["closed"] is None


# --- the messages bar's look -------------------------------------------------------------------------------------

def test_the_bar_takes_the_site_skin_until_an_account_picks_its_own(s, q, monkeypatch) -> None:
    async def quiet(_acc):
        return "online"
    monkeypatch.setattr(presence, "broadcast", quiet)
    run(hub.connect(SETTINGS, ctx(STAFF, mfa=True)))
    assert run(hub.dock(SETTINGS, ctx(BUYER)))["skin"] == "neon", "neon until the owner picks another"

    with pytest.raises(ValidationFailed):
        run(hub.save_settings(ctx(STAFF, mfa=True), provider_value=None, dock_value=None, skin_value="disco"))
    run(hub.save_settings(ctx(STAFF, mfa=True), provider_value=None, dock_value=None, skin_value="aurora"))
    assert run(hub.status(SETTINGS))["dock_skin"] == "aurora"
    out = run(hub.dock(SETTINGS, ctx(BUYER)))
    assert out["skin"] == "aurora" and out["site_skin"] == "aurora" and out["my_skin"] is None

    run(presence.update_mine(ctx(BUYER), presence.PresenceIn(dock_skin="sunset")))
    assert run(hub.dock(SETTINGS, ctx(BUYER)))["skin"] == "sunset", "the account's own choice wins"
    assert run(hub.dock(SETTINGS, ctx(SELLER)))["skin"] == "aurora", "and is only theirs"
    run(presence.update_mine(ctx(BUYER), presence.PresenceIn(dock_skin="")))
    assert run(hub.dock(SETTINGS, ctx(BUYER)))["skin"] == "aurora", "empty goes back to the site's look"


# --- the AI agent bargains in the listing chat ------------------------------------------------------------------

def _negotiating(s, monkeypatch, *, delay: int = 0) -> str:
    """Elira's flat (asking 120,000) with her agent on: lowest 100,000, first drop 10,000, then down to 5,000 a time.
    Bledi has a chat about it. Returns the chat's key."""
    from vendii.modules.negotiation import agents

    monkeypatch.setattr(agents, "get_settings", lambda: SETTINGS, raising=False)
    run(agents.set_listing_agent(SETTINGS, ctx(SELLER), LID, agents.ListingAgentIn(
        floor_amount=10_000_000, first_step_amount=1_000_000, min_step_amount=500_000, reply_delay_minutes=delay)))
    key = hub.deal_key(LID, ACC[BUYER])
    s.run(f"INSERT INTO integrations.qpip_deals (deal_key, listing_id, buyer_account_id, answered_by, conversation_id) "
          f"VALUES ('{key}', '{LID}', '{ACC[BUYER]}', '{SELLER}', 'c_neg')")
    return key


def _buyer(key: str, text: str, mid: int) -> bool:
    from vendii.modules.integrations import deal_agent

    return run(deal_agent.on_buyer_message(SETTINGS, {"deal_key": key, "message_id": mid, "body": text}))


def _ladder():
    from vendii.modules.negotiation.ladder import Ladder, rungs

    return rungs(Ladder(asking=12_000_000, floor=10_000_000, first_step=1_000_000, min_step=500_000, strategy="balanced"))


def test_the_agent_never_drops_at_once_it_checks_then_comes_back_one_step_down(s, q, monkeypatch) -> None:
    from vendii.modules.integrations import chat_negotiator

    key = _negotiating(s, monkeypatch, delay=5)
    r = _ladder()
    assert r[0] == 12_000_000 and r[-1] == 10_000_000 and r[1] == 11_000_000, "the first drop, then smaller ones, to the floor"

    assert _buyer(key, "Can you do 90k?", 1)
    hold = q["posts"][-1]
    assert hold["from"] == f"user:{SELLER}" and hold["agent"]["name"] == "Elira · AI", "in Elira's name, marked as AI"
    assert "get back to you" in hold["body"] and not any(ch.isdigit() for ch in hold["body"]), "no price yet"
    st = s.query(f"SELECT rung, best_offer, due_price, due_at > now() + interval '4 minutes' AS later "
                 f"FROM integrations.qpip_deal_agent WHERE deal_key = '{key}'", {})[0]
    assert (st["rung"], st["best_offer"], st["due_price"], st["later"]) == (0, 9_000_000, r[1], True), \
        "it comes back after the seller's pause, one step down"

    # Pushing again before it comes back gives no second move.
    assert _buyer(key, "Come on, 90k is fair", 2)
    assert "still checking" in q["posts"][-1]["body"]
    assert s.run(f"SELECT due_price FROM integrations.qpip_deal_agent WHERE deal_key = '{key}'") == str(r[1])

    assert run(chat_negotiator.tick(None)) == 0, "not before the pause is over"
    s.run(f"UPDATE integrations.qpip_deal_agent SET due_at = now() - interval '1 second' WHERE deal_key = '{key}'")
    assert run(chat_negotiator.tick(None)) == 1
    price = q["posts"][-1]["body"]
    assert "€110,000" in price and "100,000" not in price, "the next price, and never the lowest"
    st = s.query(f"SELECT rung, our_price, due_at FROM integrations.qpip_deal_agent WHERE deal_key = '{key}'", {})[0]
    assert (st["rung"], st["our_price"], st["due_at"]) == (1, r[1], None)
    assert run(chat_negotiator.tick(None)) == 0, "sent once"

    # Down the ladder to the lowest price: there it says that's really the lowest, and stays there.
    s.run(f"UPDATE integrations.qpip_deal_agent SET rung = {len(r) - 1}, our_price = {r[-1]} WHERE deal_key = '{key}'")
    assert _buyer(key, "Lower please", 3)
    assert "€100,000 is really the lowest" in q["posts"][-1]["body"]
    assert s.run(f"SELECT due_at IS NULL FROM integrations.qpip_deal_agent WHERE deal_key = '{key}'") == "t"


def test_the_agent_answers_in_the_buyers_language(s, q, monkeypatch) -> None:
    key = _negotiating(s, monkeypatch)
    assert _buyer(key, "ممكن آخر سعر؟", 1)
    assert "أرجعلك" in q["posts"][-1]["body"]
    assert s.run(f"SELECT due_lang FROM integrations.qpip_deal_agent WHERE deal_key = '{key}'") == "ar"


def test_an_offer_at_its_price_goes_to_the_owner_who_takes_over_and_offers_rank_best_first(s, q, monkeypatch) -> None:
    from vendii.modules.integrations import chat_negotiator

    key = _negotiating(s, monkeypatch)
    s.run(f"UPDATE integrations.qpip_deal_agent SET rung = 1, our_price = 11000000 WHERE deal_key = '{key}'") \
        if s.run(f"SELECT count(*) FROM integrations.qpip_deal_agent WHERE deal_key = '{key}'") == "1" else \
        s.run(f"INSERT INTO integrations.qpip_deal_agent (deal_key, rung, our_price) VALUES ('{key}', 1, 11000000)")
    assert _buyer(key, "OK, I can do 110.000", 4)
    body = q["posts"][-1]["body"]
    assert "confirm with Elira" in body and "accepted" not in body.lower(), "it never closes the deal itself"
    n = s.query(f"SELECT kind, link FROM notify.notifications WHERE account_id = '{ACC[SELLER]}'", {})[0]
    assert n["kind"] == "confirm_needed" and n["link"] == "/messages?c=c_neg"

    # A second buyer with a lower offer ranks below.
    other = hub.deal_key(LID, ACC[SALES])
    s.run(f"INSERT INTO integrations.qpip_deals (deal_key, listing_id, buyer_account_id, conversation_id) "
          f"VALUES ('{other}', '{LID}', '{ACC[SALES]}', 'c_low'); "
          f"INSERT INTO integrations.qpip_deal_agent (deal_key, best_offer) VALUES ('{other}', 9500000)")
    out = run(chat_negotiator.chat_offers(ctx(SELLER), LID))
    assert [(c["conversation_id"], c["best_offer"], c["waiting"]) for c in out["chats"]] == \
        [("c_neg", 11_000_000, True), ("c_low", 9_500_000, False)]
    with pytest.raises(Forbidden):
        run(chat_negotiator.chat_offers(ctx(BUYER), LID))

    # Accept: Elira continues herself; the buyer sees it and the agent stays out of that chat.
    assert run(chat_negotiator.take_over(SETTINGS, ctx(SELLER), LID, "c_neg"))["conversation_id"] == "c_neg"
    assert "continuing this conversation personally" in q["posts"][-1]["body"]
    sent = len(q["posts"])
    assert not _buyer(key, "So 110k then?", 5)
    assert len(q["posts"]) == sent
    with pytest.raises(NotFound):
        run(chat_negotiator.take_over(SETTINGS, ctx(SELLER), LID, "c_nobody"))


def test_mark_as_sold_takes_the_listing_down_and_a_buyer_only_asks_the_owner(s, q, monkeypatch) -> None:
    from vendii.modules.integrations import chat_negotiator
    from vendii.modules.listing import service as listing_service

    _negotiating(s, monkeypatch)
    changed: list = []

    async def apply_status(c, listing_id, body) -> None:  # the listing's own status change (its checks need PostGIS)
        changed.append((c.actor.user_id, listing_id, body.status))
        s.run(f"UPDATE listing.listings SET status = '{body.status}' WHERE id = '{listing_id}'")

    monkeypatch.setattr(listing_service, "apply_status", apply_status)
    assert run(chat_negotiator.mark_sold(SETTINGS, ctx(BUYER), "c_neg")) == {"done": "asked_owner"}
    assert s.run(f"SELECT status FROM listing.listings WHERE id = '{LID}'") == "active", "a buyer can't take it down"
    assert "Mark as sold" in q["posts"][-1]["body"]
    assert s.run(f"SELECT count(*) FROM notify.notifications WHERE account_id = '{ACC[SELLER]}' AND kind = 'confirm_needed'") == "1"
    with pytest.raises(Forbidden):
        run(chat_negotiator.mark_sold(SETTINGS, ctx(SALES), "c_neg"))

    assert run(chat_negotiator.mark_sold(SETTINGS, ctx(SELLER), "c_neg")) == {"done": "sold", "status": "sold"}
    assert changed == [(SELLER, LID, "sold")], "through the listing's own status change, as the owner"
    assert "marked this as sold" in q["posts"][-1]["body"]
    s.run(f"UPDATE listing.listings SET transaction_type = 'rent_long', status = 'active' WHERE id = '{LID}'")
    assert run(chat_negotiator.mark_sold(SETTINGS, ctx(SELLER), "c_neg"))["status"] == "rented", "a rental is rented"
