"""Reading a CV: text out of PDF / Word / plain text, then a structured profile.

The profile comes from the AI service when it is configured (OpenQCore API, OpenAI-compatible), and
from simple rules otherwise (e-mail, phone, links, the first line as the name). The applicant always
reviews and edits it before applying, so a partial result is fine; a wrong one is corrected by them.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree

from vendii.config import Settings
from vendii.modules.ai import llm

MAX_BYTES = 6 * 1024 * 1024
MAX_CHARS = 14_000

PROFILE_KEYS = ("full_name", "email", "phone", "location", "headline", "summary", "years_experience",
                "skills", "languages", "education", "experience", "links")


def extract_text(data: bytes, mime: str) -> str:
    """Plain text of a CV. Unknown or broken files give an empty string rather than an error."""
    try:
        if mime == "application/pdf" or data[:5] == b"%PDF-":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:8])
        elif mime.endswith("wordprocessingml.document") or data[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml")
            root = ElementTree.fromstring(xml)  # noqa: S314 - a .docx the user uploaded, parsed without entities
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            paras = ["".join(t.text or "" for t in p.iter(f"{ns}t")) for p in root.iter(f"{ns}p")]
            text = "\n".join(p for p in paras if p.strip())
        else:
            text = data.decode("utf-8", errors="ignore")
    except Exception:  # any parser failure means "no text", never a 500
        return ""
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_CHARS]


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?:\+|00)?\d[\d\s().-]{7,}\d")
LINK = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in|github\.com)/[A-Za-z0-9_./-]+", re.I)


def rules_profile(text: str) -> dict[str, Any]:
    """What can be read without AI: contact details, links, a likely name."""
    out: dict[str, Any] = {}
    if m := EMAIL.search(text):
        out["email"] = m.group(0)
    if m := PHONE.search(text):
        out["phone"] = re.sub(r"[^\d+]", "", m.group(0))[:20]
    links = sorted({m.group(0) for m in LINK.finditer(text)})
    if links:
        out["links"] = links[:5]
    for line in text.splitlines()[:6]:
        line = line.strip()
        if 2 <= len(line.split()) <= 4 and not any(ch.isdigit() for ch in line) and "@" not in line and len(line) < 60:
            out["full_name"] = line.title() if line.isupper() else line
            break
    return out


SYSTEM = """You read CVs and return a JSON profile. Use only facts written in the CV; never invent.
Keys (omit what the CV does not say):
full_name (string), email (string), phone (string), location (city, country), headline (current or target role, <= 80 chars),
summary (2 sentences, in the CV's language), years_experience (integer, total professional years),
skills (array of short strings, max 20), languages (array of {"language": string, "level": string}),
education (array of {"degree": string, "school": string, "year": string}, max 5),
experience (array of {"title": string, "company": string, "from": string, "to": string}, newest first, max 6),
links (array of URLs)."""


def _clean(p: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ("full_name", "email", "phone", "location", "headline", "summary"):
        v = p.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()[:400 if k == "summary" else 120]
    try:
        if p.get("years_experience") is not None:
            out["years_experience"] = max(0, min(60, int(p["years_experience"])))
    except (TypeError, ValueError):
        pass
    if isinstance(p.get("skills"), list):
        out["skills"] = [str(s).strip()[:40] for s in p["skills"] if str(s).strip()][:20]
    if isinstance(p.get("links"), list):
        out["links"] = [str(s).strip()[:200] for s in p["links"] if str(s).strip()][:5]
    for k, fields, cap in (("languages", ("language", "level"), 8), ("education", ("degree", "school", "year"), 5),
                           ("experience", ("title", "company", "from", "to"), 6)):
        rows = p.get(k)
        if isinstance(rows, list):
            out[k] = [{f: str(r.get(f) or "").strip()[:120] for f in fields} for r in rows if isinstance(r, dict)][:cap]
    return out


async def profile_from_text(settings: Settings, text: str) -> tuple[dict[str, Any], str]:
    """(profile, source) where source is "ai" or "rules"."""
    base = rules_profile(text)
    if not text:
        return base, "rules"
    ai = await llm.chat_json(settings, SYSTEM, [{"role": "user", "content": text}], max_tokens=1200, temperature=0.1)
    if ai:
        merged = {**base, **_clean(ai)}
        return merged, "ai"
    return base, "rules"
