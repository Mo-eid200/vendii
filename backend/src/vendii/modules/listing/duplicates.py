"""Checked at the moment of publishing: does this listing look copied from another account's listing?

A listing goes live at once unless one of these holds (then it waits for a person):
  * one of its photos is the same picture (same file, same difference hash, or flagged by the media worker as
    reused) as a photo on another account's listing;
  * another account's listing nearby has its description word for word, or the very same title, price and facts.
The same owner posting a similar listing twice is not held here (that is handled as a repost, not as fraud).

Businesses may carry the same property: several agencies or dealers often market one flat or one car, so a match
between two business accounts never holds a listing. A match involving a personal account does (people don't
re-post a stranger's flat; that is how copied-listing scams start).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db

COPIED_TEXT = 0.9   # word overlap between two descriptions that only copying explains


async def suspected_copy(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any] | None:
    """The reason to hold this listing for review, or None when it can go live."""
    from vendii.modules.trust.service import duplicate_probability

    me = await db.fetch_one(conn, "SELECT l.id, l.account_id, l.category_id, l.transaction_type, l.location_id, l.point, "
                                  "l.price_eur_minor, l.attributes, l.title, l.description, a.kind = 'organization' AS business "
                                  "FROM listing.listings l JOIN identity.accounts a ON a.id = l.account_id WHERE l.id = :id",
                            {"id": listing_id})
    if me is None:
        return None
    biz = bool(me["business"])

    photo = await db.fetch_one(conn, """
        SELECT o.id AS other_id
          FROM listing.listing_media mm
          JOIN media.assets x ON x.id = mm.asset_id
          JOIN media.assets y ON y.id <> x.id AND y.owner_account_id IS DISTINCT FROM x.owner_account_id
           AND (y.sha256 = x.sha256 OR (x.dhash IS NOT NULL AND y.dhash = x.dhash))
          JOIN listing.listing_media om ON om.asset_id = y.id
          JOIN listing.listings o ON o.id = om.listing_id AND o.account_id <> :acct AND o.deleted_at IS NULL
           AND o.status IN ('active','pending_review','reserved','under_offer','sold','rented')
          JOIN identity.accounts oa ON oa.id = o.account_id
         WHERE mm.listing_id = :id AND NOT (:biz AND oa.kind = 'organization')
         LIMIT 1""", {"id": listing_id, "acct": me["account_id"], "biz": biz})
    if photo:
        return {"reason": "photo_matches_other_account", "other_listing_id": str(photo["other_id"]), "probability": 90}

    flagged = 0 if biz else await db.fetch_val(conn, """
        SELECT count(*) FROM listing.listing_media mm JOIN media.assets x ON x.id = mm.asset_id
         WHERE mm.listing_id = :id AND coalesce((x.moderation->>'reused_by_other_accounts')::int, 0) > 0""",
                                 {"id": listing_id})
    if flagged:
        return {"reason": "photo_reused_elsewhere", "probability": 80}

    others = await db.fetch_all(conn, """
        SELECT o.id, o.account_id, o.location_id, o.price_eur_minor, o.attributes, o.title, o.description,
               CASE WHEN o.point IS NOT NULL AND m.point IS NOT NULL THEN ST_Distance(o.point, m.point) END AS distance_m
          FROM listing.listings m JOIN listing.listings o ON o.category_id = m.category_id
          JOIN identity.accounts oa ON oa.id = o.account_id AND NOT (:biz AND oa.kind = 'organization')
           AND o.transaction_type = m.transaction_type AND o.id <> m.id AND o.deleted_at IS NULL
           AND o.account_id <> m.account_id
           AND o.status IN ('active','pending_review','reserved','under_offer')
           AND (o.location_id = m.location_id OR (o.point IS NOT NULL AND m.point IS NOT NULL
                AND ST_DWithin(o.point, m.point, 300)))
         WHERE m.id = :id LIMIT 200""", {"id": listing_id, "biz": biz})
    mine = _words(me["description"])
    for o in others:
        if len(mine) >= 12 and _overlap(mine, _words(o["description"])) >= COPIED_TEXT:
            return {"reason": "description_copied", "other_listing_id": str(o["id"]), "probability": 85}
        _, comp = duplicate_probability(me, o, image_matches=0, distance_m=o["distance_m"])
        near = comp.get("same_area") or (comp.get("geo_m") is not None and comp["geo_m"] <= 50)
        if (near and comp.get("attrs") == 1 and comp.get("price_diff", 1) <= 0.02 and comp.get("text", 0) >= 0.8):
            return {"reason": "details_match_other_account", "other_listing_id": str(o["id"]), "probability": 80}
    return None


def _words(text: str | None) -> set[str]:
    return {w for w in "".join(c.lower() if c.isalnum() else " " for c in (text or "")).split() if len(w) > 1}


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0
