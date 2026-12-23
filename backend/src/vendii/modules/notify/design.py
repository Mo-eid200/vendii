"""The VENDII email design: one branded layout and the blocks every email is built from.

Ported from OpenQCore's email system (the same structure: a dark shell, the logo and a brand accent at the top, a
badge, a title, a details card, a bulletproof button that also draws in Outlook, a "can't click?" link box, a
security note, and a legal footer), in VENDII's colours and with right-to-left layout for Arabic.

Every block escapes what it is given. The only HTML that goes in unescaped is what the blocks themselves build, and
the tiny markdown of announcements (markdown()), which escapes first and adds a few tags after.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from functools import lru_cache
from html import escape
from pathlib import Path

LAYOUT = Path(__file__).parent / "emails" / "layout.html"

# VENDII's dark "graphite" theme (the site default), so an email looks like the site it came from.
INK, INK_SOFT, INK_FAINT = "#eceef1", "#afb4bd", "#7b818c"
SURFACE, LINE = "#1e2126", "#2d3138"
BRAND, BRAND_TEXT = "#2747d6", "#ffffff"

# name -> (text colour, background, border)
TONES: dict[str, tuple[str, str, str]] = {
    "cobalt": ("#8aa0ff", "#1c2340", "#2e3a6b"),
    "trust": ("#45c49b", "#13291f", "#1f4a39"),
    "signal": ("#f5c518", "#2b2610", "#4a4218"),
    "danger": ("#ff7d71", "#33191b", "#5a2a2d"),
    "violet": ("#c4b5ff", "#241d3d", "#3d3266"),
    "teal": ("#6ee7d6", "#11292a", "#1d4a4a"),
    "neutral": ("#afb4bd", "#1e2126", "#2d3138"),
}


@lru_cache
def _layout() -> str:
    return LAYOUT.read_text(encoding="utf-8")


def e(text: object) -> str:
    return escape(str(text), quote=True)


def safe_url(url: str | None) -> str | None:
    """Only real web links (and the local dev site) go into an email."""
    if url and url.startswith(("https://", "http://localhost", "mailto:")):
        return url
    return None


# --- blocks ---------------------------------------------------------------------------------------------------------

def badge(text: str, tone: str = "cobalt") -> str:
    fg, bg, border = TONES.get(tone, TONES["cobalt"])
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 16px 0;"><tr>'
            f'<td bgcolor="{bg}" style="background:{bg};border:1px solid {border};border-radius:7px;padding:4px 11px;">'
            f'<span style="color:{fg};font-size:11px;font-weight:700;letter-spacing:0.1em;text-transform:uppercase;">'
            f'{e(text)}</span></td></tr></table>')


def title(text: str, align: str) -> str:
    return (f'<h1 class="title" style="margin:0 0 6px 0;color:{INK};font-size:24px;font-weight:700;letter-spacing:-0.4px;'
            f'line-height:1.3;text-align:{align};">{e(text)}</h1>')


def subtitle(text: str, align: str, tone: str = "cobalt") -> str:
    return (f'<p style="margin:0 0 20px 0;color:{TONES.get(tone, TONES["cobalt"])[0]};font-size:14px;font-weight:600;'
            f'line-height:1.5;text-align:{align};">{e(text)}</p>')


def paragraphs(text: str, align: str) -> str:
    parts = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    return "".join(f'<p style="margin:0 0 16px 0;color:{INK_SOFT};font-size:15px;line-height:1.75;text-align:{align};">'
                   f'{e(p).replace(chr(10), "<br>")}</p>' for p in parts)


def greeting(name: str | None, hello: str, align: str) -> str:
    if not name:
        return ""
    return (f'<p style="margin:0 0 14px 0;color:{INK};font-size:15px;font-weight:600;line-height:1.6;text-align:{align};">'
            f'{e(hello.format(name=name))}</p>')


def hero_card(name: str, caption: str) -> str:
    """A featured name in a card (the company that invites you): a brand-gradient monogram, the name, one line."""
    initial = next((ch for ch in name.strip() if ch.isalnum()), "V").upper()
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:0 0 22px 0;">'
            f'<tr><td align="center" bgcolor="{SURFACE}" style="text-align:center;background:{SURFACE};border:1px solid {LINE};'
            f'border-radius:18px;padding:26px 20px 22px 20px;">'
            f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="margin:0 auto 14px auto;"><tr>'
            f'<td width="64" height="64" align="center" valign="middle" bgcolor="{BRAND}" style="width:64px;height:64px;'
            f'border-radius:20px;background:{BRAND};background-image:linear-gradient(135deg,#22b8f5 0%,#4f5bf2 35%,#a33cf0 65%,'
            f'#f0458f 100%);text-align:center;color:#ffffff;font-size:28px;font-weight:800;line-height:64px;'
            f'font-family:-apple-system,\'Segoe UI\',Roboto,Arial,sans-serif;">{e(initial)}</td></tr></table>'
            f'<p style="margin:0 0 4px 0;color:{INK};font-size:20px;font-weight:700;letter-spacing:-0.3px;line-height:1.3;'
            f'text-align:center;">{e(name)}</p>'
            f'<p style="margin:0;color:{INK_SOFT};font-size:14px;line-height:1.6;text-align:center;">{e(caption)}</p>'
            f'</td></tr></table>')


def code_box(code: str) -> str:
    """A sign-in or verification code: big, spaced, left-to-right even in Arabic, easy to copy."""
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:6px 0 22px 0;">'
            f'<tr><td align="center" bgcolor="{SURFACE}" dir="ltr" style="text-align:center;background:{SURFACE};border:1px solid {LINE};'
            f'border-radius:16px;padding:22px 12px;">'
            f'<span class="code" style="color:{INK};font:700 36px/1.2 ui-monospace,Menlo,Consolas,\'Courier New\',monospace;'
            f'letter-spacing:12px;">{e(code)}</span></td></tr></table>')


def details(heading: str, rows: list[tuple[str, str]], align: str, *, status: tuple[str, str, str] | None = None) -> str:
    """A card of facts ("Company: Acme"). status = (label, text, tone) adds a coloured pill as the last row."""
    if not rows and not status:
        return ""
    other = "left" if align == "right" else "right"
    trs = []
    items: list[tuple[str, str]] = list(rows)
    for i, (label, value) in enumerate(items):
        last = i == len(items) - 1 and not status
        border = "" if last else f"border-bottom:1px solid {LINE};"
        trs.append(f'<tr><td style="padding:8px 0;{border}color:{INK_FAINT};font-size:12px;text-align:{align};">{e(label)}</td>'
                   f'<td style="padding:8px 0;{border}color:{INK};font-size:13px;font-weight:600;text-align:{other};">'
                   f'{e(value)}</td></tr>')
    if status:
        label, text, tone = status
        fg, bg, border = TONES.get(tone, TONES["signal"])
        trs.append(f'<tr><td style="padding:8px 0;color:{INK_FAINT};font-size:12px;text-align:{align};">{e(label)}</td>'
                   f'<td style="padding:8px 0;text-align:{other};"><span style="display:inline-block;background:{bg};'
                   f'border:1px solid {border};border-radius:6px;padding:2px 9px;color:{fg};font-size:11px;font-weight:700;'
                   f'letter-spacing:0.03em;">&#9679; {e(text)}</span></td></tr>')
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:4px 0 24px 0;">'
            f'<tr><td bgcolor="{SURFACE}" style="background:{SURFACE};border:1px solid {LINE};border-radius:14px;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;">'
            f'<tr><td style="padding:16px 20px 6px 20px;text-align:{align};"><span style="color:{INK_FAINT};font-size:11px;'
            f'font-weight:700;letter-spacing:0.12em;text-transform:uppercase;">{e(heading)}</span></td></tr>'
            f'<tr><td style="padding:2px 20px 14px 20px;"><table role="presentation" width="100%" cellpadding="0" '
            f'cellspacing="0" border="0" style="width:100%;">{"".join(trs)}</table></td></tr></table></td></tr></table>')


def steps(heading: str, items: list[str], align: str) -> str:
    """A short numbered list in a card, each number at the start of its line in the reading direction."""
    if not items:
        return ""
    pad = "padding-left:12px;" if align == "left" else "padding-right:12px;"
    trs = "".join(
        f'<tr><td width="26" valign="top" style="width:26px;padding:7px 0;text-align:{align};"><span style="display:inline-block;'
        f'width:22px;height:22px;line-height:22px;border-radius:11px;background:#1c2340;color:#8aa0ff;font-size:12px;'
        f'font-weight:700;text-align:center;">{i}</span></td><td valign="top" style="padding:8px 0;{pad}color:{INK};'
        f'font-size:14px;line-height:1.5;text-align:{align};">{e(text)}</td></tr>'
        for i, text in enumerate(items, 1))
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:4px 0 24px 0;">'
            f'<tr><td bgcolor="{SURFACE}" style="background:{SURFACE};border:1px solid {LINE};border-radius:14px;padding:16px 20px 12px 20px;">'
            f'<p style="margin:0 0 6px 0;color:{INK_FAINT};font-size:11px;font-weight:700;letter-spacing:0.12em;'
            f'text-transform:uppercase;text-align:{align};">{e(heading)}</p>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;">{trs}</table>'
            f'</td></tr></table>')


def button(label: str, url: str) -> str:
    """A button that also draws in Outlook for Windows (VML), centred, in the brand colour."""
    u, lbl = e(url), e(label)
    width = max(200, min(360, 22 + len(label) * 10))
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="width:100%;margin:8px 0 26px 0;">'
            f'<tr><td align="center" style="text-align:center;">'
            f'<!--[if mso]><v:roundrect xmlns:v="urn:schemas-microsoft-com:vml" xmlns:w="urn:schemas-microsoft-com:office:word" '
            f'href="{u}" style="height:50px;v-text-anchor:middle;width:{width}px;" arcsize="24%" fillcolor="{BRAND}" stroke="f">'
            f'<w:anchorlock/><center style="color:{BRAND_TEXT};font-family:Arial,sans-serif;font-size:15px;font-weight:bold;">'
            f'{lbl}</center></v:roundrect><![endif]-->'
            f'<!--[if !mso]><!--><a href="{u}" class="btn" target="_blank" style="display:inline-block;background:{BRAND};'
            f'color:{BRAND_TEXT};padding:15px 40px;border-radius:12px;text-decoration:none;white-space:nowrap;font-size:15px;font-weight:700;'
            f'letter-spacing:-0.1px;font-family:-apple-system,\'Segoe UI\',Roboto,\'Noto Sans Arabic\',Arial,sans-serif;">'
            f'{lbl}</a><!--<![endif]--></td></tr></table>')


def link_box(line1: str, line2: str, url: str, align: str) -> str:
    """For mail apps that hide buttons: the same link, written out to copy."""
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:0 0 18px 0;">'
            f'<tr><td bgcolor="#181a1f" style="background:#181a1f;border:1px solid {LINE};border-radius:12px;padding:14px 16px;'
            f'text-align:{align};"><p style="margin:0 0 3px 0;color:{INK_SOFT};font-size:12px;font-weight:600;">{e(line1)}</p>'
            f'<p style="margin:0 0 8px 0;color:{INK_FAINT};font-size:12px;">{e(line2)}</p>'
            f'<a href="{e(url)}" target="_blank" dir="ltr" style="color:#8aa0ff;font-size:12px;font-family:ui-monospace,Menlo,'
            f'Consolas,\'Courier New\',monospace;word-break:break-all;text-decoration:none;">{e(url)}</a></td></tr></table>')


def notice(heading: str, text: str, align: str, tone: str = "neutral") -> str:
    fg = TONES.get(tone, TONES["neutral"])[0]
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:0 0 18px 0;">'
            f'<tr><td bgcolor="#181a1f" style="background:#181a1f;border:1px solid {LINE};border-radius:12px;padding:14px 18px;'
            f'text-align:{align};"><p style="margin:0 0 3px 0;color:{fg};font-size:12px;font-weight:700;">&#128737;&nbsp; '
            f'{e(heading)}</p><p style="margin:0;color:{INK_FAINT};font-size:12px;line-height:1.65;">{e(text)}</p>'
            f'</td></tr></table>')


def small(text: str, align: str) -> str:
    return (f'<p style="margin:0;color:{INK_FAINT};font-size:12px;line-height:1.7;text-align:{align};">{e(text)}</p>')


def divider() -> str:
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;margin:0 0 18px 0;">'
            f'<tr><td style="border-top:1px solid {LINE};font-size:1px;line-height:1px;">&nbsp;</td></tr></table>')


def section(inner: str) -> str:
    return f'<tr><td class="body-pad" style="padding:38px 38px 32px 38px;">{inner}</td></tr>'


# --- announcements: a very small markdown ----------------------------------------------------------------------------

_LINK = re.compile(r"\[([^\]\n]{1,120})\]\((https://[^\s)]{1,500})\)")
_BOLD = re.compile(r"\*\*([^*\n]{1,200})\*\*")


def _inline(text: str) -> str:
    out = e(text)
    out = _BOLD.sub(lambda m: f'<strong style="color:{INK};font-weight:700;">{m.group(1)}</strong>', out)
    # the URL was escaped with the rest; quotes cannot appear in it, so it is safe inside href="..."
    return _LINK.sub(lambda m: f'<a href="{m.group(2)}" target="_blank" style="color:#8aa0ff;text-decoration:underline;">'
                               f'{m.group(1)}</a>', out)


def markdown(text: str, align: str) -> str:
    """Paragraphs, line breaks, **bold**, [links](https://...) and "- " bullet lists. Nothing else, so an
    announcement can't break the layout or carry anything but text and links."""
    html = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = [ln.rstrip() for ln in block.strip().split("\n") if ln.strip()]
        if not lines:
            continue
        if all(ln.lstrip().startswith(("- ", "• ")) for ln in lines):
            items = "".join(f'<li style="margin:0 0 6px 0;">{_inline(ln.lstrip()[2:].strip())}</li>' for ln in lines)
            html.append(f'<ul style="margin:0 0 16px 0;padding-inline-start:20px;color:{INK_SOFT};font-size:15px;'
                        f'line-height:1.7;text-align:{align};">{items}</ul>')
        else:
            html.append(f'<p style="margin:0 0 16px 0;color:{INK_SOFT};font-size:15px;line-height:1.75;text-align:{align};">'
                        f'{"<br>".join(_inline(ln) for ln in lines)}</p>')
    return "".join(html)


# --- the whole email ------------------------------------------------------------------------------------------------

def page(*, lang: str, direction: str, title_text: str, preheader: str, content: str, chrome: dict[str, str],
         home_url: str, logo_url: str, prefs_line: str = "") -> str:
    """Put the content inside the branded layout. chrome holds the footer's words in the reader's language."""
    web = home_url.rstrip("/")
    values = {
        "LANG": e(lang), "DIR": direction, "ALIGN": "right" if direction == "rtl" else "left",
        "TITLE": e(title_text), "PREHEADER": e(preheader), "HOME_URL": e(f"{web}/{lang}"), "LOGO_URL": e(logo_url),
        "TAGLINE": e(chrome["tagline"]), "FOOTER_TAGLINE": e(chrome["footer_tagline"]),
        "FOOTER_CONTEXT": e(chrome["context"]), "PREFS_LINE": prefs_line,
        "PRIVACY_URL": e(f"{web}/{lang}/legal/privacy"), "PRIVACY": e(chrome["privacy"]),
        "TERMS_URL": e(f"{web}/{lang}/legal/terms"), "TERMS": e(chrome["terms"]),
        "HELP_URL": e(chrome["help_url"]), "HELP": e(chrome["help"]),
        "POWERED": e(chrome["powered"]), "ADDRESS": e(chrome["address"]), "RIGHTS": e(chrome["rights"]),
        "YEAR": str(datetime.now(UTC).year),
    }
    html = _layout()
    for key, value in values.items():
        html = html.replace("{{" + key + "}}", value)
    # Last, so text in the content that happens to look like a placeholder is left as it is.
    return html.replace("{{CONTENT}}", content)
