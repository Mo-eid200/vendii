"""Listing rules that do not need a database: lifecycle, permissions, quality, location privacy."""

from __future__ import annotations

import hashlib
import math
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from vendii.core.errors import Forbidden, InvalidTransition

# --- lifecycle -----------------------------------------------------------------------------------

# Who may move a listing between statuses. "owner" covers the owner account and anyone acting
# for it with the right delegation; "system" is workers (expiry, deals); "staff" is moderation.
TRANSITIONS: dict[tuple[str, str], frozenset[str]] = {
    ("draft", "pending_review"): frozenset({"owner", "system"}),
    ("draft", "active"): frozenset({"owner", "system"}),
    ("pending_review", "active"): frozenset({"staff", "system"}),
    ("pending_review", "rejected"): frozenset({"staff", "system"}),
    ("rejected", "draft"): frozenset({"owner"}),
    ("active", "paused"): frozenset({"owner"}),
    ("paused", "active"): frozenset({"owner"}),
    ("active", "reserved"): frozenset({"owner", "system"}),
    ("reserved", "active"): frozenset({"owner", "system"}),
    ("active", "under_offer"): frozenset({"owner", "system"}),
    ("under_offer", "active"): frozenset({"owner", "system"}),
    ("active", "sold"): frozenset({"owner", "system"}),
    ("under_offer", "sold"): frozenset({"owner", "system"}),
    ("reserved", "sold"): frozenset({"owner", "system"}),
    ("active", "rented"): frozenset({"owner", "system"}),
    ("under_offer", "rented"): frozenset({"owner", "system"}),
    ("reserved", "rented"): frozenset({"owner", "system"}),
    ("active", "expired"): frozenset({"system"}),
    ("expired", "active"): frozenset({"owner"}),           # renew
    ("active", "rejected"): frozenset({"staff"}),          # taken down after publication
}
ARCHIVABLE_FROM = frozenset({"draft", "paused", "expired", "sold", "rented", "rejected", "active"})
EDITABLE = frozenset({"draft", "rejected", "active", "paused", "expired"})
PUBLIC = frozenset({"active", "reserved", "under_offer"})


def check_transition(current: str, target: str, role: str) -> None:
    if target == "archived":
        if current not in ARCHIVABLE_FROM or role not in {"owner", "staff"}:
            raise InvalidTransition(f"cannot archive a listing that is {current}")
        return
    allowed = TRANSITIONS.get((current, target))
    if allowed is None:
        raise InvalidTransition(f"a listing cannot go from {current} to {target}",
                                details={"from": current, "to": target})
    if role not in allowed:
        raise Forbidden(f"{role} cannot move a listing from {current} to {target}")


# --- permissions -----------------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Delegation:
    principal_account_id: uuid.UUID
    agent_account_id: uuid.UUID
    scope: str                       # 'listing' | 'account'
    listing_id: uuid.UUID | None
    permissions: frozenset[str]


def acting_role(
    *,
    actor_account_id: uuid.UUID | None,
    listing_account_id: uuid.UUID,
    managed_by_account_id: uuid.UUID | None,
    listing_id: uuid.UUID | None,
    delegations: Iterable[Delegation],
    permission: str,
) -> str | None:
    """'owner' if the actor may act on this listing for `permission`, else None."""
    if actor_account_id is None:
        return None
    if actor_account_id == listing_account_id:
        return "owner"
    for d in delegations:
        if d.agent_account_id != actor_account_id or d.principal_account_id != listing_account_id:
            continue
        if permission not in d.permissions:
            continue
        if d.scope == "account" or (d.scope == "listing" and d.listing_id == listing_id):
            return "owner"
    if managed_by_account_id is not None and managed_by_account_id == actor_account_id and permission in {
        "edit_listing", "answer_messages", "arrange_viewing"
    }:
        # The managing broker of record gets day-to-day rights; negotiation needs a delegation.
        return "owner"
    return None


# Inside a business account the account's rights are split by person. Owners, admins and managers act on every
# listing of the business; an agent acts only on the listings they handle: the colleague a manager assigned, else
# whoever posted it. Anyone else (a plain member) changes none. Buyers never see who handles a listing.
TEAM_MANAGERS = frozenset({"owner", "admin", "manager"})


def member_may_handle(member_role: str | None, handler_user_id: uuid.UUID | None,
                      actor_user_id: uuid.UUID | None) -> bool:
    if member_role in TEAM_MANAGERS:
        return True
    if member_role == "agent":
        return actor_user_id is not None and handler_user_id == actor_user_id
    return False


# --- quality score ------------------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class QualityInput:
    title: str
    description: str
    image_count: int
    has_cover: bool
    attributes: Mapping[str, Any]
    optional_attribute_keys: Sequence[str]
    has_price: bool
    location_precision: str
    has_location: bool


def quality_score(q: QualityInput) -> tuple[int, dict[str, int]]:
    """0..100 with a breakdown the seller sees as "how to improve your listing"."""
    parts: dict[str, int] = {}
    parts["photos"] = min(q.image_count, 10) * 3 + (5 if q.has_cover else 0)                 # ≤ 35
    words = len(q.description.split())
    parts["description"] = 0 if words < 15 else 10 if words < 60 else 20                      # ≤ 20
    title_len = len(q.title.strip())
    parts["title"] = 10 if 20 <= title_len <= 90 else 5 if title_len >= 10 else 0             # ≤ 10
    filled = sum(1 for k in q.optional_attribute_keys if q.attributes.get(k) not in (None, "", []))
    total = max(len(q.optional_attribute_keys), 1)
    parts["details"] = round(20 * filled / total)                                            # ≤ 20
    parts["price"] = 5 if q.has_price else 0                                                  # ≤ 5
    parts["location"] = 0 if not q.has_location else {"exact": 10, "approximate": 8, "area": 5}.get(
        q.location_precision, 5)                                                              # ≤ 10
    return min(sum(parts.values()), 100), parts


# --- location privacy -----------------------------------------------------------------------------------

EARTH_M = 6_371_000.0


def public_point(listing_id: uuid.UUID, lat: float, lng: float, precision: str) -> tuple[float, float]:
    """Point shown to the public.

    exact        → unchanged
    approximate  → moved 120–300 m in a direction derived from the listing id. Deterministic, so
                   repeated reads (or re-saves) cannot be averaged to recover the true point.
    area         → snapped to a ~1.1 km grid cell centre.
    """
    if precision == "exact":
        return lat, lng
    if precision == "area":
        return round(lat * 100) / 100 + 0.005, round(lng * 100) / 100 + 0.005
    h = hashlib.sha256(listing_id.bytes).digest()
    bearing = int.from_bytes(h[:4], "big") / 2**32 * 2 * math.pi
    distance = 120 + int.from_bytes(h[4:8], "big") / 2**32 * 180
    d_lat = (distance * math.cos(bearing)) / EARTH_M
    d_lng = (distance * math.sin(bearing)) / (EARTH_M * math.cos(math.radians(lat)))
    return lat + math.degrees(d_lat), lng + math.degrees(d_lng)


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(h))
