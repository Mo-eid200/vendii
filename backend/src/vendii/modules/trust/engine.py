"""Trust score (0–100) and badges for a seller, computed from facts that can each be explained.

Components (max points):
  verification   35  phone 10, email 5, identity 12, business 8 (licensed agents get business points)
  history        25  account age up to 10, completed deals up to 15
  reputation     20  review average weighted by count (neutral 10 until there are reviews)
  responsiveness 10  response rate and median first-response time
  safety         10  starts full; confirmed problems and open signals subtract, can go below 0 overall

A brand-new verified account lands around 40–50: honest about having no history yet.
Pure module — the service gathers facts with SQL, this decides.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Facts:
    phone_verified: bool = False
    email_verified: bool = False
    identity_verified: bool = False
    business_verified: bool = False
    licensed_agent: bool = False
    account_age_days: int = 0
    completed_deals: int = 0
    cancelled_deals: int = 0
    review_count: int = 0
    review_avg: float | None = None
    conversations_received: int = 0
    conversations_answered: int = 0
    median_response_minutes: float | None = None
    actioned_reports: int = 0          # reports staff confirmed
    open_reports: int = 0
    negative_signals: int = 0          # off-platform payment requests, reused photos…
    reused_photo_signals: int = 0
    is_organization: bool = False


@dataclass(frozen=True)
class TrustResult:
    score: int
    components: dict[str, int]
    badges: list[str] = field(default_factory=list)
    response_rate: float | None = None


def compute(f: Facts) -> TrustResult:
    verification = (10 if f.phone_verified else 0) + (5 if f.email_verified else 0) + \
                   (12 if f.identity_verified else 0) + (8 if (f.business_verified or f.licensed_agent) else 0)
    age = min(f.account_age_days / 365 * 10, 10)
    deals = min(f.completed_deals * 3, 15)
    history = round(age + deals)
    if f.review_count == 0 or f.review_avg is None:
        reputation = 10
    else:
        weight = min(f.review_count / 10, 1)                    # 10 reviews = full confidence
        reputation = round(10 + weight * ((f.review_avg - 3) / 2) * 10)  # 1★ → 0, 3★ → 10, 5★ → 20
    rate = (f.conversations_answered / f.conversations_received) if f.conversations_received else None
    responsiveness = 5
    if rate is not None and f.conversations_received >= 3:
        responsiveness = round(rate * 6)
        if f.median_response_minutes is not None:
            responsiveness += 4 if f.median_response_minutes <= 60 else 2 if f.median_response_minutes <= 240 else 0
    safety = 10 - 8 * f.actioned_reports - 2 * min(f.open_reports, 3) - 3 * min(f.negative_signals, 5)
    if f.cancelled_deals and f.completed_deals + f.cancelled_deals >= 3:
        safety -= round(10 * f.cancelled_deals / (f.completed_deals + f.cancelled_deals))
    components = {"verification": verification, "history": history, "reputation": max(min(reputation, 20), 0),
                  "responsiveness": max(min(responsiveness, 10), 0), "safety": max(min(safety, 10), -30)}
    score = max(0, min(100, sum(components.values())))

    badges: list[str] = []
    if f.phone_verified:
        badges.append("phone_verified")
    if f.email_verified:
        badges.append("email_verified")
    if f.identity_verified:
        badges.append("id_verified")
    if f.business_verified:
        badges.append("business_verified")
    if f.licensed_agent:
        badges.append("licensed_agent")
    if rate is not None and f.conversations_received >= 3 and rate >= 0.8 and (f.median_response_minutes or 1e9) <= 60:
        badges.append("fast_responder")
    if f.review_count >= 5 and (f.review_avg or 0) >= 4.7:
        badges.append("top_rated")
    if f.account_age_days >= 365:
        badges.append("established")
    if score >= 80 and f.actioned_reports == 0:
        badges.append("trusted_seller")
    if f.actioned_reports or f.negative_signals >= 3:
        badges = [b for b in badges if b not in {"trusted_seller", "top_rated"}]
    return TrustResult(score=score, components=components, badges=badges, response_rate=rate)
