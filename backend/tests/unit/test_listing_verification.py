"""Verified listings: when a row gives the badge, the search filter, the card field and the email copy."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from vendii.modules.listing.verification import is_live, public
from vendii.modules.notify.templates import COPY, render
from vendii.modules.search.indexer import UPSERT_VANILLA
from vendii.modules.search.query import SearchQuery, build

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)


def _row(status: str, expires: datetime | None) -> dict:
    return {"id": "v", "method": "documents", "status": status, "note": None, "reason": None, "decided_at": NOW,
            "expires_at": expires, "expired_reason": None, "created_at": NOW, "document_asset_ids": ["a", "b"]}


def test_is_live() -> None:
    assert is_live(_row("verified", NOW + timedelta(days=1)), NOW)
    assert not is_live(_row("verified", NOW - timedelta(seconds=1)), NOW)
    assert not is_live(_row("verified", None), NOW)
    assert not is_live(_row("pending", NOW + timedelta(days=1)), NOW)
    assert not is_live(None, NOW)


def test_public_hides_the_files() -> None:
    out = public(_row("pending", None))
    assert out is not None and out["documents"] == 2 and "document_asset_ids" not in out
    assert public(None) is None


def test_search_filter_only_when_asked() -> None:
    on = build(SearchQuery(country="AL", verified=True), {})
    off = build(SearchQuery(country="AL"), {})
    assert "listing.verifications" in on.sql and "listing.verifications" in on.count_sql
    assert "lv.expires_at > now()" in on.sql
    assert "listing.verifications" not in off.sql


def test_card_carries_verified() -> None:
    assert "'verified', (SELECT true FROM listing.verifications lv" in UPSERT_VANILLA


def test_emails_in_every_language() -> None:
    for key in ("listing_verified", "listing_verification_rejected", "listing_verification_expired"):
        assert set(COPY[key]) == {"en", "sq", "ar", "it"}
        for lang in ("en", "sq", "ar", "it"):
            mail = render(key, lang, {"title": "Flat", "code": "RE1", "reason": "Blurry deed"},
                          cta_url="https://vendii.al/account/listings/x/verify")
            assert "Flat" in mail.subject + mail.html and "{" not in mail.subject
    assert "Blurry deed" in render("listing_verification_rejected", "en", {"title": "Flat", "reason": "Blurry deed"}).html
