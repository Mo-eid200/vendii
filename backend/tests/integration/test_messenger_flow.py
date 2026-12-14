"""Messenger end to end: assistant replies, agent-to-agent sessions, receipts privacy, filters, presence rules."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict  # noqa: E402
from vendii.modules.messaging import agent, presence, service  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402

SELLER, BUYER = uuid.UUID("00000000-0000-7000-8000-0000000f0001"), uuid.UUID("00000000-0000-7000-8000-0000000f0002")
S_ACC, B_ACC = uuid.UUID("00000000-0000-7000-8000-0000000f0011"), uuid.UUID("00000000-0000-7000-8000-0000000f0012")
LID = uuid.UUID("00000000-0000-7000-8000-0000000f0021")
SETTINGS = Settings.model_construct(env="dev", ai_base_url="", ai_model="", ai_api_key=__import__("pydantic").SecretStr(""))


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t", country="AL")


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
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{SELLER}', 'seller@m.test'), ('{BUYER}', 'buyer@m.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{S_ACC}', 'individual', '{SELLER}', 'Arta', 'AL'), ('{B_ACC}', 'individual', '{BUYER}', 'Bledi', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9997, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_negotiable, location_id, status, published_at, attributes)
      SELECT '{LID}', '{S_ACC}', '{SELLER}', 'owner', 'real_estate', c.id, 'sale', 9997, 'AL', 'Flat in Blloku',
        'Nice flat', 'en', 12000000, 'EUR', 12000000, true, l.id, 'active', now(), '{{"area_m2": 96, "bedrooms": 2}}'
        FROM catalog.categories c, geo.locations l WHERE c.path = 'real_estate.residential.apartments'
         AND l.country_code = 'AL' LIMIT 1;
    """)
    yield sess
    sess.rollback()
    sess.close()


def open_chat(text="Hi! Is it still available?"):
    out = run(service.start_listing_conversation(ctx(BUYER, B_ACC), service.StartIn(
        listing_id=LID, body=text, client_message_id=uuid.uuid4().hex)))
    return uuid.UUID(str(out["conversation_id"]))


def last_message(s, cid):
    return s.run(f"SELECT sent_by || '|' || coalesce(body, '') FROM messaging.messages WHERE conversation_id = '{cid}' "
                 "ORDER BY created_at DESC, id DESC LIMIT 1")


def test_assistant_answers_for_an_away_seller_and_labels_itself(s) -> None:
    run(agent.save_mine(ctx(SELLER, S_ACC), agent.AgentIn(enabled=True, name="Mira", hours="9–18", reply_delay_s=0,
        faqs=[agent.Faq(q="Is parking included?", a="Yes, one space.")])))
    cid = open_chat()
    msg = s.run(f"SELECT id FROM messaging.messages WHERE conversation_id = '{cid}'")
    assert run(agent.reply_now(SETTINGS, cid, S_ACC, uuid.UUID(msg)))
    by, body = last_message(s, cid).split("|", 1)
    assert by == "agent" and "Mira" in body and "still available" in body
    # Someone already replied → the assistant stays quiet.
    assert run(agent.reply_now(SETTINGS, cid, S_ACC, uuid.UUID(msg))) is None


def test_assistant_respects_off_pause_and_online(s, monkeypatch) -> None:
    run(agent.save_mine(ctx(SELLER, S_ACC), agent.AgentIn(enabled=True, reply_delay_s=0)))
    cid = open_chat()
    mid = uuid.UUID(s.run(f"SELECT id FROM messaging.messages WHERE conversation_id = '{cid}'"))

    async def online(*a, **k):
        return (True, False)

    monkeypatch.setattr(presence, "live_state", online)
    assert run(agent.on_message(SETTINGS, cid, mid)) == []        # seller is here: they answer themselves
    monkeypatch.setattr(presence, "live_state", lambda *a, **k: asyncio.sleep(0, (False, False)))
    run(agent.pause_here(ctx(SELLER, S_ACC), cid, True))
    assert run(agent.on_message(SETTINGS, cid, mid)) == []        # paused in this conversation
    run(agent.pause_here(ctx(SELLER, S_ACC), cid, False))
    scheduled = run(agent.on_message(SETTINGS, cid, mid))
    assert scheduled == [str(S_ACC)]


def test_two_assistants_talk_and_the_asker_gets_a_summary(s) -> None:
    run(agent.save_mine(ctx(SELLER, S_ACC), agent.AgentIn(enabled=True, name="Mira",
        faqs=[agent.Faq(q="Is parking included?", a="Yes, one underground space.")])))
    run(agent.save_mine(ctx(BUYER, B_ACC), agent.AgentIn(enabled=True, name="Max")))
    cid = open_chat()
    sess = run(agent.start_session(ctx(BUYER, B_ACC), cid, agent.SessionIn(goal="Is parking included?\nIs the area quiet")))
    with pytest.raises(Conflict):
        run(agent.start_session(ctx(BUYER, B_ACC), cid, agent.SessionIn(goal="again?")))
    out = run(agent.run_session(SETTINGS, uuid.UUID(str(sess["id"])), pace_s=0))
    assert out["status"] == "handed_over"                      # one answered, one left for Arta
    assert out["answers"][0]["answer"] and "underground" in out["answers"][0]["answer"]
    assert out["answers"][1]["answer"] is None
    count = s.run(f"SELECT count(*) FROM messaging.messages WHERE conversation_id = '{cid}' AND sent_by = 'agent'")
    assert count == "3"                                        # ask, answer, thanks
    kinds = s.run("SELECT string_agg(kind, ',' ORDER BY kind) FROM notify.notifications WHERE kind IN "
                  "('agent_session_done', 'questions_waiting')")
    assert kinds == "agent_session_done,questions_waiting"


def test_seen_is_hidden_when_either_side_turns_receipts_off(s) -> None:
    cid = open_chat()
    newest = uuid.UUID(s.run(f"SELECT id FROM messaging.messages WHERE conversation_id = '{cid}'"))
    h = run(service.history(ctx(SELLER, S_ACC), cid, None, 50))   # seller opens: delivered moves
    assert h["participants"][0]["display_name"] == "Bledi"
    run(service.mark_read(ctx(SELLER, S_ACC), cid, newest))
    assert run(service.history(ctx(BUYER, B_ACC), cid, None, 50))["peer_read_id"] == str(newest)
    assert run(service.history(ctx(BUYER, B_ACC), cid, None, 50))["peer_delivered_id"] == str(newest)
    run(presence.update_mine(ctx(SELLER, S_ACC), presence.PresenceIn(read_receipts=False)))
    assert run(service.history(ctx(BUYER, B_ACC), cid, None, 50))["peer_read_id"] is None
    assert run(service.inbox(ctx(BUYER, B_ACC), None, 30))[0]["peer_read_id"] is None


def test_inbox_filters_search_and_pins(s) -> None:
    cid = open_chat("Do you allow pets in the flat?")
    me = ctx(SELLER, S_ACC)
    assert [r["id"] for r in run(service.inbox(me, None, 30, "unread"))] == [cid]
    assert run(service.inbox(me, None, 30, "all", "pets"))[0]["id"] == cid
    assert run(service.inbox(me, None, 30, "all", "Bledi"))[0]["id"] == cid
    assert run(service.inbox(me, None, 30, "all", "helicopter")) == []
    run(service.update_conversation(me, cid, service.ConversationPatch(archived=True)))
    assert run(service.inbox(me, None, 30)) == []
    assert run(service.inbox(me, None, 30, "archived"))[0]["id"] == cid
    hits = run(service.search_messages(me, "pets"))
    assert hits and "<<pets>>" in hits[0]["snippet"]
    assert run(service.search_messages(ctx(uuid.uuid4(), uuid.uuid4()), "pets")) == []   # strangers find nothing


def test_presence_is_only_visible_to_people_you_talk_to(s) -> None:
    open_chat()
    stranger = uuid.UUID("00000000-0000-7000-8000-0000000f0099")
    s.run(f"INSERT INTO identity.users (id, email) VALUES ('{stranger}', 'x@m.test'); "
          f"INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) "
          f"VALUES ('{stranger}', 'individual', '{stranger}', 'X', 'AL');")
    assert set(run(presence.statuses(ctx(BUYER, B_ACC), [S_ACC, stranger]))) == {str(S_ACC)}


def test_chat_files_are_signed_links_and_must_be_finished_uploads(s, monkeypatch) -> None:
    from vendii.core.errors import ValidationFailed
    from vendii.modules.media import service as media

    monkeypatch.setattr(media, "signed_url", lambda settings, key, ttl_s=3600: f"signed:{key}")
    monkeypatch.setattr(service, "get_settings", lambda: Settings.model_construct(s3_public_url="https://media.test"))
    cid = open_chat()
    photo, voice, unfinished = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    s.run(f"""
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256,
        status, is_private) VALUES
        ('{photo}', '{B_ACC}', '{BUYER}', 'image', 'message', 'private/message/{photo}/original', 'image/jpeg', 10, 'a', 'ready', true),
        ('{voice}', '{B_ACC}', '{BUYER}', 'audio', 'message', 'private/message/{voice}/original', 'audio/webm', 10, 'b', 'ready', true),
        ('{unfinished}', '{B_ACC}', '{BUYER}', 'image', 'message', 'private/message/{unfinished}/original', 'image/jpeg', 10, 'c',
         'uploaded', true);
      INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes)
        VALUES ('{photo}', 'card_640', 'private/message/{photo}/card_640.webp', 640, 480, 5);""")
    with pytest.raises(ValidationFailed):
        run(service.send(ctx(BUYER, B_ACC), cid, service.SendIn(kind="image", attachment_ids=[unfinished],
                                                                  client_message_id=uuid.uuid4().hex)))
    run(service.send(ctx(BUYER, B_ACC), cid, service.SendIn(kind="image", attachment_ids=[photo],
                                                              client_message_id=uuid.uuid4().hex)))
    run(service.send(ctx(BUYER, B_ACC), cid, service.SendIn(kind="voice", attachment_ids=[voice],
                                                              client_message_id=uuid.uuid4().hex)))
    files = [a for m in run(service.history(ctx(SELLER, S_ACC), cid, None, 20))["items"] for a in m["attachments"]]
    by_kind = {a["kind"]: a for a in files}
    # The photo is shown from its processed copy; its original (with EXIF) is never linked.
    assert by_kind["image"]["url"] is None
    assert by_kind["image"]["variants"] == {"card_640": f"signed:private/message/{photo}/card_640.webp"}
    assert by_kind["audio"]["url"] == f"signed:private/message/{voice}/original"


def test_price_insight_on_a_draft_is_for_its_owner_only(s) -> None:
    from vendii.core.errors import NotFound
    from vendii.modules.listing import tools

    run(tools.price_insight(ctx(BUYER, B_ACC), LID))   # a live listing is open to anyone
    s.run(f"UPDATE listing.listings SET status = 'draft', published_at = NULL WHERE id = '{LID}'")
    with pytest.raises(NotFound):
        run(tools.price_insight(ctx(BUYER, B_ACC), LID))
    run(tools.price_insight(ctx(SELLER, S_ACC), LID))


def test_only_the_other_side_of_a_chat_can_report_its_messages(s) -> None:
    from vendii.core.errors import NotFound
    from vendii.modules.trust import service as trust

    cid = open_chat("you will regret this")
    mid = uuid.UUID(s.run(f"SELECT id FROM messaging.messages WHERE conversation_id = '{cid}' "
                          f"AND sender_account_id = '{B_ACC}' LIMIT 1"))
    stranger, s_acc = uuid.uuid4(), uuid.uuid4()
    s.run(f"INSERT INTO identity.users (id, email) VALUES ('{stranger}', 'x@m.test'); "
          f"INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) "
          f"VALUES ('{s_acc}', 'individual', '{stranger}', 'X', 'AL')")
    with pytest.raises(NotFound):
        run(trust.report(ctx(stranger, s_acc), "message", mid, "offensive", None))
    with pytest.raises(Conflict):
        run(trust.report(ctx(BUYER, B_ACC), "message", mid, "offensive", None))
    with pytest.raises(Conflict):
        run(trust.report(ctx(BUYER, B_ACC), "account", B_ACC, "scam", None))
    assert run(trust.report(ctx(SELLER, S_ACC), "message", mid, "offensive", None)) == {"status": "received"}


def test_a_push_endpoint_moves_only_with_its_own_keys(s) -> None:
    from types import SimpleNamespace

    from vendii.core.errors import ValidationFailed
    from vendii.modules.notify import router as notify_router

    req = SimpleNamespace(headers={"user-agent": "test"})
    ep = "https://fcm.googleapis.com/fcm/send/device-1"
    body = notify_router.PushIn(endpoint=ep, p256dh="key-a", auth="auth-a")
    run(notify_router.push_subscribe(body, ctx(SELLER, S_ACC), req))
    owner = f"SELECT user_id FROM notify.push_subscriptions WHERE endpoint = '{ep}'"
    assert s.run(owner) == str(SELLER)
    run(notify_router.push_subscribe(notify_router.PushIn(endpoint=ep, p256dh="key-b", auth="auth-b"),
                                     ctx(BUYER, B_ACC), req))
    assert s.run(owner) == str(SELLER)           # someone else's keys don't take the device
    run(notify_router.push_subscribe(body, ctx(BUYER, B_ACC), req))
    assert s.run(owner) == str(BUYER)            # the same browser, signed in as someone else, moves it
    with pytest.raises(ValidationFailed):
        run(notify_router.push_subscribe(notify_router.PushIn(endpoint="https://10.0.0.5/hook", p256dh="k", auth="a"),
                                         ctx(BUYER, B_ACC), req))


def test_a_removed_message_keeps_no_translation_and_leavers_see_no_assistant_notes(s) -> None:
    from vendii.core.errors import NotFound

    cid = open_chat("Ciao, è ancora disponibile?")
    mid = s.run(f"SELECT id FROM messaging.messages WHERE conversation_id = '{cid}' AND sender_account_id = '{B_ACC}' LIMIT 1")
    s.run(f"UPDATE messaging.participants SET auto_translate = true, preferred_locale = 'en' "
          f"WHERE conversation_id = '{cid}' AND account_id = '{S_ACC}'; "
          f"INSERT INTO messaging.message_translations (message_id, locale, text, model_key) "
          f"VALUES ('{mid}', 'en', 'Hi, is it still available?', 'test')")
    seen = {str(m["id"]): m for m in run(service.history(ctx(SELLER, S_ACC), cid, None, 50))["items"]}
    assert seen[mid]["translation"] == "Hi, is it still available?"
    s.run(f"UPDATE messaging.messages SET deleted_at = now() WHERE id = '{mid}'")
    seen = {str(m["id"]): m for m in run(service.history(ctx(SELLER, S_ACC), cid, None, 50))["items"]}
    assert seen[mid]["deleted"] and seen[mid]["body"] is None and seen[mid]["translation"] is None

    run(agent.sessions(ctx(BUYER, B_ACC), cid))
    s.run(f"UPDATE messaging.participants SET left_at = now() WHERE conversation_id = '{cid}' AND account_id = '{B_ACC}'")
    with pytest.raises(NotFound):
        run(agent.sessions(ctx(BUYER, B_ACC), cid))
