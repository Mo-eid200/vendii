"""Ranking applicants for the hiring team: fit and screening together, musts last, closed applications at the end."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from vendii.modules.jobs.rank import MUST_MISSED_CAP, must_missed, rank, sort_key
from vendii.modules.listing.schemas import ScreeningQuestion

QS = [
    {"id": "licence", "preferred": "yes", "must": True},
    {"id": "nights", "preferred": "yes"},
    {"id": "shift", "preferred": None, "must": True},     # a must without a preferred answer means nothing
]


def test_rank_mixes_fit_and_screening() -> None:
    assert rank(80, 2, 0, 0) == 88            # 0.6 × 80 + 0.4 × 100
    assert rank(80, 0, 0, 0) == 80            # no preferred answers: the fit alone
    assert rank(None, 1, 1, 0) == 50          # no profile to match: the screening alone
    assert rank(None, 0, 0, 0) is None        # nothing to rank on


def test_a_missed_must_caps_the_rank() -> None:
    assert rank(95, 1, 1, 1) == MUST_MISSED_CAP
    assert rank(10, 0, 1, 1) == 6             # already below the cap


def test_must_missed_lists_the_musts_answered_otherwise() -> None:
    assert must_missed(QS, [{"id": "licence", "answer": "no"}, {"id": "nights", "answer": "no"}]) == ["licence"]
    assert must_missed(QS, [{"id": "licence", "answer": "yes"}]) == []
    assert must_missed(QS, []) == ["licence"]   # an unanswered must is missed


def test_sort_puts_open_then_musts_met_then_best_then_newest() -> None:
    now = datetime.now(UTC)
    items = [
        {"id": "closed", "status": "rejected", "rank": 99, "must_missed": [], "created_at": now},
        {"id": "missed", "status": "applied", "rank": 20, "must_missed": ["licence"], "created_at": now},
        {"id": "unranked", "status": "applied", "rank": None, "must_missed": [], "created_at": now},
        {"id": "good_old", "status": "applied", "rank": 70, "must_missed": [], "created_at": now - timedelta(days=2)},
        {"id": "good_new", "status": "shortlisted", "rank": 70, "must_missed": [], "created_at": now},
        {"id": "best", "status": "interview", "rank": 90, "must_missed": [], "created_at": now - timedelta(days=9)},
    ]
    assert [i["id"] for i in sorted(items, key=sort_key)] == ["best", "good_new", "good_old", "unranked", "missed", "closed"]


def test_a_must_needs_a_preferred_answer() -> None:
    q = ScreeningQuestion(id="q1", text="Can you drive?", must=True)
    assert q.must is False
    q = ScreeningQuestion(id="q1", text="Can you drive?", preferred="yes", must=True)
    assert q.must is True
