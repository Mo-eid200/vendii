"""Minimal chat client for VENDII's AI features (CV reading, listing assistant, chat replies, translation).

Protocols, picked from the base URL:
  * OpenQCore Platform API (`https://api.openqcore.com/v1`, preferred): standard chat-completions shape,
    `Authorization: Bearer oqc_live_…`, stateless, JSON mode.
  * OpenQCore app API (`https://api.openqcore.com/api/v1`): `X-API-Key` header, a short-lived session per request
    (`POST /sessions`, deleted afterwards), `POST /chat/completions` with `session_id`, reply in `content`.
  * Any OpenAI-compatible endpoint: `Authorization: Bearer`, `POST /chat/completions`, reply in `choices`.

Optional: when the base URL or the key is empty, `enabled()` is False and callers use their rules-based
fallback. Never raises to callers: on any error it returns None.
"""

from __future__ import annotations

import contextlib
import json
import re
from typing import Any

import httpx

from vendii.config import Settings
from vendii.core.logging import log

OPENQCORE_DEFAULT_MODEL = "pulse"
OPENQCORE_MIN_TIMEOUT_S = 30.0   # headroom for long CVs; raw replies usually take a second or two


def _is_openqcore(settings: Settings) -> bool:
    return "openqcore" in settings.ai_base_url.lower()


def _openqcore_sessions(settings: Settings) -> bool:
    """OpenQCore's app API (/api/v1) needs a session; its Platform API (/v1) is stateless and standard."""
    return _is_openqcore(settings) and "/api/v1" in settings.ai_base_url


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


async def _ask_openqcore(settings: Settings, messages: list[dict[str, str]], *, max_tokens: int, temperature: float) -> str:
    """One session per request: OpenQCore sessions keep history, and one person's CV or chat must never be
    in the context of someone else's request. The session is deleted afterwards."""
    base = settings.ai_base_url.rstrip("/")
    headers = {"X-API-Key": settings.ai_api_key.get_secret_value(), "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=max(settings.ai_timeout_s, OPENQCORE_MIN_TIMEOUT_S)) as c:
        r = await c.post(f"{base}/sessions", json={"title": "VENDII", "kind": "chat"}, headers=headers)
        r.raise_for_status()
        data = r.json()
        sid = data.get("id") or data.get("session_id") or (data.get("session") or {}).get("id")
        if not sid:
            raise KeyError("session id")
        try:
            r = await c.post(f"{base}/chat/completions", headers=headers, json={
                "session_id": str(sid), "messages": messages, "model": _model(settings),
                "temperature": temperature, "max_tokens": max_tokens, "stream": False,
                # only our messages reach the model: no Quark persona, memory, history or tools
                "raw": True})
            r.raise_for_status()
            out = r.json()
            content = out.get("content")
            if content is None and out.get("choices"):
                content = out["choices"][0]["message"]["content"]
            return str(content or "")
        finally:
            with contextlib.suppress(httpx.HTTPError):
                await c.delete(f"{base}/sessions/{sid}", headers=headers, timeout=5.0)


async def _ask_openai(settings: Settings, messages: list[dict[str, str]], *, max_tokens: int, temperature: float) -> str:
    body = {"model": _model(settings), "temperature": temperature, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"}, "messages": messages}
    timeout = max(settings.ai_timeout_s, OPENQCORE_MIN_TIMEOUT_S) if _is_openqcore(settings) else settings.ai_timeout_s
    async with httpx.AsyncClient(timeout=timeout) as c:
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
        if _openqcore_sessions(settings):
            text = await _ask_openqcore(settings, convo, max_tokens=max_tokens, temperature=temperature)
        else:
            text = await _ask_openai(settings, convo, max_tokens=max_tokens, temperature=temperature)
        return _json_from(text)
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        log.info(f"llm_unavailable reason={type(exc).__name__}")
        return None
