"""Speech-to-text through any OpenAI-compatible /audio/transcriptions endpoint (Whisper, Groq, self-hosted).

Configure STT_URL (e.g. https://api.openai.com/v1/audio/transcriptions), STT_API_KEY and STT_MODEL.
Audio is sent once and never stored by VENDII.
"""

from __future__ import annotations

from vendii.config import Settings
from vendii.core.errors import NotAvailable, UpstreamFailed, ValidationFailed

ALLOWED = {"audio/webm", "audio/ogg", "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav", "audio/aac", "audio/m4a",
           "audio/x-m4a", "video/webm"}
MAX_BYTES = 4 * 1024 * 1024


async def transcribe(settings: Settings, data: bytes, content_type: str, lang: str | None) -> str:
    import httpx

    if not settings.stt_url:
        raise NotAvailable("voice search runs in your browser here — server transcription is not configured",
                           code="voice_server_unavailable")
    ctype = content_type.split(";")[0].strip().lower()
    if ctype not in ALLOWED:
        raise ValidationFailed("send webm, ogg, mp3, m4a or wav audio", code="voice_bad_audio")
    if not data or len(data) > MAX_BYTES:
        raise ValidationFailed("keep it under a minute", code="voice_too_long")
    files = {"file": (f"query.{ctype.split('/')[-1]}", data, ctype)}
    form = {"model": settings.stt_model, "response_format": "json", "temperature": "0"}
    if lang and len(lang) == 2:
        form["language"] = lang
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
        resp = await client.post(settings.stt_url, data=form, files=files,
                                 headers={"Authorization": f"Bearer {settings.stt_api_key.get_secret_value()}"})
    if resp.status_code != 200:
        raise UpstreamFailed("could not understand the recording — try again or type it", code="voice_failed")
    text = (resp.json().get("text") or "").strip()
    if not text:
        raise ValidationFailed("we didn't catch that — try again closer to the microphone", code="voice_empty")
    return text[:300]
