"""Minimal chat client for VENDII's AI features (CV reading, listing assistant, chat replies, translation).

Two protocols, picked from the base URL:
  * OpenQCore (`https://api.openqcore.com/api/v1`): `X-API-Key` header, a chat session created once
    (`POST /sessions`) and reused for a while, `POST /chat/completions` with `session_id`, reply in `content`.
  * Any OpenAI-compatible endpoint: `Authorization: Bearer`, `POST /chat/completions`, reply in `choices`.

Optional: when the base URL or the key is empty, `enabled()` is False and callers use their rules-based
fallback. Never raises to callers: on any error it returns None.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

import httpx

from vendii.config import Settings
from vendii.core.logging import log

OPENQCORE_DEFAULT_MODEL = "pulse"
SESSION_MAX_USES = 200           # start a fresh OpenQCore session now and then so none grows without end
SESSION_MAX_AGE_S = 6 * 3600

_session: dict[str, Any] = {"id": None, "at": 0.0, "uses": 0}
_session_lock = asyncio.Lock()


def _is_openqcore(settings: Settings) -> bool:
    return "openqcore" in settings.ai_base_url.lower()


def _model(settings: Settings) -> str:
    return settings.ai_model or (OPENQCORE_DEFAULT_MODEL if _is_openqcore(settings) else "")


def enabled(settings: Settings) -> bool:
    return bool(settings.ai_base_url and _model(settings) and settings.ai_api_key.get_secret_value())


def _json_from(text: str) -> dict[str, Any] | None:
    """The JSON object in a reply, also when it comes wrapped in a code fence or a sentence."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        out = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            out = json.loads(text[start:end + 1])
        except ValueError:
            return None
    return out if isinstance(out, dict) else None


async def _openqcore_session(c: httpx.AsyncClient, settings: Settings, base: str, headers: dict[str, str],
                             *, fresh: bool = False) -> str:
    async with _session_lock:
        now = time.monotonic()
        stale = (_session["id"] is None or _session["uses"] >= SESSION_MAX_USES
                 or now - _session["at"] > SESSION_MAX_AGE_S)
        if fresh or stale:
            r = await c.post(f"{base}/sessions", json={"title": "VENDII", "kind": "chat"}, headers=headers)
            r.raise_for_status()
            data = r.json()
            sid = data.get("id") or data.get("session_id") or (data.get("session") or {}).get("id")
            if not sid:
                raise KeyError("session id")
            _session.update(id=str(sid), at=now, uses=0)
        _session["uses"] += 1
        return str(_session["id"])


async def _ask_openqcore(settings: Settings, messages: list[dict[str, str]], *, max_tokens: int, temperature: float) -> str:
    base = settings.ai_base_url.rstrip("/")
    headers = {"X-API-Key": settings.ai_api_key.get_secret_value(), "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=settings.ai_timeout_s) as c:
        for attempt in (0, 1):
            sid = await _openqcore_session(c, settings, base, headers, fresh=attempt == 1)
            body = {"session_id": sid, "messages": messages, "model": _model(settings),
                    "temperature": temperature, "max_tokens": max_tokens, "stream": False}
            r = await c.post(f"{base}/chat/completions", json=body, headers=headers)
            if r.status_code in (404, 409, 410) and attempt == 0:
                continue  # the session was closed or deleted on their side: open a new one and retry once
            r.raise_for_status()
            data = r.json()
            content = data.get("content")
            if content is None and data.get("choices"):
                content = data["choices"][0]["message"]["content"]
            return str(content or "")
    return ""


async def _ask_openai(settings: Settings, messages: list[dict[str, str]], *, max_tokens: int, temperature: float) -> str:
    body = {"model": _model(settings), "temperature": temperature, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"}, "messages": messages}
    async with httpx.AsyncClient(timeout=settings.ai_timeout_s) as c:
        r = await c.post(settings.ai_base_url.rstrip("/") + "/chat/completions", json=body,
                         headers={"Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}"})
    r.raise_for_status()
    return str(r.json()["choices"][0]["message"]["content"])


async def chat_json(settings: Settings, system: str, messages: list[dict[str, str]], *,
                    max_tokens: int = 500, temperature: float = 0.3) -> dict[str, Any] | None:
    """Ask for a JSON object. Returns the parsed object, or None (disabled, timeout, bad output)."""
    if not enabled(settings):
        return None
    convo = [{"role": "system", "content": system + "\nReply with one JSON object only, no other text."}, *messages]
    try:
        if _is_openqcore(settings):
            text = await _ask_openqcore(settings, convo, max_tokens=max_tokens, temperature=temperature)
        else:
            text = await _ask_openai(settings, convo, max_tokens=max_tokens, temperature=temperature)
        return _json_from(text)
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        log.info(f"llm_unavailable reason={type(exc).__name__}")
        return None
