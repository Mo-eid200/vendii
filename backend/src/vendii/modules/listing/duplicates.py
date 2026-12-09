"""Checked at the moment of publishing: is this listing the same flat, car or job as another account's listing?

Two listings are "the same" when a photo is the same picture (same file, same difference hash), when the
description is copied word for word, or when the title, price and facts match in the same spot. A photo the media
worker saw reused by other accounts counts too. The same owner posting twice is not a copy (that is a repost).

What happens then (the owner's rule):
  * a person posting what another account already posted → held for a quick check (copied-listing scams start so);
  * a business carrying a person's listing → fine: the owner and one agency/dealer side by side;
  * a business carrying what another business already carries → only with a paid plan; without one the listing
    stays a draft and the business is offered the plans.
Listings allowed to coexist join one group; search shows the group once ("also offered by N").
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db

COPIED_TEXT = 0.9   # word overlap between two descriptions that only copying explains
LIVE = "('active','pending_review','reserved','under_offer','sold','rented')"


@dataclass
class Match:
    listing_id: uuid.UUID
    account_id: uuid.UUID
    business: bool
    group_id: uuid.UUID | None
    reason: str


@dataclass
class Decision:
    action: str                     # "publish" | "hold" | "need_plan"
    reason: str | None = None
    matches: list[Match] = field(default_factory=list)
    group_id: uuid.UUID | None = None

    def as_hold(self) -> dict[str, Any]:
        first = self.matches[0] if self.matches else None
        return {"reason": self.reason, "other_listing_id": str(first.listing_id) if first else None, "probability": 85}


async def find_copies(conn: AsyncConnection, listing_id: uuid.UUID) -> tuple[dict[str, Any] | None, list[Match]]:
    """This listing (with whether its account is a business) and every other account's listing it matches."""
    from vendii.modules.trust.service import duplicate_probability

    me = await db.fetch_one(conn, "SELECT l.id, l.account_id, l.category_id, l.transaction_type, l.location_id, l.point, "
                                  "l.price_eur_minor, l.attributes, l.title, l.description, l.group_id, "
                                  "a.kind = 'organization' AS business "
                                  "FROM listing.listings l JOIN identity.accounts a ON a.id = l.account_id WHERE l.id = :id",
                            {"id": listing_id})
    if me is None:
        return None, []
    found: dict[uuid.UUID, Match] = {}

    def add(row: Any, reason: str) -> None:
        if row["id"] not in found:
            found[row["id"]] = Match(row["id"], row["account_id"], bool(row["business"]), row["group_id"], reason)

    photo_sql = f"""
        SELECT DISTINCT o.id, o.account_id, o.group_id, oa.kind = 'organization' AS business
          FROM listing.listing_media mm
          JOIN media.assets x ON x.id = mm.asset_id
          JOIN media.assets y ON y.id <> x.id AND y.owner_account_id IS DISTINCT FROM x.owner_account_id
           AND (y.sha256 = x.sha256 OR (x.dhash IS NOT NULL AND y.dhash = x.dhash))
          JOIN listing.listing_media om ON om.asset_id = y.id
          JOIN listing.listings o ON o.id = om.listing_id AND o.account_id <> :acct AND o.deleted_at IS NULL
           AND o.status IN {LIVE}
          JOIN identity.accounts oa ON oa.id = o.account_id
         WHERE mm.listing_id = :id LIMIT 50"""
    for row in await db.fetch_all(conn, photo_sql, {"id": listing_id, "acct": me["account_id"]}):
        add(row, "photo_matches_other_account")

    near_sql = f"""
        SELECT o.id, o.account_id, o.group_id, o.location_id, o.price_eur_minor, o.attributes, o.title, o.description,
               oa.kind = 'organization' AS business,
               CASE WHEN o.point IS NOT NULL AND m.point IS NOT NULL THEN ST_Distance(o.point, m.point) END AS distance_m
          FROM listing.listings m JOIN listing.listings o ON o.category_id = m.category_id
           AND o.transaction_type = m.transaction_type AND o.id <> m.id AND o.deleted_at IS NULL
           AND o.account_id <> m.account_id AND o.status IN {LIVE}
           AND (o.location_id = m.location_id OR (o.point IS NOT NULL AND m.point IS NOT NULL
                AND ST_DWithin(o.point, m.point, 300)))
          JOIN identity.accounts oa ON oa.id = o.account_id
         WHERE m.id = :id LIMIT 200"""
    mine = _words(me["description"])
    for o in await db.fetch_all(conn, near_sql, {"id": listing_id}):
        if len(mine) >= 12 and _overlap(mine, _words(o["description"])) >= COPIED_TEXT:
            add(o, "description_copied")
            continue
        _, comp = duplicate_probability(me, o, image_matches=0, distance_m=o["distance_m"])
        near = comp.get("same_area") or (comp.get("geo_m") is not None and comp["geo_m"] <= 50)
        if near and comp.get("attrs") == 1 and comp.get("price_diff", 1) <= 0.02 and comp.get("text", 0) >= 0.8:
            add(o, "details_match_other_account")

    if not found and not me["business"]:
        flagged = await db.fetch_val(conn, """
            SELECT count(*) FROM listing.listing_media mm JOIN media.assets x ON x.id = mm.asset_id
             WHERE mm.listing_id = :id AND coalesce((x.moderation->>'reused_by_other_accounts')::int, 0) > 0""",
                                     {"id": listing_id})
        if flagged:
            return dict(me), [Match(listing_id, me["account_id"], False, None, "photo_reused_elsewhere")]
    return dict(me), list(found.values())


async def decide(conn: AsyncConnection, listing_id: uuid.UUID) -> Decision:
    from vendii.modules.listing.lifetime import has_paid_plan

    me, matches = await find_copies(conn, listing_id)
    if me is None or not matches:
        return Decision("publish")
    if not me["business"]:
        return Decision("hold", matches[0].reason, matches)
    if any(m.business for m in matches) and not await has_paid_plan(conn, me["account_id"]):
        return Decision("need_plan", "another_business_carries_it", matches)
    group = next((m.group_id for m in matches if m.group_id), None) or matches[0].listing_id
    return Decision("publish", matches[0].reason, matches, group_id=group)


async def suspected_copy(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any] | None:
    """"Hold or not" only (a business that needs a plan is not a hold)."""
    d = await decide(conn, listing_id)
    return d.as_hold() if d.action == "hold" else None


async def join_group(conn: AsyncConnection, listing_id: uuid.UUID, group_id: uuid.UUID, matched: list[Match]) -> None:
    """Put this listing, the listings it matched and their groups into one group."""
    ids = [listing_id, *[m.listing_id for m in matched]]
    gids = [m.group_id for m in matched if m.group_id] or [group_id]
    await db.execute(conn, "UPDATE listing.listings SET group_id = :g WHERE id = ANY(:ids) OR group_id = ANY(:gids)",
                     {"g": group_id, "ids": ids, "gids": gids})


def _words(text: str | None) -> set[str]:
    return {w for w in "".join(c.lower() if c.isalnum() else " " for c in (text or "")).split() if len(w) > 1}


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0
