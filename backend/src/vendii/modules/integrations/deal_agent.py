"""The seller's AI assistant and negotiation agent in listing chats on the messages hub.

* A buyer writes in a listing chat (Q-pip's `deal.message` webhook). If the seller's assistant is on (Assistant settings;
  answers in the seller's name, marked as an AI, from the listing's facts and the seller's own notes, paid from AI
  credits), it answers, when the seller is away or always, as the seller chose.
* Price talk goes to "Make an offer": the seller's negotiation agent on that listing (by plan) bargains inside the
  seller's sealed lowest price. Each offer and answer shows in the chat as a note, so both sides see where it stands.
* Neither agent closes a deal: when the two sides meet on a price, both confirm. The seller sees the best offers on
  the listing's agent page (the report) and can continue with any buyer personally: the assistant then stays out of
  that chat, as it does as soon as the seller writes there themself.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import DomainError, Forbidden, NotAvailable, NotFound
from vendii.core.logging import log
from vendii.core.outbox import audit, emit
from vendii.modules.integrations import qpip

NOTES: dict[str, dict[str, str]] = {
    "offer_buyer": {"en": "Offer: {amount} from {name}.", "sq": "Ofertë: {amount} nga {name}.",
                    "it": "Offerta: {amount} da {name}.", "ar": "عرض: {amount} من {name}."},
    "offer_seller": {"en": "{name} answered with {amount}.", "sq": "{name} u përgjigj me {amount}.",
                     "it": "{name} ha risposto con {amount}.", "ar": "ردّ {name} بـ {amount}."},
    "agreed": {"en": "Both sides reached {amount}. Each of you confirms it before anything is final.",
               "sq": "Të dyja palët arritën {amount}. Secili e konfirmon para se gjithçka të jetë përfundimtare.",
               "it": "Entrambe le parti sono arrivate a {amount}. Ognuno lo conferma prima che sia definitivo.",
               "ar": "وصل الطرفان إلى {amount}. يؤكد كل طرف السعر قبل أن يصبح نهائيًا."},
    "confirmed": {"en": "Both sides confirmed {amount}. The deal is in Offers & deals.",
                  "sq": "Të dyja palët konfirmuan {amount}. Marrëveshja është te Ofertat dhe marrëveshjet.",
                  "it": "Entrambe le parti hanno confermato {amount}. L'accordo è in Offerte e accordi.",
                  "ar": "أكّد الطرفان {amount}. الصفقة في صفحة العروض والصفقات."},
    "taken_over": {"en": "{name} is continuing this conversation personally.",
                   "sq": "{name} po e vazhdon këtë bisedë personalisht.",
                   "it": "{name} continua personalmente questa conversazione.",
                   "ar": "يتابع {name} هذه المحادثة بنفسه."},
    "make_offer": {"en": "Make an offer here: {url}", "sq": "Bëni një ofertë këtu: {url}",
                   "it": "Fai un'offerta qui: {url}", "ar": "قدّم عرضك من هنا: {url}"},
}

_tasks: set[asyncio.Task[None]] = set()


def _note(key: str, lang: str | None, **kw: Any) -> str:
    texts = NOTES[key]
    return texts.get(lang or "en", texts["en"]).format(**kw)


# --- the webhook: a message in a listing chat -------------------------------------------------------------------

async def on_webhook(conn: AsyncConnection, data: dict[str, Any]) -> str:
    """Q-pip says someone wrote in a listing chat. A buyer's message may get an answer from the seller's assistant;
    the seller writing personally takes the chat over."""
    conv = data.get("conversation") or {}
    key = conv.get("deal_key")
    msg = data.get("message") or {}
    if not isinstance(key, str) or msg.get("kind") != "text" or data.get("via_agent"):
        return "ignored"
    deal = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deals WHERE deal_key = :k", {"k": key})
    if deal is None:
        return "unknown_deal"
    side = data.get("side")
    if side in {"seller", "broker", "staff"}:
        await db.execute(
            conn, "INSERT INTO integrations.qpip_deal_agent (deal_key, paused_at) VALUES (:k, now()) "
                  "ON CONFLICT (deal_key) DO UPDATE SET paused_at = coalesce(integrations.qpip_deal_agent.paused_at, now()), "
                  "updated_at = now()", {"k": key})
        return "seller_wrote"
    if side != "buyer" or conv.get("locked"):
        return "ignored"
    await emit(conn, None, event_type="hub.buyer_message", aggregate_type="listing", aggregate_id=deal["listing_id"],
               payload={"deal_key": key, "message_id": int(msg.get("id") or 0), "body": str(msg.get("body") or "")[:4000],
                        "lang": msg.get("lang")})
    return "queued"


# --- the assistant's answer -------------------------------------------------------------------------------------

async def _seller_side(conn: AsyncConnection, deal: dict[str, Any], *, require_assistant: bool = True) -> dict[str, Any] | None:
    """The account that answers the listing's chats (the broker when there is one), its assistant and the person
    whose name it answers in. The negotiator needs no assistant (`require_assistant=False`): its own switch is the
    listing's agent."""
    from vendii.modules.integrations.hub import _answerer

    listing = await db.fetch_one(
        conn, "SELECT id, account_id, managed_by_account_id, created_by_user_id, agent_user_id, status, title, public_code, "
              "price_amount, price_currency, price_period, price_negotiable, attributes, location_id FROM listing.listings "
              "WHERE id = :l AND deleted_at IS NULL", {"l": deal["listing_id"]})
    if listing is None:
        return None
    handler = listing["managed_by_account_id"] or listing["account_id"]
    cfg = await db.fetch_one(conn, "SELECT ra.*, a.display_name FROM messaging.reply_agents ra JOIN identity.accounts a "
                                   "ON a.id = ra.account_id WHERE ra.account_id = :a AND ra.enabled AND a.status = 'active'",
                             {"a": handler})
    if cfg is None and require_assistant:
        return None
    person = await _answerer(conn, handler, dict(listing), deal["answered_by"])
    if person is None:
        return None
    return {"listing": dict(listing), "handler": handler, "cfg": dict(cfg) if cfg else None, "person": person,
            "conversation_id": deal.get("conversation_id")}


async def _facts(conn: AsyncConnection, listing: dict[str, Any]) -> Any:
    from vendii.modules.messaging.agent import Facts

    place = await db.fetch_val(conn, "SELECT name_i18n FROM geo.locations WHERE id = :g", {"g": listing["location_id"]}) \
        if listing.get("location_id") else None
    if isinstance(place, dict):
        place = place.get("en") or next(iter(place.values()), None)
    a = listing["attributes"] or {}
    price = None
    if listing["price_amount"]:
        price = f"{listing['price_amount'] / 100:,.0f} {listing['price_currency'] or ''}".strip()
        if listing["price_period"] and listing["price_period"] != "once":
            price += f" / {listing['price_period']}"
    extra_keys = ("bathrooms", "floor", "year", "mileage_km", "fuel", "gearbox", "furnished", "parking", "elevator")
    extra = ", ".join(f"{k}: {a[k]}" for k in extra_keys if k in a)
    return Facts(title=listing["title"], status=listing["status"], price=price, negotiable=bool(listing["price_negotiable"]),
                 place=place, size=str(a.get("area_m2") or a.get("size_m2") or "") or None,
                 rooms=str(a.get("bedrooms") or a.get("rooms") or "") or None, extra=extra or None)


def facts_line(facts: Any) -> str:
    """The listing in one line, for the model."""
    if not facts.title:
        return ""
    return (f"{facts.title}; status {facts.status}; price {facts.price or 'on request'}"
            f"{' (negotiable)' if facts.negotiable else ''}; place {facts.place}; size {facts.size} m2; "
            f"bedrooms {facts.rooms}; {facts.extra or ''}")


async def on_buyer_message(settings: Settings, payload: dict[str, Any]) -> bool:
    """From the worker. An offer or haggling goes to the listing's negotiating agent when it is on (chat_negotiator);
    anything else gets the assistant's answer when it should give one. True when something was sent or scheduled."""
    from vendii.modules.integrations import chat_negotiator
    from vendii.modules.messaging.agent import detect_lang
    from vendii.modules.messaging.presence import effective, live_state, prefs

    key = str(payload.get("deal_key") or "")
    text = str(payload.get("body") or "")
    async with db.engine().begin() as conn:
        deal = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deals WHERE deal_key = :k", {"k": key})
        if deal is None:
            return False
        state = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deal_agent WHERE deal_key = :k", {"k": key})
        if state and state["paused_at"] is not None:
            return False
        bargain = await _seller_side(conn, deal, require_assistant=False)
        facts = await _facts(conn, bargain["listing"]) if bargain else None
    if bargain is not None and bargain["listing"]["price_amount"] and chat_negotiator.is_haggling(
            text, chat_negotiator.parse_offer(text, int(bargain["listing"]["price_amount"]))):
        # The buyer's language and way of speaking: their own message; the site's language only when it can't tell.
        lang = payload.get("lang") or detect_lang(text) or (bargain["person"].get("locale") or "en")
        sent = await chat_negotiator.on_haggle(settings, key=key, side=bargain, facts_text=facts_line(facts), text=text,
                                               lang=str(lang)[:5], message_id=int(payload.get("message_id") or 0))
        if sent is not None:
            return True
    async with db.engine().begin() as conn:
        side = await _seller_side(conn, deal)
        if side is None or side["cfg"].get("agent_paused"):
            return False
        if state and state["replies"] >= side["cfg"]["max_replies_per_conversation"]:
            return False
        p = await prefs(conn, [side["handler"]])
    if side["cfg"]["mode"] == "when_away":
        live, idle = await live_state(side["handler"])
        if effective(p[str(side["handler"])]["mode"], live, idle) == "online":
            return False
    delay = int(side["cfg"]["reply_delay_s"])
    t = asyncio.create_task(_answer_later(settings, key, payload, delay))
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return True


async def _answer_later(settings: Settings, key: str, payload: dict[str, Any], delay: int) -> None:
    try:
        await asyncio.sleep(delay)
        await answer(settings, key, payload)
    except Exception as exc:  # a failed answer must never take the worker down
        log.warning(f"listing_chat_assistant_failed deal={key} error={type(exc).__name__}")


async def answer(settings: Settings, key: str, payload: dict[str, Any]) -> str | None:
    """Answers one buyer message as the seller's assistant. Returns the text sent, or None."""
    from vendii.modules.messaging.agent import compose, intents
    from vendii.modules.notify.service import notify

    message_id = int(payload.get("message_id") or 0)
    text = str(payload.get("body") or "")
    async with db.engine().begin() as conn:
        deal = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deals WHERE deal_key = :k", {"k": key})
        if deal is None:
            return None
        state = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deal_agent WHERE deal_key = :k FOR UPDATE",
                                   {"k": key})
        # The seller took over, or a newer message already got (or will get) its own answer.
        if state and (state["paused_at"] is not None or (state["last_buyer_message"] or 0) >= message_id):
            return None
        side = await _seller_side(conn, deal)
        if side is None:
            return None
        facts = await _facts(conn, side["listing"])
        negotiator = await db.fetch_val(conn, "SELECT 1 FROM negotiation.listing_agents WHERE listing_id = :l "
                                              "AND status = 'active'", {"l": deal["listing_id"]})
        buyer_locale = await db.fetch_val(conn, "SELECT u.locale FROM identity.accounts a JOIN identity.users u ON u.id = a.user_id "
                                                "WHERE a.id = :a", {"a": deal["buyer_account_id"]})
    cfg = side["cfg"]
    first = not state or state["replies"] == 0
    reply = await compose(settings, cfg, facts, [], text, cfg["display_name"], first=first, bill_to=side["handler"],
                          bill_ref=f"hub-reply:{key}:{message_id}")
    body = reply.text
    try:
        await qpip.hub_post(settings, key, body, from_ref=qpip.person_ref(side["person"]["user_id"]), agent=cfg["name"],
                            client_id=f"asst-{message_id}")
    except DomainError as exc:
        log.info(f"listing_chat_assistant_not_sent deal={key} code={exc.code}")
        return None
    async with db.engine().begin() as conn:
        await db.execute(
            conn, "INSERT INTO integrations.qpip_deal_agent (deal_key, replies, last_buyer_message) VALUES (:k, 1, :m) "
                  "ON CONFLICT (deal_key) DO UPDATE SET replies = integrations.qpip_deal_agent.replies + 1, "
                  "last_buyer_message = EXCLUDED.last_buyer_message, updated_at = now()", {"k": key, "m": message_id})
        await db.execute(conn, "UPDATE messaging.reply_agents SET replies_sent = replies_sent + 1 WHERE account_id = :a",
                         {"a": side["handler"]})
        if reply.handoff and not (negotiator and "negotiate" in intents(text)):
            await notify(conn, account_id=side["handler"], kind="assistant_handoff", title_key="notify.assistant_handoff",
                         params={"agent": cfg["name"]}, link=f"/messages?c={deal['conversation_id']}", dedupe_window_s=900)
    del buyer_locale
    return body


# --- offers show in the chat ------------------------------------------------------------------------------------

async def on_offer(settings: Settings, negotiation_id: uuid.UUID, payload: dict[str, Any]) -> bool:
    """An offer or an answer in a negotiation: a note in the buyer's listing chat, when there is one."""
    from vendii.modules.integrations.hub import price_label

    async with db.engine().begin() as conn:
        n = await db.fetch_one(conn, "SELECT n.*, b.display_name AS buyer_name, s.display_name AS seller_name FROM "
                                     "negotiation.negotiations n JOIN identity.accounts b ON b.id = n.buyer_account_id "
                                     "JOIN identity.accounts s ON s.id = n.seller_account_id WHERE n.id = :n",
                               {"n": negotiation_id})
        if n is None:
            return False
        deal = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deals WHERE listing_id = :l AND buyer_account_id = :b",
                                  {"l": n["listing_id"], "b": n["buyer_account_id"]})
        if deal is None:
            return False
        lang = await db.fetch_val(conn, "SELECT u.locale FROM identity.accounts a JOIN identity.users u ON u.id = a.user_id "
                                        "WHERE a.id = :a", {"a": n["buyer_account_id"]})
        minor = await db.fetch_val(conn, "SELECT minor_units FROM geo.currencies WHERE code = :c", {"c": n["currency"]})
    amount = price_label(int(payload.get("amount") or 0), n["currency"], minor) or ""
    if payload.get("event") == "agreed":
        text = _note("agreed", lang, amount=amount)
    elif payload.get("event") == "confirmed":
        text = _note("confirmed", lang, amount=amount)
    elif payload.get("side") == "buyer":
        text = _note("offer_buyer", lang, amount=amount, name=n["buyer_name"])
    else:
        text = _note("offer_seller", lang, amount=amount, name=n["seller_name"])
    try:
        await qpip.hub_post(settings, deal["deal_key"], text, client_id=f"neg-{payload.get('offer_id') or negotiation_id}")
    except DomainError as exc:
        log.info(f"listing_chat_offer_note_not_sent deal={deal['deal_key']} code={exc.code}")
        return False
    return True


# --- the seller continues with one buyer ------------------------------------------------------------------------

async def continue_with(settings: Settings, ctx: RequestContext, negotiation_id: uuid.UUID) -> dict[str, Any]:
    """From the best-offers report: the seller continues personally with this buyer. Opens (or finds) the listing
    chat, and the assistant stays out of it from now on."""
    from vendii.modules.integrations.hub import HUB_SPACE, _deal_parts, _deal_scopes, _person, _row, deal_key

    uid = ctx.actor.require_user()
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        if await _row(conn) is None:
            raise NotAvailable("messages are not available right now", code="hub_not_connected")
        n = await db.fetch_one(conn, "SELECT * FROM negotiation.negotiations WHERE id = :n", {"n": negotiation_id})
        if n is None:
            raise NotFound("offer not found")
        listing = await db.fetch_one(
            conn, "SELECT id, account_id, managed_by_account_id, created_by_user_id, agent_user_id, status, title, "
                  "public_code, price_amount, price_currency FROM listing.listings WHERE id = :l", {"l": n["listing_id"]})
        if listing is None or acc not in {listing["account_id"], listing["managed_by_account_id"]}:
            raise Forbidden("this is not your listing")
        from vendii.modules.listing.service import require_handler

        await require_handler(conn, ctx, listing["id"])
        buyer_user = await db.fetch_val(conn, "SELECT user_id FROM identity.accounts WHERE id = :a", {"a": n["buyer_account_id"]})
        buyer = await _person(conn, buyer_user) if buyer_user else None
        if buyer is None:
            raise NotFound("offer not found")
        key = deal_key(listing["id"], n["buyer_account_id"])
        context, members, answerer = await _deal_parts(conn, settings, dict(listing), {**buyer, "business": None}, uid)
        me = await _person(conn, uid)
    out = await qpip.hub_deal(settings, key, context=context, members=members,
                              scopes=_deal_scopes(dict(listing), n["buyer_account_id"]))
    async with db.transaction(ctx) as conn:
        await db.execute(
            conn, "INSERT INTO integrations.qpip_deals (deal_key, listing_id, buyer_account_id, answered_by, conversation_id) "
                  "VALUES (:k, :l, :b, :a, :c) ON CONFLICT (deal_key) DO UPDATE SET answered_by = EXCLUDED.answered_by, "
                  "conversation_id = EXCLUDED.conversation_id",
            {"k": key, "l": listing["id"], "b": n["buyer_account_id"], "a": answerer, "c": out["conversation_id"]})
        await db.execute(
            conn, "INSERT INTO integrations.qpip_deal_agent (deal_key, paused_at, paused_by) VALUES (:k, now(), :u) "
                  "ON CONFLICT (deal_key) DO UPDATE SET paused_at = now(), paused_by = :u, updated_at = now()",
            {"k": key, "u": uid})
        await audit(conn, ctx, action="messaging.chat_taken_over", target_type="listing", target_id=listing["id"],
                    after={"negotiation_id": str(negotiation_id)})
        lang = await db.fetch_val(conn, "SELECT u.locale FROM identity.accounts a JOIN identity.users u ON u.id = a.user_id "
                                        "WHERE a.id = :a", {"a": n["buyer_account_id"]})
    try:
        await qpip.hub_post(settings, key, _note("taken_over", lang, name=(me or {}).get("name") or "The seller"),
                            client_id=f"takeover-{negotiation_id}")
    except DomainError as exc:  # the chat is open either way
        log.info(f"listing_chat_takeover_note_not_sent deal={key} code={exc.code}")
    return {"space": HUB_SPACE, "conversation_id": out["conversation_id"], "deal_key": key}


async def report_ready(negotiation_id: uuid.UUID) -> bool:
    """Once the seller's agent has offers from as many buyers as the report shows (5 by default), the seller hears
    about it once: the best offers wait on the listing's agent page, to pick who to continue with."""
    from vendii.modules.notify.service import notify

    async with db.engine().begin() as conn:
        listing_id = await db.fetch_val(conn, "SELECT listing_id FROM negotiation.negotiations WHERE id = :n", {"n": negotiation_id})
        agent = await db.fetch_one(conn, "SELECT * FROM negotiation.listing_agents WHERE listing_id = :l AND status = 'active' "
                                         "FOR UPDATE", {"l": listing_id}) if listing_id else None
        if agent is None or agent["report_notified_at"] is not None:
            return False
        size = await report_size(conn)
        buyers = await db.fetch_val(conn, "SELECT count(DISTINCT n.buyer_account_id) FROM negotiation.negotiations n "
                                          "WHERE n.listing_id = :l AND EXISTS (SELECT 1 FROM negotiation.offers o "
                                          "WHERE o.negotiation_id = n.id AND o.from_side = 'buyer')", {"l": listing_id})
        if (buyers or 0) < size:
            return False
        title = await db.fetch_val(conn, "SELECT title FROM listing.listings WHERE id = :l", {"l": listing_id})
        await db.execute(conn, "UPDATE negotiation.listing_agents SET report_notified_at = now() WHERE listing_id = :l",
                         {"l": listing_id})
        await notify(conn, account_id=agent["account_id"], kind="agent_report", title_key="notify.agent_report",
                     params={"count": size, "title": (title or "")[:80]}, link=f"/account/listings/{listing_id}/agent")
    return True


async def report_size(conn: AsyncConnection) -> int:
    from vendii.core.platform_settings import setting_int

    return await setting_int(conn, "negotiation.report_size", 5, lo=3, hi=10)
