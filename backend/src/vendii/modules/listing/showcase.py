"""A listing's showcase: a video tour, a 3D/360 tour and floor plans, plus whether it takes viewings.

Property and vehicle listings have one. A vehicle's has no floor plans (a 360 tour of the car instead) and its
viewings are inspections or test drives.

Video and 3D tours are links to the services people already use (YouTube, Vimeo, Matterport, Kuula, Klapty), never
uploaded files: a phone video would need transcoding to play everywhere and its location data stripped first. Every
link is parsed into a known provider and an id, then rebuilt, so the page only ever embeds an address it wrote
itself. Floor plans are ordinary listing photos, kept apart from the gallery and the photo allowance.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit

MAX_PLANS = 10
SECTORS = ("real_estate", "vehicles")
Kind = Literal["video", "tour"]

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_NUM = re.compile(r"^\d{5,12}$")
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{4,40}$")


@dataclass(frozen=True, slots=True)
class Link:
    provider: str
    url: str      # the canonical page address, rebuilt from the id
    embed: str    # the player address the listing page frames


def _youtube(host: str, path: str, query: dict[str, list[str]]) -> str | None:
    if host in {"youtu.be"}:
        vid = path.strip("/").split("/")[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "www.youtube-nocookie.com"}:
        parts = [p for p in path.split("/") if p]
        if parts[:1] == ["watch"]:
            vid = (query.get("v") or [""])[0]
        elif len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            vid = parts[1]
        else:
            return None
    else:
        return None
    return vid if _YT_ID.match(vid) else None


def parse_link(raw: str, kind: Kind) -> Link:
    """Raises ValueError('unsupported_link') for anything that is not a known provider's video or tour page."""
    text = (raw or "").strip()
    if len(text) > 500:
        raise ValueError("unsupported_link")
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ValueError("unsupported_link") from None
    host = (parts.hostname or "").lower()
    if parts.username or parts.password or port not in (None, 443, 80):
        raise ValueError("unsupported_link")
    query = parse_qs(parts.query)
    path = parts.path

    vid = _youtube(host, path, query)
    if vid:  # a 360° YouTube video counts as a tour too
        return Link("youtube", f"https://www.youtube.com/watch?v={vid}",
                    f"https://www.youtube-nocookie.com/embed/{vid}?rel=0")
    if kind == "video" and host in {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}:
        segs = [p for p in path.split("/") if p]
        num = segs[1] if host == "player.vimeo.com" and segs[:1] == ["video"] and len(segs) > 1 else (segs[0] if segs else "")
        if _NUM.match(num):
            return Link("vimeo", f"https://vimeo.com/{num}", f"https://player.vimeo.com/video/{num}?dnt=1")
    if kind == "tour":
        if host in {"my.matterport.com", "matterport.com", "www.matterport.com"} and path.rstrip("/") in {"/show", ""}:
            m = (query.get("m") or [""])[0]
            if _TOKEN.match(m):
                return Link("matterport", f"https://my.matterport.com/show/?m={m}",
                            f"https://my.matterport.com/show/?m={m}&play=1")
        if host in {"kuula.co", "www.kuula.co"}:
            segs = [p for p in path.split("/") if p]
            if len(segs) >= 2 and segs[0] == "share":
                ident = "/".join(segs[1:3]) if segs[1] == "collection" and len(segs) >= 3 else segs[1]
                if all(_TOKEN.match(x) for x in ident.split("/")):
                    return Link("kuula", f"https://kuula.co/share/{ident}",
                                f"https://kuula.co/share/{ident}?logo=0&info=0&fs=1&vr=1&thumbs=1")
        if host in {"klapty.com", "www.klapty.com"}:
            segs = [p for p in path.split("/") if p]
            if len(segs) >= 2 and segs[0] == "tour" and _TOKEN.match(segs[1]):
                return Link("klapty", f"https://www.klapty.com/tour/{segs[1]}",
                            f"https://www.klapty.com/tour/tunnel/{segs[1]}")
    raise ValueError("unsupported_link")


def link_out(url: str | None, kind: Kind) -> dict[str, str] | None:
    """A stored link as the page needs it; a stored value that no longer parses is left out, not shown raw."""
    if not url:
        return None
    try:
        got = parse_link(url, kind)
    except ValueError:
        return None
    return {"provider": got.provider, "url": got.url, "embed": got.embed}


SHOWCASE_SQL = """
SELECT s.video_url, s.tour_url, s.viewings_enabled, s.virtual_viewings,
       coalesce((SELECT jsonb_agg(jsonb_build_object(
                   'asset_id', f.asset_id, 'label', f.label, 'status', a.status,
                   'variants', (SELECT coalesce(jsonb_object_agg(v.variant, v.storage_key), '{}'::jsonb)
                                  FROM media.variants v WHERE v.asset_id = f.asset_id)) ORDER BY f.position)
                   FROM listing.floor_plans f JOIN media.assets a ON a.id = f.asset_id
                  WHERE f.listing_id = l.id), '[]'::jsonb) AS plans
  FROM listing.listings l LEFT JOIN listing.showcase s ON s.listing_id = l.id
 WHERE l.id = :id
"""


async def read(conn: AsyncConnection, settings: Settings, listing_id: uuid.UUID) -> dict[str, Any]:
    from vendii.modules.media.service import public_url

    row = await db.fetch_one(conn, SHOWCASE_SQL, {"id": listing_id})
    row = dict(row or {})
    plans = [{"asset_id": p["asset_id"], "label": p["label"], "status": p["status"],
              "urls": {k: public_url(settings, v) for k, v in (p["variants"] or {}).items()}}
             for p in row.get("plans") or []]
    enabled = row.get("viewings_enabled")
    virtual = row.get("virtual_viewings")
    return {"video": link_out(row.get("video_url"), "video"), "tour": link_out(row.get("tour_url"), "tour"),
            "floor_plans": plans,
            "viewings": {"enabled": True if enabled is None else bool(enabled),
                         "virtual": True if virtual is None else bool(virtual)}}


async def update(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, *, video_url: str | None,
                 tour_url: str | None, viewings_enabled: bool, virtual_viewings: bool,
                 floor_plans: list[tuple[uuid.UUID, str | None]]) -> dict[str, Any]:
    from vendii.modules.listing.service import _role, show_in_search

    links: dict[str, str | None] = {}
    for field, value, kind in (("video_url", video_url, "video"), ("tour_url", tour_url, "tour")):
        if value is None or not value.strip():
            links[field] = None
            continue
        try:
            links[field] = parse_link(value, kind).url  # type: ignore[arg-type]
        except ValueError:
            raise ValidationFailed("this link is not a supported video or tour page", code="unsupported_link",
                                   details={"fields": [{"field": field, "code": "unsupported_link"}]}) from None
    if len(floor_plans) > MAX_PLANS:
        raise ValidationFailed(f"up to {MAX_PLANS} floor plans", code="too_many_plans")
    ids = [a for a, _ in floor_plans]
    if len(set(ids)) != len(ids):
        raise ValidationFailed("the same floor plan twice", code="bad_media")
    async with db.transaction(ctx) as conn:
        cur = await db.fetch_one(conn, "SELECT id, account_id, managed_by_account_id, sector_key FROM listing.listings "
                                       "WHERE id = :id AND deleted_at IS NULL FOR UPDATE", {"id": listing_id})
        if cur is None:
            raise NotFound("listing not found")
        await _role(conn, ctx, cur, "edit_listing")
        if cur["sector_key"] not in SECTORS:
            raise NotAvailable("tours are for property and vehicle listings", code="showcase_real_estate_only")
        if cur["sector_key"] != "real_estate" and floor_plans:
            raise ValidationFailed("floor plans are for property listings", code="plans_real_estate_only")
        if ids:
            ok = await db.fetch_all(
                conn, "SELECT id FROM media.assets WHERE id = ANY(:ids) AND kind = 'image' AND purpose = 'listing' "
                      "AND status IN ('processing','ready') AND owner_account_id IN (:a, :m)",
                {"ids": ids, "a": cur["account_id"], "m": ctx.actor.account_id})
            if len(ok) != len(ids):
                raise ValidationFailed("some files are missing, not yours, or not uploaded", code="bad_media")
        await db.execute(conn, """
            INSERT INTO listing.showcase (listing_id, video_url, tour_url, viewings_enabled, virtual_viewings)
            VALUES (:id, :v, :t, :e, :vv)
            ON CONFLICT (listing_id) DO UPDATE SET video_url = EXCLUDED.video_url, tour_url = EXCLUDED.tour_url,
              viewings_enabled = EXCLUDED.viewings_enabled, virtual_viewings = EXCLUDED.virtual_viewings""",
            {"id": listing_id, "v": links["video_url"], "t": links["tour_url"], "e": viewings_enabled,
             "vv": virtual_viewings})
        await db.execute(conn, "DELETE FROM listing.floor_plans WHERE listing_id = :id", {"id": listing_id})
        for pos, (aid, label) in enumerate(floor_plans):
            await db.execute(conn, "INSERT INTO listing.floor_plans (listing_id, asset_id, position, label) "
                                   "VALUES (:l, :a, :p, :lb)",
                             {"l": listing_id, "a": aid, "p": pos, "lb": (label or "").strip()[:60] or None})
        await audit(conn, ctx, action="listing.showcase", target_type="listing", target_id=listing_id,
                    after={"video": bool(links["video_url"]), "tour": bool(links["tour_url"]),
                           "plans": len(floor_plans), "viewings": viewings_enabled})
        await show_in_search(conn, listing_id)
        return await read(conn, settings, listing_id)
