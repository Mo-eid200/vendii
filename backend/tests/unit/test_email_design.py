"""The email system: every template in every language inside the branded layout, safe text, the right sender."""

from __future__ import annotations

import re
import string

import pytest

from vendii.config import Settings
from vendii.modules.notify import design
from vendii.modules.notify.channels import sender_for
from vendii.modules.notify.copy_more import CATEGORY, CHROME, SENDER
from vendii.modules.notify.templates import COPY, render, render_news, render_staff

LANGS = ("en", "sq", "it", "ar")


def _fields(template: str) -> set[str]:
    out: set[str] = set()
    for parts in COPY[template].values():
        for text in parts.values():
            out |= {f for _, f, _, _ in string.Formatter().parse(text) if f}
    return out


@pytest.mark.parametrize("template", sorted(COPY))
@pytest.mark.parametrize("lang", LANGS)
def test_every_template_renders_in_every_language(template: str, lang: str) -> None:
    params = {f: f"<i{f}>" for f in _fields(template)}
    mail = render(template, lang, params, cta_url="https://vendii.net/x?a=1&b=2",
                  unsubscribe_url="https://vendii.net/en/unsubscribe?t=abc")
    assert mail.subject and mail.text
    assert "{" not in mail.subject, f"{template}/{lang}: unfilled placeholder in the subject"
    assert "<!DOCTYPE html>" in mail.html and "{{" not in mail.html
    assert f'lang="{lang}"' in mail.html
    assert ('dir="rtl"' in mail.html) == (lang == "ar")
    for value in params.values():  # values are escaped
        assert value not in mail.html, f"{template}/{lang}: {value} not escaped"
    assert "https://vendii.net/x?a=1&amp;b=2" in mail.html  # links are escaped in attributes
    assert "unsubscribe?t=abc" in mail.html and "unsubscribe?t=abc" in mail.text
    assert template in CATEGORY, f"{template} has no badge"


def test_every_language_has_every_footer_word() -> None:
    for lang in LANGS:
        assert set(CHROME[lang]) == set(CHROME["en"]), lang


@pytest.mark.parametrize("variant", ["", "verify_email", "reset_password", "verify_business_email"])
def test_each_code_purpose_has_its_own_words_and_the_code_stays_left_to_right(variant: str) -> None:
    mail = render("otp", "ar", {"code": "482913", "variant": variant})
    assert "482913" in mail.subject and "482913" in mail.html and "482913" in mail.text
    assert re.search(r'dir="ltr"[^>]*>\s*<span class="code"', mail.html)
    subjects = {render("otp", "en", {"code": "1", "variant": v}).subject for v in
                ("", "verify_email", "reset_password", "verify_business_email")}
    assert len(subjects) == 4


def test_invite_shows_its_facts_and_status() -> None:
    mail = render("team_invite", "en", {"inviter": "Erion", "company": "Kodra", "role": "a manager", "email": "a@kodra.al"},
                  cta_url="https://vendii.net/en/join/team?t=x",
                  details=[("company", "Kodra"), ("role", "manager"), ("expires", "7 days")],
                  status=("status", "Waiting for you", "signal"))
    for text in ("Company", "Kodra", "Manager", "Link valid for", "Waiting for you", "Security notice",
                 "Button not working?", "v:roundrect"):
        assert text in mail.html, text
    assert "Role: Manager" in mail.text


def test_a_button_needs_a_real_link() -> None:
    mail = render("listing_published", "en", {"title": "Flat", "code": "AP-1", "days": 30}, cta_url="javascript:alert(1)")
    assert "javascript:" not in mail.html and "v:roundrect" not in mail.html


def test_senders_follow_the_kind_and_replies_go_back_to_them() -> None:
    s = Settings()
    assert sender_for(s, "security_alert") == (s.mail_from_security, "security@vendii.net")
    assert sender_for(s, "invoice_issued")[1] == "billing@vendii.net"
    assert sender_for(s, "team_invite")[1] == "team@vendii.net"
    assert sender_for(s, "news")[1] == "news@vendii.net"
    assert sender_for(s, "otp") == (s.mail_from, s.mail_reply_to)
    assert sender_for(s, "listing_published")[0] == s.mail_from
    assert set(SENDER.values()) <= {"security", "billing", "team", "support", "news"}


def test_announcement_markdown_is_safe() -> None:
    body = ("**Big news**: we launched cars.\n\n- Faster search\n- [See cars](https://vendii.net/en/cars)\n\n"
            "<script>alert(1)</script> [bad](javascript:alert(1))")
    mail = render_news("ar", subject="New", title="New", body=body, cta_label="Open", cta_url="https://vendii.net/ar",
                       unsubscribe_url="https://vendii.net/ar/unsubscribe?t=z")
    assert "<strong" in mail.html and "<ul" in mail.html and 'href="https://vendii.net/en/cars"' in mail.html
    assert "<script>" not in mail.html and 'href="javascript' not in mail.html
    assert 'dir="rtl"' in mail.html and "unsubscribe?t=z" in mail.html
    assert "See cars (https://vendii.net/en/cars)" in mail.text


def test_staff_notice_uses_the_layout() -> None:
    mail = render_staff("New message in support@vendii.net", ["Read it in the team inbox."],
                        cta_url="https://vendii.net/en/admin/inbox?thread=1", facts=[("From", "<x@y.z>")])
    assert "VENDII team" in mail.html and "&lt;x@y.z&gt;" in mail.html


def test_blocks_escape_everything() -> None:
    assert "<i>" not in design.paragraphs("<i>x</i>", "left")
    assert "<i>" not in design.details("H", [("<i>", "<i>")], "left")
    assert design.safe_url("http://evil.test") is None and design.safe_url("https://vendii.net")


def test_previews_cover_every_email_in_every_language(tmp_path) -> None:
    from vendii.modules.notify.previews import write

    n = write(tmp_path, logo_url="file:///logo.png")
    assert n > len(COPY) * len(LANGS)
    html = (tmp_path / "team_invite.ar.html").read_text()
    assert 'dir="rtl"' in html and "file:///logo.png" in html and (tmp_path / "index.html").is_file()


def test_gallery_lists_every_email_and_renders_each_language() -> None:
    from vendii.config import Settings
    from vendii.modules.notify import gallery

    settings = Settings.model_construct(mail_from="VENDII <no-reply@vendii.net>", mail_reply_to=None,
                                        mail_from_security="VENDII Security <security@vendii.net>",
                                        mail_from_billing="", mail_from_team="VENDII Teams <team@vendii.net>",
                                        mail_from_support="", mail_from_news="VENDII <news@vendii.net>")
    rows = {r["name"]: r for r in gallery.catalog(settings)}
    assert rows["team_invite"]["sender"] == "VENDII Teams <team@vendii.net>" and rows["team_invite"]["group"] == "team"
    assert rows["security_alert.password_changed"]["reply_to"] == "security@vendii.net"
    assert rows["invoice_issued"]["sender"] == "VENDII <no-reply@vendii.net>"  # billing@ not set: falls back
    assert rows["staff_notice"]["languages"] == ["en"] and set(rows["otp"]["languages"]) == {"en", "sq", "it", "ar"}
    ar = gallery.show("team_invite", "ar")
    assert 'dir="rtl"' in ar["html"] and ar["subject"]
    assert gallery.show("staff_notice", "ar")["locale"] == "ar"  # English-only emails still open
    from vendii.core.errors import NotFound

    with pytest.raises(NotFound):
        gallery.show("nope", "en")


def test_production_links_never_point_at_localhost() -> None:
    prod = Settings(env="prod", web_origins=["https://vendii.net"], _env_file=None)  # type: ignore[call-arg]
    assert prod.public_web_url == "https://vendii.net" and prod.public_web_url_fell_back
    assert Settings(env="prod", _env_file=None).public_web_url == "https://vendii.net"  # type: ignore[call-arg]
    assert Settings(env="prod", public_web_url="https://www.vendii.net",  # type: ignore[call-arg]
                    _env_file=None).public_web_url == "https://www.vendii.net"
    assert Settings(env="dev", _env_file=None).public_web_url == "http://localhost:3000"  # type: ignore[call-arg]


def test_team_invite_features_the_company_and_puts_the_button_first() -> None:
    from vendii.modules.notify.previews import team_invite

    html = team_invite("en").html
    assert "Kodra Real Estate" in html and "invited you to the team as a manager" in html
    assert html.index("Accept the invitation") < html.index("Sign in, or create your free VENDII account")
    assert "The AI Marketplace" in html and "Homes · Cars · Jobs" not in html
