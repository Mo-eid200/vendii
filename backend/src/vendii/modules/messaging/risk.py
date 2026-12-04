"""Message risk flags: cheap, explainable heuristics that run on every message before it is stored.

Flags never block a message on their own; they (a) show the recipient a safety tip, and
(b) become trust.signals that feed the account risk score. Patterns cover English, Albanian
and Italian, the launch market's three most common languages in classifieds chats.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

OFF_PLATFORM_PAYMENT = re.compile(
    r"\b(western\s*union|moneygram|ria\s*money|paysafe|gift\s*cards?|crypto|bitcoin|usdt|binance|"
    r"bank\s*transfer|wire\s*transfer|iban|swift|"
    r"transfert[eë]\s*bankar\w*|dergo\s*(?:para|lek[eë]|euro)|paguaj\s*para|kapar|paradh[eë]nie|"
    r"bonifico|ricarica\s*postepay|anticipo|caparra)\b",
    re.IGNORECASE,
)
MOVE_OFF_PLATFORM = re.compile(
    r"\b(whats\s*app|viber|telegram|signal\s*app|wechat|na\s*shkruaj\s*n[eë]|scrivimi\s*su|"
    r"text\s*me\s*(?:on|at)|email\s*me\s*at)\b",
    re.IGNORECASE,
)
SHIPPING_SCAM = re.compile(
    r"\b(courier|dhl\s*agent|shipping\s*agent|i\s*am\s*(?:abroad|overseas|offshore)|"
    r"jam\s*jasht[eë]|sono\s*all'?estero|send\s*(?:the\s*)?keys?\s*by\s*post)\b",
    re.IGNORECASE,
)
URL = re.compile(r"\b((?:https?://|www\.)[^\s<>\"']+)", re.IGNORECASE)
PHONE = re.compile(r"(?:\+|00)?\d[\d\s().-]{7,}\d")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "shorturl.at", "t.ly"}
TRUSTED_HOSTS = {"vendii.com", "www.vendii.com", "vendii.al"}


def _norm(text: str) -> str:
    # Fold look-alike characters (fullwidth digits, accents) that scammers use to dodge filters.
    return unicodedata.normalize("NFKC", text)


def flags_for(body: str | None) -> list[str]:
    if not body:
        return []
    text = _norm(body)
    out: list[str] = []
    if OFF_PLATFORM_PAYMENT.search(text):
        out.append("off_platform_payment")
    if MOVE_OFF_PLATFORM.search(text):
        out.append("move_off_platform")
    if SHIPPING_SCAM.search(text):
        out.append("shipping_scam_pattern")
    for raw in URL.findall(text):
        host = urlsplit(raw if "://" in raw else f"http://{raw}").hostname or ""
        if host in TRUSTED_HOSTS:
            continue
        if host in SHORTENERS:
            out.append("shortened_link")
        elif re.search(r"(vendii|vendi1|vendll|v3ndii)", host) and host not in TRUSTED_HOSTS:
            out.append("phishing_link")
        elif host.startswith("xn--") or ".xn--" in host:
            out.append("phishing_link")
        else:
            out.append("external_link")
    if PHONE.search(text) and sum(c.isdigit() for c in text) >= 8:
        out.append("contact_shared")
    elif EMAIL.search(text):
        out.append("contact_shared")
    return sorted(set(out))


def redact_contacts(body: str) -> str:
    """For listings whose owner hides phone numbers: mask numbers and emails in early messages."""
    body = EMAIL.sub("[email hidden]", body)
    return PHONE.sub(lambda m: "[phone hidden]" if sum(c.isdigit() for c in m.group()) >= 8 else m.group(), body)
