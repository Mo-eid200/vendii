"""Which stage changes are news to an applicant, and the email that tells them, in every language."""

from __future__ import annotations

import pytest

from vendii.modules.jobs.news import NEWS, is_news
from vendii.modules.notify.prefs import OPTIONAL
from vendii.modules.notify.templates import COPY, render


@pytest.mark.parametrize(("status", "told", "news"), [
    ("shortlisted", "applied", True), ("interview", "shortlisted", True), ("hired", "interview", True),
    ("rejected", "offer", True), ("shortlisted", "rejected", True),
    ("shortlisted", "interview", False), ("applied", "shortlisted", False), ("withdrawn", "interview", False),
    ("interview", "interview", False), ("rejected", "rejected", False),
])
def test_forward_moves_and_rejections_are_news(status: str, told: str, news: bool) -> None:
    assert is_news(status, told) is news


def test_the_email_has_a_version_per_stage_in_every_language() -> None:
    copy = COPY["job_update"]
    assert set(copy) == {"en", "sq", "it", "ar"}
    for lang, parts in copy.items():
        assert set(parts) == set(copy["en"]), lang
        for stage in NEWS:
            for part in ("subject", "title", "body"):
                assert f"{part}.{stage}" in parts, (lang, stage, part)
    assert "job_update" in OPTIONAL


def test_render_picks_the_stage_version_and_falls_back_to_the_plain_copy() -> None:
    p = {"title": "Head chef", "company": "Arta Hotel"}
    mail = render("job_update", "en", {**p, "variant": "interview"}, cta_url="https://vendii.test/en/account/applications")
    assert mail.subject == "Interview invitation: Head chef"
    assert "Arta Hotel wants to interview you for “Head chef”" in mail.html and "See my applications" in mail.html
    plain = render("job_update", "en", p)
    assert plain.subject == "Update on your application: Head chef"
    ar = render("job_update", "ar", {**p, "variant": "hired"})
    assert ar.subject == "تهانينا: Head chef" and 'dir="rtl"' in ar.html
    # A copy override from the dashboard can change one stage's version.
    custom = render("job_update", "en", {**p, "variant": "offer"}, overrides={"subject.offer": "Offer for {title}"})
    assert custom.subject == "Offer for Head chef"


def test_other_templates_ignore_a_variant() -> None:
    a = render("listing_expired", "en", {"title": "Flat"})
    b = render("listing_expired", "en", {"title": "Flat", "variant": "nope"})
    assert a.subject == b.subject
