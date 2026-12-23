"""Every email with realistic sample data, for looking at the design without sending anything.

`vendii emails preview --out ./email-previews` writes one HTML file per email and language plus an index page.
Open the index in a browser; nothing here touches the database or Resend.
"""

from __future__ import annotations

import string
from collections.abc import Callable
from functools import partial
from html import escape
from pathlib import Path
from typing import Any

from vendii.modules.notify.copy_more import WORDS
from vendii.modules.notify.templates import COPY, RenderedEmail, render, render_news, render_staff

SITE = "https://vendii.net"
LANGS = ("en", "sq", "it", "ar")

SAMPLE: dict[str, Any] = {
    "title": "Modern 2-bedroom apartment in Blloku", "code": "AP-48213", "name": "Ana Kodra", "company": "Kodra Real Estate",
    "inviter": "Erion Hoxha", "email": "ana@kodra.al", "amount": "€145,000", "dates": "12–15 Jan 2027",
    "when": "Thu 9 Jan, 17:00", "reason": "the photos show a different property", "search": "2 bedrooms in Tirana",
    "sender": "Erion", "business": "Kodra Real Estate", "preview": "Can we move the viewing to Friday afternoon?",
    "number": "VND-2026-000142", "days": 30, "listing": "Modern 2-bedroom apartment in Blloku",
}

# (template, variant or "", extra details, link path): the versions worth looking at one by one.
SPECIAL: list[tuple[str, str, list[tuple[str, str]], str]] = [
    ("otp", "", [], ""), ("otp", "verify_email", [], ""), ("otp", "reset_password", [], ""),
    ("otp", "verify_business_email", [], ""),
    ("welcome", "", [], "/"),
    ("security_alert", "password_changed", [("when", "23 Dec 2026, 20:41 UTC")], "/account/security"),
    ("security_alert", "mfa_on", [("when", "23 Dec 2026, 20:41 UTC")], "/account/security"),
    ("security_alert", "session_reuse", [("when", "23 Dec 2026, 20:41 UTC")], "/login"),
    ("team_joined", "", [("member", "Ana Kodra"), ("role", "manager"), ("work_email", "ana@kodra.al")],
     "/account/business/team"),
    ("listing_closed", "", [("listing", "Modern 2-bedroom apartment in Blloku"), ("code", "AP-48213")], "/account/listings"),
    ("listing_closed", "rented", [("listing", "Modern 2-bedroom apartment in Blloku"), ("code", "AP-48213")],
     "/account/listings"),
    ("job_application", "", [("applicant", "Ana Kodra"), ("job", "Senior Sales Agent"), ("match", "87%")],
     "/account/listings/0193f2c1-7a4e-7d21-9c55-1e0b8a6f3d42/applicants"),
    ("job_update", "interview", [], "/account/applications"),
    ("job_update", "hired", [], "/account/applications"),
]


def _fields(template: str) -> set[str]:
    out: set[str] = set()
    for parts in COPY[template].values():
        for text in parts.values():
            out |= {f for _, f, _, _ in string.Formatter().parse(text) if f}
    return out


def _params(template: str, variant: str) -> dict[str, Any]:
    p = {f: SAMPLE.get(f, f.replace("_", " ")) for f in _fields(template)}
    if template == "otp":
        p["code"] = "482913"
    if template == "job_application":
        p["title"] = "Senior Sales Agent"
    if template == "listing_closed":
        p["days"] = 15
    if variant:
        p["variant"] = variant
    return p


def team_invite(lang: str) -> RenderedEmail:
    from vendii.modules.identity.business import INVITE_TTL, ROLE_WORDS

    words = {**WORDS["en"], **WORDS.get(lang, {})}
    return render("team_invite", lang, {"inviter": "Erion Hoxha", "company": "Kodra Real Estate",
                                        "role": ROLE_WORDS.get(lang, ROLE_WORDS["en"])["manager"], "email": "ana@kodra.al"},
                  cta_url=f"{SITE}/{lang}/join/team?t=7f3a9c2e", status=("status", words["pending"], "signal"),
                  details=[("company", "Kodra Real Estate"), ("invited_by", "Erion Hoxha"), ("role", "manager"),
                           ("work_email", "ana@kodra.al"), ("expires", words["days"].format(n=INVITE_TTL.days))])


NEWS = {
    "en": ("Cars are here: buy and sell on VENDII", "Cars are live on VENDII",
           "From today you can buy and sell cars on VENDII, with the same AI agent that answers buyers for you.\n\n"
           "- **Search by make, year and price**, across the whole country\n- Post a car in two minutes from your phone\n"
           "- Let your agent negotiate inside the lowest price you set\n\n[Read how it works](https://vendii.net/en)",
           "Browse cars"),
    "ar": ("السيارات وصلت: بِع واشترِ على VENDII", "قسم السيارات متاح الآن على VENDII",
           "من اليوم يمكنك بيع وشراء السيارات على VENDII، مع نفس الوكيل الذكي الذي يرد على المشترين نيابة عنك.\n\n"
           "- **ابحث حسب الماركة والسنة والسعر** في كل البلد\n- انشر سيارتك في دقيقتين من هاتفك\n"
           "- اترك وكيلك يفاوض ضمن أقل سعر تحدده\n\n[اقرأ كيف يعمل](https://vendii.net/ar)", "تصفّح السيارات"),
}


def builders(lang: str) -> dict[str, Callable[[], RenderedEmail]]:
    """Every email worth looking at, by name ("template" or "template.variant"), for one language, in a stable order.
    Each value renders on call, so listing the names costs nothing."""
    out: dict[str, Callable[[], RenderedEmail]] = {"team_invite": lambda: team_invite(lang)}
    special = {t for t, *_ in SPECIAL}
    for template, variant, details, path in SPECIAL:
        name = f"{template}.{variant}" if variant else template
        out[name] = partial(_special, lang, template, variant, details, path)
    for template in sorted(COPY):
        if template in special or template == "team_invite":
            continue
        out[template] = partial(_plain, lang, template)
    out["news"] = partial(_news, lang)
    if lang == "en":
        out["staff_notice"] = _staff
    return out


def _special(lang: str, template: str, variant: str, details: list[tuple[str, str]], path: str) -> RenderedEmail:
    url = f"{SITE}/{lang}{path}" if path else None
    return render(template, lang, _params(template, variant), cta_url=url, details=details,
                  name="Ana" if template == "welcome" else None,
                  unsubscribe_url=f"{SITE}/{lang}/unsubscribe?t=preview"
                  if template in {"team_joined", "listing_closed", "job_application", "job_update"} else None)


def _plain(lang: str, template: str) -> RenderedEmail:
    return render(template, lang, _params(template, ""), cta_url=f"{SITE}/{lang}/account",
                  unsubscribe_url=f"{SITE}/{lang}/unsubscribe?t=preview")


def _news(lang: str) -> RenderedEmail:
    subject, title, body, cta = NEWS.get(lang, NEWS["en"])
    return render_news(lang, subject=subject, title=title, body=body, cta_label=cta,
                       cta_url=f"{SITE}/{lang}/cars", unsubscribe_url=f"{SITE}/{lang}/unsubscribe?t=p")


def _staff() -> RenderedEmail:
    return render_staff("New message in support@vendii.net", ["Read and answer it in the team inbox."],
                        cta_label="Open it in the dashboard", cta_url=f"{SITE}/en/admin/inbox",
                        facts=[("From", "client@example.com"), ("Subject", "Question about AP-48213")])


def all_previews() -> list[tuple[str, str, RenderedEmail]]:
    """(name, language, email) for every template and language, special versions included."""
    return [(name, lang, build()) for lang in LANGS for name, build in builders(lang).items()]


def write(out_dir: Path, *, logo_url: str | None = None) -> int:
    """Write the previews and an index page. logo_url swaps the logo (e.g. a local file before the site is live)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    items = all_previews()
    for name, lang, mail in items:
        html = mail.html
        if logo_url:
            html = html.replace(f"{_site_logo()}", logo_url)
        file = f"{name}.{lang}.html"
        (out_dir / file).write_text(html, encoding="utf-8")
        (out_dir / f"{name}.{lang}.txt").write_text(f"Subject: {mail.subject}\n\n{mail.text}\n", encoding="utf-8")
        rows.append(f'<tr><td>{escape(name)}</td><td>{lang}</td><td><a href="{file}">{escape(mail.subject)}</a></td></tr>')
    (out_dir / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>VENDII emails</title><style>body{font:14px system-ui;margin:24px}"
        "td{padding:4px 10px;border-bottom:1px solid #ddd}</style><h1>VENDII emails</h1><table>"
        + "".join(rows) + "</table>", encoding="utf-8")
    return len(items)


def _site_logo() -> str:
    from vendii.config import get_settings

    s = get_settings()
    return s.mail_logo_url or f"{s.public_web_url.rstrip('/')}/email/vendii-logo.png"
