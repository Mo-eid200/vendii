"""Outbound channels: email through Resend, phone codes through WhatsApp Cloud API.

In dev/test, without credentials, messages are logged (and emails go to Mailpit when it runs) so
the full sign-up flow works offline. In prod the app refuses to start without both providers.
"""

from __future__ import annotations

import asyncio
import os
import smtplib
from email.message import EmailMessage
from typing import Any

import httpx

from vendii.config import Settings
from vendii.core.logging import log
from vendii.modules.notify.templates import render

RESEND_URL = "https://api.resend.com/emails"


class ChannelUnavailable(RuntimeError):
    pass


def whatsapp_ready(settings: Settings) -> bool:
    """Codes can go out on WhatsApp: the Cloud API keys are set (dev and test print the code instead)."""
    return bool(settings.whatsapp_token.get_secret_value() and settings.whatsapp_phone_number_id) \
        or settings.env in {"dev", "test"}


async def send_otp(settings: Settings, *, channel: str, destination: str, code: str, locale: str,
                   country: str | None = None, purpose: str = "login") -> None:
    if channel == "email":
        # One wording per purpose: signing in, confirming an address, resetting a password, a company's work email.
        mail = render("otp", locale, {"code": code, "variant": purpose if purpose != "login" else ""})
        await send_email(settings, to=destination, subject=mail.subject, html=mail.html, text=mail.text,
                         tags={"kind": "otp"})
        return
    if channel == "sms":
        raise ChannelUnavailable("SMS is not offered; use WhatsApp")
    await send_whatsapp_otp(settings, phone=destination, code=code, locale=locale, country=country)


def whatsapp_otp_payload(*, phone: str, code: str, template: str, language: str) -> dict[str, Any]:
    """Authentication template with a copy-code button (Meta Cloud API). The code is sent twice:
    once for the body text and once for the button's copy action. Pure, for tests."""
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": phone.lstrip("+"),
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language},
            "components": [
                {"type": "body", "parameters": [{"type": "text", "text": code}]},
                {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]},
            ],
        },
    }


WHATSAPP_LANG = {"sq": "sq", "en": "en_US", "it": "it", "ar": "ar", "el": "el", "mk": "mk", "sr": "sr", "de": "de", "tr": "tr"}


async def send_whatsapp_otp(settings: Settings, *, phone: str, code: str, locale: str, country: str | None) -> None:
    token = settings.whatsapp_token.get_secret_value()
    if not token or not settings.whatsapp_phone_number_id:
        if settings.env in {"dev", "test"}:
            log.warning("dev_whatsapp_otp", destination=phone[-4:], dev_code=code)
            return
        raise ChannelUnavailable("WhatsApp is not configured")
    language = WHATSAPP_LANG.get(locale, "en_US")
    if country:
        from vendii.core.country import countries

        info = (await countries()).get(country)
        if info and info.whatsapp_locale and locale not in WHATSAPP_LANG:
            language = info.whatsapp_locale
    url = f"https://graph.facebook.com/{settings.whatsapp_api_version}/{settings.whatsapp_phone_number_id}/messages"
    body = whatsapp_otp_payload(phone=phone, code=code, template=settings.whatsapp_otp_template, language=language)
    async with httpx.AsyncClient(timeout=10) as client:
        res = await client.post(url, json=body, headers={"Authorization": f"Bearer {token}"})
        if res.status_code == 400 and language != "en_US":
            # Template not approved in this language yet: fall back to English rather than fail sign-in.
            body["template"]["language"]["code"] = "en_US"
            res = await client.post(url, json=body, headers={"Authorization": f"Bearer {token}"})
    if res.status_code >= 300:
        log.error("whatsapp_send_failed", status=res.status_code, body=res.text[:300])
        raise ChannelUnavailable("could not send the WhatsApp code")


SENDER_NAMES = ("security", "billing", "team", "support", "news")


def sender_for(settings: Settings, kind: str | None, sender: str | None = None) -> tuple[str, str | None]:
    """(From, Reply-To) for one email. Like OpenQCore: each kind of email comes from its own address (security@,
    billing@, team@, support@, news@) and a reply goes back to that same address, which lands in that mailbox of the
    team inbox. Everything else comes from no-reply@, answered at VENDII_MAIL_REPLY_TO when that is set."""
    from vendii.modules.notify.copy_more import SENDER

    name = sender or SENDER.get(kind or "")
    if name in SENDER_NAMES:
        value = str(getattr(settings, f"mail_from_{name}", "") or "").strip()
        if value:
            address = value[value.find("<") + 1:value.rfind(">")] if "<" in value else value
            return value, address
    return settings.mail_from, settings.mail_reply_to


async def send_email(settings: Settings, *, to: str, subject: str, html: str, text: str,
                     tags: dict[str, str] | None = None, idempotency_key: str | None = None,
                     unsubscribe_url: str | None = None, sender: str | None = None,
                     reply_to: str | None = None) -> None:
    from vendii.modules.notify import email_log

    kind = (tags or {}).get("kind")
    mail_from, default_reply_to = sender_for(settings, kind, sender)
    reply_to = reply_to or default_reply_to
    key = settings.resend_api_key.get_secret_value()
    if key and await email_log.suppressed(to, kind):
        # This address bounced for good or reported us as spam: writing again only hurts the domain's reputation.
        await email_log.record(to, subject, kind, provider_id=None, status="suppressed")
        return
    if key:
        payload: dict[str, Any] = {"from": mail_from, "to": [to], "subject": subject, "html": html, "text": text}
        if reply_to:
            payload["reply_to"] = reply_to
        if tags:
            payload["tags"] = [{"name": k, "value": v} for k, v in tags.items()]
        if unsubscribe_url and unsubscribe_url.startswith("https://"):
            # One-click unsubscribe in the mail app itself (Gmail and Yahoo ask this of anyone who sends in bulk).
            payload["headers"] = {"List-Unsubscribe": f"<{unsubscribe_url}>",
                                  "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        headers = {"Authorization": f"Bearer {key}"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        async with httpx.AsyncClient(timeout=10) as client:
            res = await client.post(RESEND_URL, json=payload, headers=headers)
        if res.status_code >= 300:
            log.error("resend_failed", status=res.status_code, body=res.text[:300])
            await email_log.record(to, subject, kind, provider_id=None, status="failed", error=res.text[:300])
            raise ChannelUnavailable("could not send the email")
        try:
            provider_id = str(res.json().get("id") or "") or None
        except ValueError:
            provider_id = None
        await email_log.record(to, subject, kind, provider_id=provider_id, status="sent")
        return
    if settings.env not in {"dev", "test"}:
        raise ChannelUnavailable("email is not configured")

    def _smtp() -> None:  # dev: Mailpit
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = mail_from, to, subject
        if reply_to:
            msg["Reply-To"] = reply_to
        msg.set_content(text)
        msg.add_alternative(html, subtype="html")
        with smtplib.SMTP(os.environ.get("VENDII_SMTP_HOST", "localhost"), int(os.environ.get("VENDII_SMTP_PORT", "1025")),
                          timeout=10) as smtp:
            smtp.send_message(msg)

    try:
        await asyncio.to_thread(_smtp)
    except OSError as exc:
        log.warning("dev_email_not_sent", to=to, subject=subject, error=str(exc))
