"""Minimal client for an OpenAI-compatible chat endpoint (`{ai_base_url}/chat/completions`).

Optional: when ai_base_url, ai_api_key or ai_model is empty, `enabled()` is False and callers use their
rules-based fallback. Never raises to callers: on any error it returns None.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from vendii.config import Settings
from vendii.core.logging import log


def enabled(settings: Settings) -> bool:
    return bool(settings.ai_base_url and settings.ai_model and settings.ai_api_key.get_secret_value())


async def chat_json(settings: Settings, system: str, messages: list[dict[str, str]], *,
                    max_tokens: int = 500, temperature: float = 0.3) -> dict[str, Any] | None:
    """Ask for a JSON object. Returns the parsed object, or None (disabled, timeout, bad output)."""
    if not enabled(settings):
        return None
    body = {"model": settings.ai_model, "temperature": temperature, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, *messages]}
    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_s) as c:
            r = await c.post(settings.ai_base_url.rstrip("/") + "/chat/completions", json=body,
                             headers={"Authorization": f"Bearer {settings.ai_api_key.get_secret_value()}"})
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"]
        out = json.loads(text)
        return out if isinstance(out, dict) else None
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
        log.info(f"llm_unavailable reason={type(exc).__name__}")
        return None
