"""Transactional email templates: one HTML layout, short localized copy, RTL for Arabic.

Kept in code (not a template engine) because there are few of them and every string is escaped.
Copy can be overridden per language from the dashboard: namespace "emails", key "<template>.<part>".
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Any

RTL = {"ar"}

COPY: dict[str, dict[str, dict[str, str]]] = {
    "otp": {
        "en": {"subject": "Your VENDII code: {code}", "title": "Your sign-in code",
               "body": "Enter this code to continue. It expires in 5 minutes.", "foot": "If you did not ask for it, ignore this email."},
        "sq": {"subject": "Kodi juaj VENDII: {code}", "title": "Kodi juaj i hyrjes",
               "body": "Shkruani këtë kod për të vazhduar. Skadon pas 5 minutash.", "foot": "Nëse nuk e kërkuat, injorojeni këtë email."},
        "it": {"subject": "Il tuo codice VENDII: {code}", "title": "Il tuo codice di accesso",
               "body": "Inserisci questo codice per continuare. Scade tra 5 minuti.", "foot": "Se non l'hai richiesto, ignora questa email."},
        "ar": {"subject": "رمز VENDII الخاص بك: {code}", "title": "رمز الدخول",
               "body": "أدخل هذا الرمز للمتابعة. ينتهي خلال 5 دقائق.", "foot": "إن لم تطلبه، تجاهل هذه الرسالة."},
    },
    "listing_approved": {
        "en": {"subject": "Your listing is live", "title": "“{title}” is live",
               "body": "Buyers can now find it in search. Share it to get your first messages faster.", "cta": "View listing"},
        "sq": {"subject": "Njoftimi juaj është publik", "title": "“{title}” është publik",
               "body": "Blerësit tani mund ta gjejnë. Ndajeni për mesazhet e para më shpejt.", "cta": "Shiko njoftimin"},
        "ar": {"subject": "إعلانك منشور", "title": "«{title}» منشور الآن",
               "body": "يستطيع المشترون الآن العثور عليه. شاركه لتصلك أول الرسائل أسرع.", "cta": "عرض الإعلان"},
    },
    "listing_rejected": {
        "en": {"subject": "Your listing needs changes", "title": "“{title}” was not published",
               "body": "Reason: {reason}. Edit the listing and publish it again.", "cta": "Edit listing"},
        "sq": {"subject": "Njoftimi juaj ka nevojë për ndryshime", "title": "“{title}” nuk u publikua",
               "body": "Arsyeja: {reason}. Ndryshojeni dhe publikojeni përsëri.", "cta": "Ndrysho njoftimin"},
        "ar": {"subject": "إعلانك يحتاج تعديلات", "title": "لم يُنشر «{title}»",
               "body": "السبب: {reason}. عدّل الإعلان وانشره مرة أخرى.", "cta": "تعديل الإعلان"},
    },
    "new_message": {
        "en": {"subject": "New message about “{title}”", "title": "{sender} sent you a message",
               "body": "Reply quickly — fast responders get the “Responds fast” badge.", "cta": "Open conversation"},
        "sq": {"subject": "Mesazh i ri për “{title}”", "title": "{sender} ju dërgoi një mesazh",
               "body": "Përgjigjuni shpejt — kush përgjigjet shpejt merr shenjën “Përgjigjet shpejt”.", "cta": "Hap bisedën"},
        "ar": {"subject": "رسالة جديدة بخصوص «{title}»", "title": "أرسل لك {sender} رسالة",
               "body": "ردّ بسرعة — أصحاب الردود السريعة يحصلون على شارة «يرد بسرعة».", "cta": "فتح المحادثة"},
    },
    "saved_search_match": {
        "en": {"subject": "New match: {title}", "title": "A new listing matches “{search}”", "body": "{title}", "cta": "See it"},
        "sq": {"subject": "Përputhje e re: {title}", "title": "Një njoftim i ri përputhet me “{search}”", "body": "{title}", "cta": "Shikoje"},
        "ar": {"subject": "نتيجة جديدة: {title}", "title": "إعلان جديد يطابق «{search}»", "body": "{title}", "cta": "عرضه"},
    },
}


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html: str
    text: str


def _fmt(text: str, params: dict[str, Any]) -> str:
    safe = {k: str(v) for k, v in params.items()}
    try:
        return text.format(**safe)
    except (KeyError, IndexError):
        return text


def render(template: str, locale: str, params: dict[str, Any], *, cta_url: str | None = None,
           overrides: dict[str, str] | None = None) -> RenderedEmail:
    lang = locale if locale in COPY[template] else "en"
    copy = {**COPY[template]["en"], **COPY[template][lang], **(overrides or {})}
    subject = _fmt(copy["subject"], params)
    title = _fmt(copy["title"], params)
    body = _fmt(copy.get("body", ""), params)
    foot = _fmt(copy.get("foot", ""), params)
    code = params.get("code") if template == "otp" else None
    direction = "rtl" if lang in RTL else "ltr"
    align = "right" if direction == "rtl" else "left"
    button = ""
    if cta_url and copy.get("cta") and cta_url.startswith(("https://", "http://localhost")):
        button = (f'<p style="margin:28px 0 0"><a href="{escape(cta_url, quote=True)}" style="display:inline-block;'
                  f'background:#2747D6;color:#fff;text-decoration:none;font-weight:600;padding:12px 22px;border-radius:10px">'
                  f'{escape(copy["cta"])}</a></p>')
    code_block = (f'<p style="font:700 34px/1.2 ui-monospace,Menlo,monospace;letter-spacing:8px;margin:24px 0;'
                  f'color:#182033;direction:ltr;text-align:{align}">{escape(str(code))}</p>') if code else ""
    html = f"""<!doctype html><html lang="{lang}" dir="{direction}"><body style="margin:0;background:#F3F5F8;padding:32px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fff;border-radius:16px;
 font-family:-apple-system,Segoe UI,Roboto,'Noto Sans Arabic',Arial,sans-serif;color:#182033;text-align:{align}">
<tr><td style="padding:28px 32px 0;font-weight:800;font-size:20px">VENDII</td></tr>
<tr><td style="padding:20px 32px 32px">
<h1 style="font-size:22px;line-height:1.3;margin:0 0 12px">{escape(title)}</h1>
<p style="font-size:16px;line-height:1.6;margin:0;color:#46506A">{escape(body)}</p>
{code_block}{button}
{f'<p style="font-size:13px;color:#8A93A8;margin:28px 0 0">{escape(foot)}</p>' if foot else ''}
</td></tr></table></td></tr></table></body></html>"""
    text = "\n\n".join(x for x in (title, body, str(code) if code else "", cta_url or "", foot) if x)
    return RenderedEmail(subject=subject, html=html, text=text)
