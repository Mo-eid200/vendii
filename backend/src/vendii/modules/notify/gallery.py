"""The email gallery in the dashboard: every email the platform sends, in every language, with sample data.

Staff look at the real rendering (same code that sends it) and can send one to their own address to see it in a
real mail app. Nothing here writes to a user, reads user data, or changes a template.
"""

from __future__ import annotations

from typing import Any

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import NotFound, ValidationFailed
from vendii.modules.notify.copy_more import CATEGORY, SENDER
from vendii.modules.notify.previews import LANGS, builders

# Badge (from CATEGORY) -> the shelf it sits on in the gallery.
GROUPS: dict[str, str] = {
    "code": "account", "account": "account", "security": "security", "team": "team",
    "listing": "listings", "verification": "listings", "viewing": "listings", "booking": "rentals", "rental": "rentals",
    "deal": "deals", "mediation": "deals", "job": "jobs", "message": "activity", "search": "activity",
    "billing": "billing", "marketing": "marketing", "news": "marketing",
}


def _group(template: str, badge: str) -> str:
    return "staff" if template == "staff_notice" else GROUPS.get(badge, "activity")


def catalog(settings: Settings) -> list[dict[str, Any]]:
    """One row per email: its name, what kind it is, who it comes from and the languages it exists in."""
    from vendii.modules.notify.channels import sender_for

    names: dict[str, list[str]] = {}
    for lang in LANGS:
        for name in builders(lang):
            names.setdefault(name, []).append(lang)
    rows = []
    for name, langs in names.items():
        template, _, variant = name.partition(".")
        kind = "news" if template == "news" else template
        sender, reply_to = sender_for(settings, kind)
        badge, tone = CATEGORY.get(template, ("", "cobalt"))
        rows.append({"name": name, "template": template, "variant": variant or None, "group": _group(template, badge),
                     "badge": badge, "tone": tone, "sender": sender, "reply_to": reply_to, "languages": langs})
    return rows


def show(name: str, locale: str) -> dict[str, str]:
    build = builders(locale if locale in LANGS else "en").get(name) or builders("en").get(name)
    if build is None:
        raise NotFound("email not found")
    mail = build()
    return {"name": name, "locale": locale, "subject": mail.subject, "html": mail.html, "text": mail.text}


async def send_test(settings: Settings, ctx: RequestContext, name: str, locale: str) -> dict[str, str]:
    """To the staff member's own address only, marked [TEST]; it comes from the same address the real one does."""
    from vendii.core.redis import rate_limit
    from vendii.modules.notify.channels import send_email

    mail = show(name, locale)
    async with db.read_only() as conn:
        me = await db.fetch_val(conn, "SELECT email::text FROM identity.users WHERE id = :u", {"u": ctx.actor.user_id})
    if not me:
        raise ValidationFailed("your account has no email address to send the test to", code="no_email")
    await rate_limit(f"email_gallery_test:{ctx.actor.user_id}", limit=30, window_s=3600)
    template = name.partition(".")[0]
    await send_email(settings, to=me, subject=f"[TEST] {mail['subject']}", html=mail["html"], text=mail["text"],
                     tags={"kind": "template_test"}, sender=SENDER.get(template))
    return {"sent_to": me}
