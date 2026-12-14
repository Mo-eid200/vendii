"""A personal reply agent for every account: it answers in the account's name when the person is away
(or always), only from what the person wrote in their assistant settings and the public facts of the
listing being discussed. It hands the conversation back to the person for anything else.

Hard rules (checked in code, not left to a model):
  * never shares phone numbers, emails, addresses, documents or anything not in its settings or the listing;
  * never agrees to a price, discount, reservation or deal (offers go through Make an offer, where the person
    or their negotiation agent decides, and both people confirm);
  * stops after `max_replies_per_conversation`, and agents talking to agents stop after
    `messaging.agent_max_consecutive` messages in a row, so two agents can never loop;
  * every message it sends is labelled as sent by the assistant;
  * the person can pause it per conversation or switch it off at any time.

With an AI model configured (settings.ai_*), replies are written by the model under these rules, and
filtered again here. Without one, a rules engine answers FAQs and listing facts in EN / SQ / IT / AR.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import Actor, RequestContext
from vendii.core.errors import Conflict, NotFound, ValidationFailed
from vendii.core.logging import log
from vendii.core.outbox import emit
from vendii.modules.ai import llm
from vendii.modules.ai.query_parser import fold

Lang = Literal["en", "sq", "it", "ar"]


# --- settings -------------------------------------------------------------------------------------------------

class Faq(BaseModel):
    q: str = Field(min_length=2, max_length=300)
    a: str = Field(min_length=1, max_length=1000)


class AgentIn(BaseModel):
    enabled: bool = False
    mode: Literal["when_away", "always"] = "when_away"
    name: str = Field(default="Assistant", min_length=1, max_length=40)
    tone: Literal["friendly", "formal", "brief"] = "friendly"
    greeting: str | None = Field(default=None, max_length=500)
    about: str | None = Field(default=None, max_length=3000)
    hours: str | None = Field(default=None, max_length=300)
    policies: str | None = Field(default=None, max_length=3000)
    faqs: list[Faq] = Field(default_factory=list, max_length=40)
    handoff_topics: list[str] = Field(default_factory=list, max_length=30)
    share_listing_facts: bool = True
    talk_to_agents: bool = True
    reply_delay_s: int = Field(default=20, ge=0, le=600)
    max_replies_per_conversation: int = Field(default=12, ge=1, le=100)


COLS = ("enabled, mode, name, tone, greeting, about, hours, policies, faqs, handoff_topics, share_listing_facts, "
        "talk_to_agents, reply_delay_s, max_replies_per_conversation, replies_sent, updated_at")


async def get_mine(ctx: RequestContext) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, f"SELECT {COLS} FROM messaging.reply_agents WHERE account_id = :a", {"a": acc})
    return row or {**AgentIn().model_dump(), "replies_sent": 0, "updated_at": None}


async def save_mine(ctx: RequestContext, body: AgentIn) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    data = body.model_dump()
    data["faqs"] = db.jsonb([f.model_dump() for f in body.faqs])
    data["handoff_topics"] = [t.strip()[:40] for t in body.handoff_topics if t.strip()]
    cols = list(data)
    async with db.transaction(ctx) as conn:
        await db.execute(
            conn, f"INSERT INTO messaging.reply_agents (account_id, {', '.join(cols)}) VALUES (:a, "
                  + ", ".join("CAST(:faqs AS jsonb)" if c == "faqs" else f":{c}" for c in cols) + ") "
                  "ON CONFLICT (account_id) DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols),
            {**data, "a": acc})
        await emit(conn, ctx, event_type="assistant.updated", aggregate_type="account", aggregate_id=acc,
                   payload={"enabled": body.enabled, "mode": body.mode})
    return await get_mine(ctx)


# --- language and text helpers --------------------------------------------------------------------------------

_SQ = re.compile(r"\b(pershendetje|tung|eshte|apartament|shtepi|qira|cmim|cmimi|dhe|nese|faleminderit|ka|jane|ku)\b")
_IT = re.compile(r"\b(ciao|buongiorno|appartamento|casa|affitto|prezzo|disponibile|grazie|dove|quanto|vorrei)\b")


def detect_lang(text: str) -> Lang:
    if re.search(r"[؀-ۿ]", text):
        return "ar"
    f = fold(text)
    if _SQ.search(f):
        return "sq"
    if _IT.search(f):
        return "it"
    return "en"


_WORD = re.compile(r"[\w؀-ۿ]+")
_STOP = {"the", "a", "an", "is", "are", "do", "you", "i", "it", "of", "to", "and", "or", "in", "on", "for", "me", "my",
         "can", "what", "how", "there", "this", "that", "e", "dhe", "te", "ne", "per", "il", "la", "di", "che",
         "في", "من", "على", "هل", "ما", "عن", "انا", "ده", "دي", "هو", "هي"}


def tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(fold(text)) if len(w) > 1 and w not in _STOP}


def match_faq(text: str, faqs: list[dict[str, Any]], threshold: float = 0.34) -> str | None:
    t = tokens(text)
    best, score = None, 0.0
    for f in faqs:
        q = tokens(str(f.get("q", "")))
        if not q or not t:
            continue
        s = len(t & q) / len(t | q)
        overlap = len(t & q) / len(q)
        s = max(s, overlap * 0.8)
        if s > score:
            best, score = str(f.get("a", "")), s
    return best if score >= threshold else None


def split_questions(goal: str, limit: int = 6) -> list[str]:
    parts = [p.strip(" -•*\t") for p in re.split(r"[\n;؟?]+", goal) if p.strip(" -•*\t")]
    return [p if p.endswith(("?", "؟")) else p + ("؟" if re.search(r"[؀-ۿ]", p) else "?") for p in parts][:limit]


_PHONE = re.compile(r"(?:\+|00)?\d[\d\s().-]{6,}\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def scrub(text: str) -> str:
    """Belt and braces: an assistant never sends contact details, whatever its settings say."""
    return _EMAIL.sub("[…]", _PHONE.sub("[…]", text)).strip()


# --- intents (multilingual, folded) ---------------------------------------------------------------------------

INTENTS: dict[str, tuple[str, ...]] = {
    "greeting": ("hello", "hi", "hey", "pershendetje", "tung", "ciao", "buongiorno", "salve", "السلام", "مرحبا",
                 "اهلا", "هاي", "صباح", "مساء"),
    "negotiate": ("discount", "last price", "best price", "lower", "negotiable", "offer", "ulje", "cmimi i fundit",
                  "sconto", "ultimo prezzo", "trattabile", "اخر سعر", "خصم", "تخفيض", "ينزل", "قابل للتفاوض", "عرض"),
    "available": ("available", "still", "sold", "free", "disponibil", "ende", "shitur", "ancora", "venduto", "متاح",
                  "لسه", "موجود", "اتباع", "متوفر"),
    "price": ("price", "cost", "how much", "cmim", "sa kushton", "prezzo", "quanto costa", "سعر", "بكام", "كام", "تكلفة"),
    "location": ("where", "location", "address", "ku ndodhet", "zona", "dove", "posizione", "فين", "مكان", "موقع",
                 "عنوان", "منطقة"),
    "size": ("size", "m2", "sqm", "square", "meters", "siperfaqe", "metra", "metri", "superficie", "مساحة", "متر"),
    "rooms": ("room", "bedroom", "bed", "dhom", "gjum", "camere", "stanze", "غرف", "اوض", "غرفة", "اوضة"),
    "viewing": ("visit", "viewing", "see it", "appointment", "vizit", "takim", "visita", "appuntamento", "معاينة",
                "اشوف", "زيارة", "موعد", "اجي"),
    "documents": ("document", "papers", "title deed", "ownership", "hipotek", "dokument", "certificat", "documenti",
                  "اوراق", "مستندات", "عقد", "ملكية", "تسجيل"),
    "hours": ("open", "hours", "when can", "orar", "orari", "aperto", "مواعيد", "امتى", "ساعات"),
}


def intents(text: str) -> set[str]:
    f = " " + fold(text) + " "
    return {k for k, words in INTENTS.items() if any(fold(w) in f for w in words)}


# --- localized phrases ----------------------------------------------------------------------------------------

T: dict[str, dict[Lang, str]] = {
    "hello": {"en": "Hello! I'm {agent}, {owner}'s assistant.", "sq": "Përshëndetje! Jam {agent}, asistenti i {owner}.",
              "it": "Ciao! Sono {agent}, l'assistente di {owner}.", "ar": "أهلًا! أنا {agent}، مساعد {owner}."},
    "handoff": {"en": "I've passed your question to {owner}, who will reply personally.",
                "sq": "Pyetjen ia kalova {owner}, që do t'ju përgjigjet personalisht.",
                "it": "Ho girato la domanda a {owner}, che ti risponderà di persona.",
                "ar": "حوّلت سؤالك إلى {owner} وسيرد عليك بنفسه."},
    "hours_tail": {"en": " Usually available: {hours}.", "sq": " Zakonisht në dispozicion: {hours}.",
                   "it": " Di solito disponibile: {hours}.", "ar": " المواعيد المعتادة: {hours}."},
    "negotiate": {"en": "I can't agree on prices myself. Please use “Make an offer” on the listing and {owner} will decide.",
                  "sq": "Nuk mund të bie dakord për çmime. Përdorni “Bëj ofertë” te njoftimi dhe {owner} vendos.",
                  "it": "Non posso accordare prezzi. Usa “Fai un'offerta” nell'annuncio e deciderà {owner}.",
                  "ar": "لا أستطيع الاتفاق على الأسعار بنفسي. استخدم «قدّم عرضًا» في الإعلان وسيقرر {owner}."},
    "available_yes": {"en": "Yes, it's still available.", "sq": "Po, është ende në dispozicion.",
                      "it": "Sì, è ancora disponibile.", "ar": "أيوه، لسه متاح."},
    "available_no": {"en": "It's currently {status}.", "sq": "Aktualisht është {status}.", "it": "Al momento è {status}.",
                     "ar": "حاليًا حالته: {status}."},
    "price": {"en": "The asking price is {price}{neg}.", "sq": "Çmimi i kërkuar është {price}{neg}.",
              "it": "Il prezzo richiesto è {price}{neg}.", "ar": "السعر المطلوب {price}{neg}."},
    "neg": {"en": " (open to offers)", "sq": " (i negociueshëm)", "it": " (trattabile)", "ar": " (قابل للتفاوض)"},
    "location": {"en": "It's in {place}.", "sq": "Ndodhet në {place}.", "it": "Si trova a {place}.", "ar": "المكان: {place}."},
    "size": {"en": "Size: {size} m².", "sq": "Sipërfaqja: {size} m².", "it": "Superficie: {size} m².", "ar": "المساحة: {size} م²."},
    "rooms": {"en": "Bedrooms: {rooms}.", "sq": "Dhoma gjumi: {rooms}.", "it": "Camere: {rooms}.", "ar": "عدد الغرف: {rooms}."},
    "viewing": {"en": "Viewings: {text}", "sq": "Vizitat: {text}", "it": "Visite: {text}", "ar": "المعاينة: {text}"},
    "noted": {"en": "Thanks for your message.", "sq": "Faleminderit për mesazhin.", "it": "Grazie per il messaggio.",
              "ar": "شكرًا لرسالتك."},
    "ask_intro": {"en": "Hello, I'm {agent}, {owner}'s assistant. {owner} would like to know:",
                  "sq": "Përshëndetje, jam {agent}, asistenti i {owner}. {owner} do të donte të dinte:",
                  "it": "Salve, sono {agent}, l'assistente di {owner}. {owner} vorrebbe sapere:",
                  "ar": "أهلًا، أنا {agent} مساعد {owner}. {owner} يحب يعرف:"},
    "answers_intro": {"en": "Here are the answers I can give:", "sq": "Ja përgjigjet që mund të jap:",
                      "it": "Ecco le risposte che posso dare:", "ar": "دي الإجابات اللي أقدر أقولها:"},
    "unknown": {"en": "{owner} will answer this personally.", "sq": "{owner} do ta përgjigjet personalisht.",
                "it": "Risponderà {owner} di persona.", "ar": "{owner} هيرد على ده بنفسه."},
    "thanks": {"en": "Thank you! I've passed this to {owner}.", "sq": "Faleminderit! Ia kalova {owner}.",
               "it": "Grazie! L'ho girato a {owner}.", "ar": "شكرًا! وصّلت ده لـ {owner}."},
}


def say(key: str, lang: Lang, **kw: Any) -> str:
    return T[key][lang].format(**kw)


# --- listing facts --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Facts:
    title: str | None = None
    status: str | None = None
    price: str | None = None
    negotiable: bool = False
    place: str | None = None
    size: str | None = None
    rooms: str | None = None
    extra: str | None = None   # a few other attributes, for the model


async def listing_facts(conn: AsyncConnection, conversation_id: uuid.UUID, owner: uuid.UUID) -> Facts:
    r = await db.fetch_one(
        conn, "SELECT l.title, l.status, l.price_amount, l.price_currency, l.price_period, l.price_negotiable, l.attributes, "
              "g.name_i18n AS place FROM messaging.conversations c JOIN listing.listings l ON l.id = c.listing_id "
              "LEFT JOIN geo.locations g ON g.id = l.location_id WHERE c.id = :c "
              "AND :o IN (l.account_id, l.managed_by_account_id)", {"c": conversation_id, "o": owner})
    if r is None:
        return Facts()
    a = r["attributes"] or {}
    place = r["place"] if isinstance(r["place"], str) else ((r["place"] or {}).get("en") or next(iter((r["place"] or {}).values()), None))
    price = None
    if r["price_amount"]:
        price = f"{r['price_amount'] / 100:,.0f} {r['price_currency'] or ''}".strip()
        if r["price_period"] and r["price_period"] != "once":
            price += f" / {r['price_period']}"
    extra_keys = ("bathrooms", "floor", "year", "mileage_km", "fuel", "gearbox", "furnished", "parking", "elevator")
    extra = ", ".join(f"{k}: {a[k]}" for k in extra_keys if k in a)
    return Facts(title=r["title"], status=r["status"], price=price, negotiable=bool(r["price_negotiable"]), place=place,
                 size=str(a.get("area_m2") or a.get("size_m2") or "") or None,
                 rooms=str(a.get("bedrooms") or a.get("rooms") or "") or None, extra=extra or None)


# --- composing a reply ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Reply:
    text: str
    handoff: bool
    lang: Lang


def compose_rules(cfg: dict[str, Any], facts: Facts, text: str, owner: str, *, first: bool) -> Reply:
    lang = detect_lang(text)
    found = intents(text)
    f = fold(text)
    parts: list[str] = []
    if first:
        parts.append(say("hello", lang, agent=cfg["name"], owner=owner))
        if cfg.get("greeting"):
            parts.append(cfg["greeting"])
    if any(fold(t) in f for t in cfg.get("handoff_topics") or []):
        parts.append(say("handoff", lang, owner=owner))
        return Reply(scrub(" ".join(parts)), True, lang)
    if "negotiate" in found:
        parts.append(say("negotiate", lang, owner=owner))
        return Reply(scrub(" ".join(parts)), True, lang)
    answered = False
    faq = match_faq(text, cfg.get("faqs") or [])
    if faq:
        parts.append(faq)
        answered = True
    if cfg.get("share_listing_facts", True) and facts.title:
        if "available" in found:
            parts.append(say("available_yes", lang) if facts.status == "active"
                         else say("available_no", lang, status=facts.status))
            answered = True
        if "price" in found and facts.price:
            parts.append(say("price", lang, price=facts.price, neg=say("neg", lang) if facts.negotiable else ""))
            answered = True
        if "location" in found and facts.place:
            parts.append(say("location", lang, place=facts.place))
            answered = True
        if "size" in found and facts.size:
            parts.append(say("size", lang, size=facts.size))
            answered = True
        if "rooms" in found and facts.rooms:
            parts.append(say("rooms", lang, rooms=facts.rooms))
            answered = True
    if "viewing" in found and (cfg.get("policies") or cfg.get("hours")):
        parts.append(say("viewing", lang, text=cfg.get("hours") or cfg.get("policies")))
        answered = True
    elif "hours" in found and cfg.get("hours"):
        parts.append(cfg["hours"])
        answered = True
    if answered:
        return Reply(scrub(" ".join(parts)), False, lang)
    if found == {"greeting"} and first:
        return Reply(scrub(" ".join(parts)), False, lang)
    tail = say("hours_tail", lang, hours=cfg["hours"]) if cfg.get("hours") else ""
    parts.append(say("handoff", lang, owner=owner) + tail)
    return Reply(scrub(" ".join(parts)), True, lang)


SYSTEM = """You are {agent}, the messaging assistant of {owner} on VENDII, a marketplace for homes and vehicles.
Reply to the latest message in the conversation, in the same language it was written in, {tone}, in at most 3 short sentences.
Use ONLY the information below. If the answer is not there, say {owner} will reply personally and set handoff to true.
Never: invent facts; share phone numbers, emails or addresses; agree to a price, discount, reservation or deal
(say to use "Make an offer" and set handoff to true); reveal anything about other buyers; give legal or financial advice.
{greeting_rule}
Answer with JSON only: {{"reply": "...", "handoff": true|false}}.

About {owner}: {about}
Hours: {hours}
Policies: {policies}
FAQ: {faqs}
Handoff topics (always set handoff true): {handoff}
Listing: {listing}"""

TONE = {"friendly": "warm and friendly", "formal": "polite and formal", "brief": "short and to the point"}


async def compose(settings: Settings, cfg: dict[str, Any], facts: Facts, history: list[dict[str, Any]],
                  text: str, owner: str, *, first: bool, bill_to: uuid.UUID | str | None = None,
                  bill_ref: str | None = None) -> Reply:
    """AI-written when the AI endpoint is set and `bill_to` has AI credits left; otherwise the rules engine."""
    from vendii.core.platform_settings import setting_int
    from vendii.modules.billing import quota

    rules = compose_rules(cfg, facts, text, owner, first=first)
    if not llm.enabled(settings) or (rules.handoff and "negotiate" in intents(text)):
        return rules
    cost = 1
    if bill_to is not None:
        async with db.engine().begin() as conn:
            cost = await setting_int(conn, "billing.ai_cost_reply", 1, lo=0, hi=100)
            left = await quota.remaining(conn, bill_to, "ai_credits")
        if cost and left is not None and left < cost:
            return rules  # credits used up this month: the rules engine still answers
    listing = "none" if not (facts.title and cfg.get("share_listing_facts", True)) else (
        f"{facts.title}; status {facts.status}; price {facts.price or 'on request'}"
        f"{' (negotiable)' if facts.negotiable else ''}; place {facts.place}; size {facts.size} m2; "
        f"bedrooms {facts.rooms}; {facts.extra or ''}")
    system = SYSTEM.format(
        agent=cfg["name"], owner=owner, tone=TONE.get(cfg.get("tone", "friendly"), "friendly"),
        greeting_rule=("Start by introducing yourself as the assistant." + (f" Then say: {cfg['greeting']}" if cfg.get("greeting") else ""))
        if first else "Do not introduce yourself again.",
        about=cfg.get("about") or "-", hours=cfg.get("hours") or "-", policies=cfg.get("policies") or "-",
        faqs="; ".join(f"Q: {f['q']} A: {f['a']}" for f in cfg.get("faqs") or []) or "-",
        handoff=", ".join(cfg.get("handoff_topics") or []) or "-", listing=listing)
    turns = [{"role": "assistant" if m["mine"] else "user", "content": m["body"] or ""} for m in history[-10:]]
    out = await llm.chat_json(settings, system, turns or [{"role": "user", "content": text}])
    if not out or not isinstance(out.get("reply"), str) or not out["reply"].strip():
        return rules
    if bill_to is not None:
        async with db.engine().begin() as conn:
            await quota.consume(conn, bill_to, "ai_credits", ref=bill_ref or f"reply:{uuid.uuid4()}", amount=cost)
    return Reply(scrub(out["reply"])[:1200], bool(out.get("handoff")), rules.lang)


# --- when to answer -------------------------------------------------------------------------------------------

_tasks: set[asyncio.Task[None]] = set()


async def on_message(settings: Settings, conversation_id: uuid.UUID, message_id: uuid.UUID) -> list[str]:
    """Called by the worker for every new message. Schedules replies for participants whose assistant should
    answer; returns the account ids scheduled (for tests and logs)."""
    from vendii.modules.messaging.presence import effective, live_state, prefs

    async with db.engine().begin() as conn:
        msg = await db.fetch_one(conn, "SELECT id, sender_account_id, sent_by, kind, body, payload FROM messaging.messages "
                                       "WHERE id = :m", {"m": message_id})
        if msg is None or msg["sender_account_id"] is None or msg["kind"] != "text" or (msg["payload"] or {}).get("session_id"):
            return []
        candidates = await db.fetch_all(
            conn, "SELECT p.account_id, p.agent_paused, ra.* FROM messaging.participants p "
                  "JOIN messaging.reply_agents ra ON ra.account_id = p.account_id "
                  "WHERE p.conversation_id = :c AND p.account_id <> :s AND p.left_at IS NULL AND ra.enabled",
            {"c": conversation_id, "s": msg["sender_account_id"]})
        if not candidates:
            return []
        cap = await db.fetch_val(conn, "SELECT coalesce((SELECT (value #>> '{}')::int FROM admin.settings "
                                       "WHERE key = 'messaging.agent_max_consecutive'), 6)")
        recent = await db.fetch_all(conn, "SELECT sent_by FROM messaging.messages WHERE conversation_id = :c "
                                          "ORDER BY created_at DESC, id DESC LIMIT :n", {"c": conversation_id, "n": cap})
        agents_in_a_row = len(recent) >= cap and all(r["sent_by"] == "agent" for r in recent)
        p = await prefs(conn, [c["account_id"] for c in candidates])
    scheduled = []
    for c in candidates:
        if c["agent_paused"]:
            continue
        if msg["sent_by"] == "agent" and not c["talk_to_agents"]:
            continue
        if agents_in_a_row:
            await _agents_paused(conversation_id)
            break
        if c["mode"] == "when_away":
            live, idle = await live_state(c["account_id"])
            if effective(p[str(c["account_id"])]["mode"], live, idle) == "online":
                continue
        delay = 2 if msg["sent_by"] == "agent" else int(c["reply_delay_s"])
        t = asyncio.create_task(_reply_later(settings, conversation_id, c["account_id"], message_id, delay))
        _tasks.add(t)
        t.add_done_callback(_tasks.discard)
        scheduled.append(str(c["account_id"]))
    return scheduled


async def _agents_paused(conversation_id: uuid.UUID) -> None:
    from vendii.modules.notify.service import notify

    async with db.engine().begin() as conn:
        people = await db.fetch_all(conn, "SELECT account_id FROM messaging.participants WHERE conversation_id = :c "
                                          "AND left_at IS NULL", {"c": conversation_id})
        for p in people:
            await notify(conn, account_id=p["account_id"], kind="agents_paused", title_key="notify.agents_paused",
                         link=f"/inbox?c={conversation_id}", dedupe_window_s=3600)


async def _reply_later(settings: Settings, conversation_id: uuid.UUID, owner: uuid.UUID, message_id: uuid.UUID,
                       delay: int) -> None:
    try:
        await asyncio.sleep(delay)
        await reply_now(settings, conversation_id, owner, message_id)
    except Exception as exc:  # a failed auto-reply must never take the worker down
        log.warning(f"assistant_reply_failed conversation_id={conversation_id} error={exc}")


async def reply_now(settings: Settings, conversation_id: uuid.UUID, owner: uuid.UUID, message_id: uuid.UUID) -> dict[str, Any] | None:
    """Answer `message_id` as `owner`'s assistant, unless someone already answered after it."""
    from vendii.modules.messaging.service import SendIn, _insert_message
    from vendii.modules.notify.service import notify

    async with db.engine().begin() as conn:
        cfg = await db.fetch_one(conn, "SELECT ra.*, a.display_name, a.user_id FROM messaging.reply_agents ra "
                                       "JOIN identity.accounts a ON a.id = ra.account_id WHERE ra.account_id = :a "
                                       "AND ra.enabled AND a.status = 'active'", {"a": owner})
        if cfg is None:
            return None
        newer = await db.fetch_val(conn, "SELECT 1 FROM messaging.messages WHERE conversation_id = :c AND id > :m "
                                         "AND sender_account_id = :o", {"c": conversation_id, "m": message_id, "o": owner})
        mine = await db.fetch_val(conn, "SELECT count(*) FROM messaging.messages WHERE conversation_id = :c "
                                        "AND sender_account_id = :o AND sent_by = 'agent'", {"c": conversation_id, "o": owner})
        if newer or mine >= cfg["max_replies_per_conversation"]:
            return None
        msg = await db.fetch_one(conn, "SELECT body FROM messaging.messages WHERE id = :m", {"m": message_id})
        history = await db.fetch_all(conn, "SELECT body, sender_account_id = :o AS mine FROM messaging.messages "
                                           "WHERE conversation_id = :c AND kind = 'text' ORDER BY created_at DESC, id DESC LIMIT 12",
                                     {"c": conversation_id, "o": owner})
        facts = await listing_facts(conn, conversation_id, owner)
    reply = await compose(settings, dict(cfg), facts, list(reversed(history)), (msg or {}).get("body") or "",
                          cfg["display_name"], first=mine == 0, bill_to=owner, bill_ref=f"reply:{message_id}")
    ctx = RequestContext(actor=Actor(kind="agent", user_id=cfg["user_id"], account_id=owner), trace_id=f"assistant-{message_id}",
                         country="AL")
    async with db.transaction(ctx) as conn:
        out = await _insert_message(conn, ctx, conversation_id, SendIn(
            body=reply.text, client_message_id=f"asst-{message_id}-{owner}"[:64],
            payload={"agent_name": cfg["name"], "handoff": reply.handoff, "in_reply_to": str(message_id)}))
        await db.execute(conn, "UPDATE messaging.reply_agents SET replies_sent = replies_sent + 1 WHERE account_id = :a",
                         {"a": owner})
        if reply.handoff:
            await notify(conn, account_id=owner, kind="assistant_handoff", title_key="notify.assistant_handoff",
                         params={"agent": cfg["name"]}, link=f"/inbox?c={conversation_id}", dedupe_window_s=900)
    return out


async def preview(settings: Settings, ctx: RequestContext, text: str, listing_id: uuid.UUID | None) -> dict[str, Any]:
    """Try the assistant with a message, without sending anything."""
    acc = ctx.actor.require_account()
    cfg = await get_mine(ctx)
    async with db.read_only() as conn:
        owner = await db.fetch_val(conn, "SELECT display_name FROM identity.accounts WHERE id = :a", {"a": acc})
        facts = Facts()
        if listing_id:
            r = await db.fetch_one(conn, "SELECT id FROM listing.listings WHERE id = :l AND :a IN (account_id, managed_by_account_id)",
                                   {"l": listing_id, "a": acc})
            if r:
                tmp = await db.fetch_one(
                    conn, "SELECT l.title, l.status, l.price_amount, l.price_currency, l.price_period, l.price_negotiable, "
                          "l.attributes, g.name_i18n AS place FROM listing.listings l LEFT JOIN geo.locations g ON g.id = l.location_id "
                          "WHERE l.id = :l", {"l": listing_id})
                if tmp:
                    a = tmp["attributes"] or {}
                    place = tmp["place"].get("en") if isinstance(tmp["place"], dict) else tmp["place"]
                    facts = Facts(title=tmp["title"], status=tmp["status"],
                                  price=f"{tmp['price_amount'] / 100:,.0f} {tmp['price_currency']}" if tmp["price_amount"] else None,
                                  negotiable=tmp["price_negotiable"], place=place,
                                  size=str(a.get("area_m2") or "") or None, rooms=str(a.get("bedrooms") or "") or None)
    reply = await compose(settings, {**cfg, "enabled": True}, facts, [], text, owner or "", first=True, bill_to=acc)
    return {"reply": reply.text, "handoff": reply.handoff, "lang": reply.lang, "ai": llm.enabled(settings)}


# --- agent-to-agent sessions ----------------------------------------------------------------------------------

class SessionIn(BaseModel):
    goal: str = Field(min_length=3, max_length=1000)


async def start_session(ctx: RequestContext, conversation_id: uuid.UUID, body: SessionIn) -> dict[str, Any]:
    """"Ask their assistant": my assistant asks the questions, theirs answers what it knows, I get a summary."""
    acc = ctx.actor.require_account()
    questions = split_questions(body.goal)
    if not questions:
        raise ValidationFailed("write at least one question", code="no_questions")
    async with db.transaction(ctx) as conn:
        if not await db.fetch_val(conn, "SELECT 1 FROM messaging.participants WHERE conversation_id = :c AND account_id = :a "
                                        "AND left_at IS NULL", {"c": conversation_id, "a": acc}):
            raise NotFound("conversation not found")
        if await db.fetch_val(conn, "SELECT 1 FROM messaging.agent_sessions WHERE conversation_id = :c AND status = 'running'",
                              {"c": conversation_id}):
            raise Conflict("the assistants are already talking here", code="session_running")
        sid = await db.fetch_val(
            conn, "INSERT INTO messaging.agent_sessions (conversation_id, started_by_account_id, goal, questions) "
                  "VALUES (:c, :a, :g, CAST(:q AS jsonb)) RETURNING id",
            {"c": conversation_id, "a": acc, "g": body.goal, "q": db.jsonb([{"q": q} for q in questions])})
        await emit(conn, ctx, event_type="agent_session.started", aggregate_type="conversation",
                   aggregate_id=conversation_id, payload={"session_id": str(sid)})
    return {"id": sid, "questions": questions, "status": "running"}


async def run_session(settings: Settings, session_id: uuid.UUID, pace_s: float = 1.5) -> dict[str, Any] | None:
    """Worker side: ask → answer → summarize, within max_turns. Each step is a real, labelled message."""
    from vendii.modules.messaging.service import SendIn, _insert_message
    from vendii.modules.notify.service import notify

    async with db.engine().begin() as conn:
        s = await db.fetch_one(conn, "SELECT * FROM messaging.agent_sessions WHERE id = :id AND status = 'running'", {"id": session_id})
        if s is None:
            return None
        asker = await db.fetch_one(conn, "SELECT a.id, a.display_name, a.user_id, coalesce(ra.name, 'Assistant') AS agent "
                                         "FROM identity.accounts a LEFT JOIN messaging.reply_agents ra ON ra.account_id = a.id "
                                         "WHERE a.id = :a", {"a": s["started_by_account_id"]})
        other = await db.fetch_one(
            conn, "SELECT a.id, a.display_name, a.user_id, ra.enabled, ra.talk_to_agents, ra.name AS agent, p.agent_paused "
                  "FROM messaging.participants p JOIN identity.accounts a ON a.id = p.account_id "
                  "LEFT JOIN messaging.reply_agents ra ON ra.account_id = a.id "
                  "WHERE p.conversation_id = :c AND p.account_id <> :a AND p.left_at IS NULL LIMIT 1",
            {"c": s["conversation_id"], "a": s["started_by_account_id"]})
    assert asker is not None
    qs = [q["q"] for q in s["questions"]]
    lang = detect_lang(" ".join(qs))

    async def post(account: dict[str, Any], agent: str, text: str, step: str) -> None:
        ctx = RequestContext(actor=Actor(kind="agent", user_id=account["user_id"], account_id=account["id"]),
                             trace_id=f"session-{session_id}", country="AL")
        async with db.transaction(ctx) as conn:
            await _insert_message(conn, ctx, s["conversation_id"], SendIn(
                body=scrub(text), client_message_id=f"ses-{session_id}-{step}"[:64],
                payload={"agent_name": agent, "session_id": str(session_id)}))
            await db.execute(conn, "UPDATE messaging.agent_sessions SET turns = turns + 1 WHERE id = :id", {"id": session_id})

    intro = say("ask_intro", lang, agent=asker["agent"], owner=asker["display_name"])
    await post(asker, asker["agent"], intro + "\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(qs, 1)), "ask")
    await asyncio.sleep(pace_s)

    can_answer = other is not None and other["enabled"] and other["talk_to_agents"] and not other["agent_paused"]
    answers: list[dict[str, Any]] = []
    if can_answer:
        assert other is not None
        async with db.engine().begin() as conn:
            cfg = await db.fetch_one(conn, "SELECT * FROM messaging.reply_agents WHERE account_id = :a", {"a": other["id"]})
            facts = await listing_facts(conn, s["conversation_id"], other["id"])
        lines = []
        for i, q in enumerate(qs, 1):
            r = await compose(settings, dict(cfg or {}), facts, [], q, other["display_name"], first=False,
                              bill_to=other["id"], bill_ref=f"session:{session_id}:{i}")
            known = not r.handoff
            answers.append({"q": q, "answer": r.text if known else None, "answered_by": "agent" if known else None})
            lines.append(f"{i}. {r.text if known else say('unknown', lang, owner=other['display_name'])}")
        await post(other, other["agent"], say("answers_intro", lang) + "\n" + "\n".join(lines), "answer")
        await asyncio.sleep(pace_s)
    else:
        answers = [{"q": q, "answer": None, "answered_by": None} for q in qs]
    open_qs = [a["q"] for a in answers if not a["answer"]]
    summary = "\n".join(f"• {a['q']} → {a['answer'] or '…'}" for a in answers)
    status = "done" if not open_qs else "handed_over"
    if can_answer:
        await post(asker, asker["agent"], say("thanks", lang, owner=asker["display_name"]), "thanks")
    async with db.engine().begin() as conn:
        await db.execute(conn, "UPDATE messaging.agent_sessions SET status = :st, questions = CAST(:q AS jsonb), summary = :sm, "
                               "finished_at = now() WHERE id = :id",
                         {"st": status, "q": db.jsonb(answers), "sm": summary, "id": session_id})
        await notify(conn, account_id=asker["id"], kind="agent_session_done", title_key="notify.agent_session_done",
                     params={"answered": len(qs) - len(open_qs), "total": len(qs)}, link=f"/inbox?c={s['conversation_id']}")
        if open_qs and other is not None:
            await notify(conn, account_id=other["id"], kind="questions_waiting", title_key="notify.questions_waiting",
                         params={"count": len(open_qs)}, link=f"/inbox?c={s['conversation_id']}")
    return {"status": status, "answers": answers, "summary": summary}


async def sessions(ctx: RequestContext, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        if not await db.fetch_val(conn, "SELECT 1 FROM messaging.participants WHERE conversation_id = :c AND account_id = :a "
                                        "AND left_at IS NULL", {"c": conversation_id, "a": acc}):
            raise NotFound("conversation not found")
        return await db.fetch_all(conn, "SELECT id, started_by_account_id, goal, questions, status, summary, created_at, finished_at "
                                        "FROM messaging.agent_sessions WHERE conversation_id = :c ORDER BY created_at DESC LIMIT 20",
                                  {"c": conversation_id})


async def pause_here(ctx: RequestContext, conversation_id: uuid.UUID, paused: bool) -> None:
    acc = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE messaging.participants SET agent_paused = :p WHERE conversation_id = :c AND account_id = :a",
                         {"p": paused, "c": conversation_id, "a": acc})
