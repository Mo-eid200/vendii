"""Automatic translation of chat messages for people who read another language.

For each other participant with auto-translate on, the message is translated into their language (the
conversation's preferred locale, else the person's own locale) by Q-pip's engine — or, when Q-pip is not set up,
by the AI endpoint at VENDII_AI_BASE_URL. One translation per language; each reader's AI credits pay for theirs.
When their credits run out the original text simply stays as it is.
"""

from __future__ import annotations

import uuid
from typing import Any

from vendii.config import Settings
from vendii.core import db
from vendii.core.logging import log
from vendii.core.platform_settings import setting_int
from vendii.modules.ai import llm
from vendii.modules.billing import quota
from vendii.modules.integrations import qpip

SURE = {"ar", "sq", "it"}     # detect_lang only says "en" when unsure, so "en" never skips a translation


async def _engine(settings: Settings, text: str, target: str, thread: str) -> tuple[str | None, str] | None:
    """(translation, model) — translation None when the text is already in that language; None when unavailable."""
    out = await qpip.translate(settings, text, target, thread=thread)
    if out is not None:
        return (None, "qpip") if out.get("skipped") else (out["text"], "qpip")
    if llm.enabled(settings):
        r = await llm.chat_json(settings, "Translate the user's chat message into the language with code "
                                          f"'{target}'. Keep names, numbers, prices and emojis. Answer with JSON only: "
                                          '{"text": "...", "same_language": true|false}',
                                [{"role": "user", "content": text}], max_tokens=800, temperature=0)
        if r and r.get("same_language"):
            return None, "llm"
        if r and isinstance(r.get("text"), str) and r["text"].strip():
            return r["text"].strip()[:4000], f"llm:{settings.ai_model}"
    return None


async def on_message(settings: Settings, conversation_id: uuid.UUID, message_id: uuid.UUID) -> dict[str, str]:
    from vendii.modules.messaging.agent import detect_lang
    from vendii.modules.notify.service import push_realtime

    if not (settings.qpip_enabled or llm.enabled(settings)):
        return {}
    async with db.engine().begin() as conn:
        msg = await db.fetch_one(conn, "SELECT id, sender_account_id, kind, body, body_locale FROM messaging.messages "
                                       "WHERE id = :m AND deleted_at IS NULL", {"m": message_id})
        if msg is None or msg["kind"] != "text" or not (msg["body"] or "").strip():
            return {}
        readers = await db.fetch_all(
            conn, "SELECT p.account_id, coalesce(p.preferred_locale, u.locale, ou.locale) AS locale "
                  "FROM messaging.participants p JOIN identity.accounts a ON a.id = p.account_id "
                  "LEFT JOIN identity.users u ON u.id = a.user_id "
                  "LEFT JOIN LATERAL (SELECT u2.locale FROM identity.organization_members m JOIN identity.users u2 "
                  "ON u2.id = m.user_id WHERE m.organization_id = a.organization_id AND m.removed_at IS NULL "
                  "ORDER BY (m.role = 'owner') DESC LIMIT 1) ou ON true "
                  "WHERE p.conversation_id = :c AND p.left_at IS NULL AND p.auto_translate "
                  "AND p.account_id IS DISTINCT FROM :s", {"c": conversation_id, "s": msg["sender_account_id"]})
        cost = await setting_int(conn, "billing.ai_cost_translate", 1, lo=0, hi=100)
        done = {r["locale"] for r in await db.fetch_all(
            conn, "SELECT locale FROM messaging.message_translations WHERE message_id = :m", {"m": message_id})}
    src = msg["body_locale"] or detect_lang(msg["body"])
    by_locale: dict[str, list[Any]] = {}
    for r in readers:
        loc = r["locale"]
        if not loc or (loc == src and src in SURE):
            continue
        by_locale.setdefault(loc, []).append(r["account_id"])
    out: dict[str, str] = {}
    for loc, accounts in by_locale.items():
        # Only readers with credits left get (and pay for) a translation.
        async with db.engine().begin() as conn:
            paying = []
            for a in accounts:
                left = await quota.remaining(conn, a, "ai_credits")
                if cost == 0 or left is None or left >= cost:
                    paying.append(a)
        if not paying:
            out[loc] = "no_credits"
            continue
        text: str | None = None
        if loc not in done:
            got = await _engine(settings, msg["body"], loc, f"vendii:{conversation_id}")
            if got is None:
                out[loc] = "unavailable"
                continue
            text, model = got
            if text is None:
                out[loc] = "same_language"
                continue
        async with db.engine().begin() as conn:
            if loc not in done:
                await db.execute(conn, "INSERT INTO messaging.message_translations (message_id, locale, text, model_key) "
                                       "VALUES (:m, :l, :t, :k) ON CONFLICT DO NOTHING",
                                 {"m": message_id, "l": loc, "t": text, "k": model})
            else:
                text = await db.fetch_val(conn, "SELECT text FROM messaging.message_translations WHERE message_id = :m "
                                                "AND locale = :l", {"m": message_id, "l": loc})
            for a in paying:
                await quota.consume(conn, a, "ai_credits", ref=f"translate:{message_id}:{loc}", amount=cost)
        for a in paying:
            try:
                await push_realtime(a, {"type": "message.translated", "conversation_id": str(conversation_id),
                                        "message_id": str(message_id), "locale": loc, "text": text})
            except Exception as exc:
                log.info(f"translation_push_skipped reason={type(exc).__name__}")
        out[loc] = "translated"
    return out
