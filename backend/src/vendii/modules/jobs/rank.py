"""Ranking a job's applicants for the hiring team.

Two signals, both computed by plain rules so the order is instant, the same every time and explainable:

* the profile fit (``match_score``, 0–100, see match.py), worked out when the person applied;
* the screening answers: how many matched the answers the employer prefers.

When both exist the rank is 60% fit and 40% screening; when only one exists it is that one. A missed "must"
(an answer that differs from a preferred answer marked as a must) caps the rank, so those applicants sit below
everyone who meets the musts. Nobody is rejected automatically: the team decides, the order only helps.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

W_FIT, W_SCREENING = 60, 40
MUST_MISSED_CAP = 20


def must_missed(questions: list[dict[str, Any]], answers: list[dict[str, Any]]) -> list[str]:
    """Ids of the must questions this applicant answered differently (or left empty)."""
    given = {str(a.get("id")): str(a.get("answer") or "") for a in answers or []}
    return [str(q["id"]) for q in questions or []
            if q.get("must") and q.get("preferred") and given.get(str(q["id"])) != q["preferred"]]


def rank(match_score: int | None, matches: int, mismatches: int, missed: int) -> int | None:
    """0–100, or None when there is nothing to rank on (no profile to match and no preferred answers)."""
    screened = matches + mismatches
    screening = 100 * matches / screened if screened else None
    if match_score is not None and screening is not None:
        value = (W_FIT * match_score + W_SCREENING * screening) / (W_FIT + W_SCREENING)
    elif match_score is not None:
        value = float(match_score)
    elif screening is not None:
        value = screening
    else:
        return None
    if missed:
        value = min(value, MUST_MISSED_CAP)
    return max(0, min(100, round(value)))


CLOSED = {"rejected", "withdrawn"}


def sort_key(item: dict[str, Any]) -> tuple[int, int, int, float]:
    """Open applications first, then those that meet every must, then the best rank, then the newest."""
    created = item.get("created_at")
    ts = created.timestamp() if isinstance(created, datetime) else 0.0
    r = item.get("rank")
    return (1 if item.get("status") in CLOSED else 0, 1 if item.get("must_missed") else 0,
            -(r if r is not None else -1), -ts)
