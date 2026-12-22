"""The seller's agent bargains in the listing chat itself, like a person would.

When the seller turned the agent on for a listing (the messages bar's gear: lowest price, first drop, smallest drop,
how it negotiates, the pause before answering), a buyer's offer or haggling in the chat gets an answer from it:

* It never gives the whole way at once. Each push from the buyer moves it one rung down the listing's ladder
  (ladder.py): 100 → 90 → 85 … never below the sealed lowest price, which never leaves the server.
* Before each new price it says it will see what it can do, and comes back after the seller's pause with the next
  price and a reason to take it (from the listing's facts). The words never invent things that did not happen
  ("the owner agreed"): the price is simply the best it can offer now.
* An offer that reaches the price it stands at is not accepted: the agent says it will confirm, and the owner hears
  about it. The owner decides; the agent never closes a deal.
* It writes in the buyer's own language and way of speaking, in the name of the person who answers the listing
  (themself, or as part of the company), marked as an AI assistant.
* The seller writing in the chat, or pressing Accept on the offers list, takes the chat over: the agent stays out.

Numbers come from the ladder only; the model writes the words around a price it is given.
"""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db, security
from vendii.core.errors import DomainError
from vendii.core.logging import log
from vendii.modules.ai import llm
from vendii.modules.integrations import qpip
from vendii.modules.negotiation.ladder import Ladder, next_move, rungs

# The seller's pause before a new price, when they set none: long enough to read as a real check.
DEFAULT_PAUSE = timedelta(minutes=3)

# --- what the buyer offered -----------------------------------------------------------------------------------

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:[ ,.\u066c]\d{3})+|\d+(?:[.,]\d+)?)\s*(k|K|mijë|mije|mila|ألف|الف|آلاف|الاف)?(?!\w)")
_HAGGLE = re.compile(
    r"\b(last price|best price|lowest|discount|cheaper|less|offer|deal|negotia|final price|can you do|"
    r"çmimi i fundit|zbritje|më lirë|ofert|ultimo prezzo|sconto|meno|offerta|trattabile)\b|"
    r"آخر سعر|اخر سعر|أقل|اقل|خصم|تنزل|نزّل|نزل|عرض|بكام آخر|ممكن ب|هاخده ب|تفاوض", re.IGNORECASE)


def parse_offer(text: str, asking: int) -> int | None:
    """The amount the buyer offers, in minor units, when the message holds one that reads as a price for this listing:
    between a fifth and one and a half times the asking price. "26k", "26.000", "٢٦ ألف" and "26 mijë" all count."""
    t = text.translate(_ARABIC_DIGITS)
    best: int | None = None
    for m in _NUM.finditer(t):
        raw, mult = m.group(1), m.group(2)
        if re.fullmatch(r"\d{1,3}(?:[ ,.\u066c]\d{3})+", raw):
            value = float(re.sub(r"[ ,.\u066c]", "", raw))
        else:
            value = float(raw.replace(",", "."))
        if mult:
            value *= 1000
        minor = round(value * 100)
        if asking * 0.2 <= minor <= asking * 1.5:
            best = minor if best is None else max(best, minor)
    return best


def is_haggling(text: str, offer: int | None) -> bool:
    return offer is not None or bool(_HAGGLE.search(text))


# --- the words ------------------------------------------------------------------------------------------------

LINES: dict[str, dict[str, str]] = {
    "hold": {"en": "Let me see what I can do on the price, I'll get back to you shortly.",
             "sq": "Më lejoni të shoh çfarë mund të bëj për çmimin, ju kthehem shpejt.",
             "it": "Fammi vedere cosa posso fare sul prezzo, ti rispondo a breve.",
             "ar": "خليني أشوف أقدر أعمل إيه في السعر، وأرجعلك على طول."},
    "price": {"en": "I checked what I can do: the best I can offer right now is {price}. {why}",
              "sq": "Shikova çfarë mund të bëj: më e mira që mund t'ju ofroj tani është {price}. {why}",
              "it": "Ho verificato cosa posso fare: il meglio che posso offrirti ora è {price}. {why}",
              "ar": "شفت أقدر أعمل إيه: أحسن سعر أقدر أقدمهولك دلوقتي {price}. {why}"},
    "last": {"en": "{price} is really the lowest I can go for this one.",
             "sq": "{price} është vërtet më e ulëta që mund të shkoj.",
             "it": "{price} è davvero il minimo che posso fare.",
             "ar": "{price} ده فعلًا آخر سعر أقدر أوصله."},
    "meets": {"en": "Thank you, {price} sounds good. I'll confirm with {owner} and get back to you.",
              "sq": "Faleminderit, {price} tingëllon mirë. Do ta konfirmoj me {owner} dhe ju kthehem.",
              "it": "Grazie, {price} va bene. Lo confermo con {owner} e ti faccio sapere.",
              "ar": "شكرًا، {price} كويس. هأكد مع {owner} وأرجعلك."},
    "still": {"en": "I'm still checking, I'll be back with you very soon.",
              "sq": "Ende po kontrolloj, ju kthehem shumë shpejt.",
              "it": "Sto ancora verificando, ti rispondo a breve.",
              "ar": "لسه بشوف، هرجعلك قريب جدًا."},
}


def line(key: str, lang: str | None, **kw: Any) -> str:
    texts = LINES[key]
    return texts.get(lang or "en", texts["en"]).format(**kw).strip()


SYSTEM = """You write one chat message for {owner}, a seller on VENDII, about their listing. You are their AI assistant
and the message is marked as such. Write it the way a friendly, confident salesperson texts:
* In exactly the language and way of speaking of the buyer's last message (dialect, script, tone). If you can't tell,
  use {lang}.
* {task}
* Use only these facts about the listing to make the case: {facts}
* Never mention any price except {price}. Never hint that a lower price exists, never mention a minimum, never say the
  owner agreed, was asked, or was pressed: you simply say what you can offer now.
* Never accept or close a deal, never promise delivery, payment terms or anything not in the facts.
* One to three short sentences, no lists, no emoji unless the buyer used them.
Reply as JSON: {{"reply": "..."}}"""

TASKS = {
    "hold": "Say you will see what you can do on the price and come back shortly. Mention no price at all.",
    "price": "Offer {price} as the best you can do now, with one concrete reason from the facts that it's worth it.",
    "last": "Say {price} is really the lowest you can go, warmly, with one reason it's still a good buy.",
    "meets": "Thank them: {price} works as an offer. Say you'll confirm with {owner} and come back. Don't say it is "
             "accepted.",
}


async def write(settings: Settings, kind: str, *, lang: str, owner: str, price: str, facts: str, buyer_text: str,
                why_fallback: str = "") -> str:
    """The message, written by the model when it is on, otherwise from the fixed lines."""
    fallback = line(kind if kind != "price" else "price", lang, price=price, owner=owner, why=why_fallback)
    if not llm.enabled(settings):
        return fallback
    system = SYSTEM.format(owner=owner, lang=lang, task=TASKS[kind].format(price=price, owner=owner), facts=facts or "-",
                           price=price if kind != "hold" else "(none)")
    out = await llm.chat_json(settings, system, [{"role": "user", "content": buyer_text[:1500] or "-"}], max_tokens=220,
                              temperature=0.6)
    reply = out.get("reply") if out else None
    if not isinstance(reply, str) or not reply.strip():
        return fallback
    reply = reply.strip()[:700]
    # The model may only say the price it was given: any other amount in its words and the fixed line goes instead.
    if kind != "hold":
        digits = re.sub(r"\D", "", price)
        others = [re.sub(r"\D", "", n) for n in re.findall(r"\d[\d,.\s]{2,}\d", reply)]
        if any(o and o != digits for o in others):
            return fallback
    elif re.search(r"\d{3,}", reply.replace(",", "").replace(".", "")):
        return fallback
    return reply


# --- the ladder for one listing ------------------------------------------------------------------------------

async def _ladder(conn: AsyncConnection, settings: Settings, listing: dict[str, Any]) -> tuple[Ladder, int] | None:
    a = await db.fetch_one(conn, "SELECT * FROM negotiation.listing_agents WHERE listing_id = :l AND status = 'active'",
                           {"l": listing["id"]})
    if a is None or not listing["price_amount"] or not listing.get("price_negotiable", True):
        return None
    floor = security.open_amount(settings.negotiation_enc_key.get_secret_value(), bytes(a["reservation_amount_enc"]),
                                 context=f"listing-agent:{listing['id']}")
    if floor > listing["price_amount"]:
        return None
    lad = Ladder(asking=int(listing["price_amount"]), floor=floor, first_step=int(a["first_step_amount"] or 0),
                 min_step=int(a["min_step_amount"] or 0), strategy=a["strategy"])
    return lad, int(a["reply_delay_minutes"] or 0)


def money(amount: int, currency: str | None) -> str:
    whole = amount / 100
    text = f"{whole:,.0f}" if whole == int(whole) else f"{whole:,.2f}"
    return f"€{text}" if (currency or "EUR") == "EUR" else f"{text} {currency}"


# --- a buyer haggled -----------------------------------------------------------------------------------------

async def on_haggle(settings: Settings, *, key: str, side: dict[str, Any], facts_text: str, text: str, lang: str,
                    message_id: int) -> str | None:
    """Answers a buyer's offer or haggling in a listing chat. Returns what was sent now, or None when the agent
    isn't on for this listing (the chat's usual assistant answers instead)."""
    from vendii.modules.notify.service import notify

    listing = side["listing"]
    async with db.engine().begin() as conn:
        lad = await _ladder(conn, settings, listing)
        if lad is None:
            return None
        ladder, pause_min = lad
        st = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deal_agent WHERE deal_key = :k FOR UPDATE", {"k": key})
        if st is None:
            await db.execute(conn, "INSERT INTO integrations.qpip_deal_agent (deal_key) VALUES (:k)", {"k": key})
            st = await db.fetch_one(conn, "SELECT * FROM integrations.qpip_deal_agent WHERE deal_key = :k FOR UPDATE",
                                    {"k": key})
        assert st is not None
        if st["paused_at"] is not None:
            return None
        offer = parse_offer(text, ladder.asking)
        best = max(filter(None, [st["best_offer"], offer]), default=None)
        owner = side["person"]["name"]
        cur = listing["price_currency"]
        if st["due_at"] is not None:  # a new price is already on its way: no second move for the same pause
            kind, price_now = "still", None
            move = None
        else:
            move = next_move(ladder, int(st["rung"]), offer)
            if move.meets_buyer:
                kind, price_now = "meets", move.price
            elif move.rung == int(st["rung"]):  # already at the lowest price
                kind, price_now = "last", move.price
            else:
                kind, price_now = "hold", None
        await db.execute(
            conn, "UPDATE integrations.qpip_deal_agent SET best_offer = :b, last_buyer_message = :m, replies = replies + 1, "
                  "updated_at = now() WHERE deal_key = :k", {"b": best, "m": message_id, "k": key})
        if move is not None and kind == "hold":
            pause = timedelta(minutes=pause_min) if pause_min else DEFAULT_PAUSE
            await db.execute(
                conn, "UPDATE integrations.qpip_deal_agent SET due_at = now() + :p, due_rung = :r, due_price = :price, "
                      "due_lang = :lang, due_text = :t WHERE deal_key = :k",
                {"p": pause, "r": move.rung, "price": move.price, "lang": lang, "t": text[:1500], "k": key})
        if kind == "meets":
            await db.execute(conn, "UPDATE integrations.qpip_deal_agent SET waiting_owner_at = now() WHERE deal_key = :k",
                             {"k": key})
            await notify(conn, account_id=side["handler"], kind="confirm_needed", title_key="notify.chat_offer_reached",
                         params={"amount": money(max(price_now or 0, best or 0), cur), "title": (listing["title"] or "")[:80]},
                         link=f"/messages?c={side['conversation_id']}")
    if kind == "still":
        body = line("still", lang)
    else:
        body = await write(settings, kind, lang=lang, owner=owner, price=money(price_now, cur) if price_now else "",
                           facts=facts_text, buyer_text=text)
    await _send(settings, key, side, body, f"neg-{message_id}")
    return body


async def _send(settings: Settings, key: str, side: dict[str, Any], body: str, client_id: str) -> bool:
    try:
        await qpip.hub_post(settings, key, body, from_ref=qpip.person_ref(side["person"]["user_id"]),
                            agent=f"{side['person']['name']} · AI", client_id=client_id)
        return True
    except DomainError as exc:
        log.info(f"chat_negotiator_not_sent deal={key} code={exc.code}")
        return False


# --- the pause is over: the next price (worker) --------------------------------------------------------------

async def tick(conn: AsyncConnection) -> int:
    """Sends the price replies whose pause is over. Returns how many went out."""
    from vendii.config import get_settings
    from vendii.modules.integrations import deal_agent

    settings = get_settings()
    if not settings.qpip_enabled:
        return 0
    due = await db.fetch_all(
        conn, "SELECT s.*, d.listing_id, d.answered_by, d.conversation_id FROM integrations.qpip_deal_agent s "
              "JOIN integrations.qpip_deals d ON d.deal_key = s.deal_key WHERE s.due_at <= now() AND s.paused_at IS NULL "
              "AND d.closed_at IS NULL ORDER BY s.due_at LIMIT 20")
    sent = 0
    for st in due:
        deal = {"deal_key": st["deal_key"], "listing_id": st["listing_id"], "answered_by": st["answered_by"],
                "conversation_id": st["conversation_id"]}
        side = await deal_agent._seller_side(conn, deal, require_assistant=False)
        lad = await _ladder(conn, settings, side["listing"]) if side else None
        if side is None or lad is None:
            await db.execute(conn, "UPDATE integrations.qpip_deal_agent SET due_at = NULL WHERE deal_key = :k",
                             {"k": st["deal_key"]})
            continue
        ladder = lad[0]
        r = rungs(ladder)
        rung = min(int(st["due_rung"] or 0), len(r) - 1)
        price = int(st["due_price"] or r[rung])
        kind = "last" if rung == len(r) - 1 else "price"
        facts = deal_agent.facts_line(await deal_agent._facts(conn, side["listing"]))
        body = await write(settings, kind, lang=st["due_lang"] or "en", owner=side["person"]["name"],
                           price=money(price, side["listing"]["price_currency"]), facts=facts,
                           buyer_text=st["due_text"] or "")
        side["conversation_id"] = st["conversation_id"]
        if await _send(settings, st["deal_key"], side, body, f"price-{st['deal_key'][-12:]}-{rung}"):
            await db.execute(
                conn, "UPDATE integrations.qpip_deal_agent SET rung = :r, our_price = :p, due_at = NULL, due_rung = NULL, "
                      "due_price = NULL, due_text = NULL, updated_at = now() WHERE deal_key = :k",
                {"r": rung, "p": price, "k": st["deal_key"]})
            sent += 1
    return sent


# --- the owner's view: best offers first ----------------------------------------------------------------------

async def offers(conn: AsyncConnection, listing_id: uuid.UUID) -> list[dict[str, Any]]:
    """Every chat on the listing where the buyer haggled, best offer first: for the owner to pick who to continue
    with. `our_price` is where the agent stands; `waiting` says the buyer reached it and the owner should answer."""
    return await db.fetch_all(
        conn, "SELECT d.deal_key, d.conversation_id, a.display_name AS buyer_name, s.best_offer, s.our_price, s.rung, "
              "s.waiting_owner_at IS NOT NULL AS waiting, s.paused_at IS NOT NULL AS taken_over, s.updated_at "
              "FROM integrations.qpip_deal_agent s JOIN integrations.qpip_deals d ON d.deal_key = s.deal_key "
              "JOIN identity.accounts a ON a.id = d.buyer_account_id WHERE d.listing_id = :l AND d.closed_at IS NULL "
              "AND (s.best_offer IS NOT NULL OR s.our_price IS NOT NULL) "
              "ORDER BY s.best_offer DESC NULLS LAST, s.updated_at DESC LIMIT 50", {"l": listing_id})
