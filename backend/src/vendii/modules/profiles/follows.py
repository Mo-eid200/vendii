"""Following a company's page, and telling its followers when it posts.

* A follow belongs to the person's own account, whichever business they are acting for in the dashboard, so the
  companies someone follows stay theirs when they change jobs.
* Only business pages can be followed (agencies, developers, dealers, stores, any company). People are reached
  through their listings and chats instead.
* The page shows how many follow it, never who.
* A new listing or job tells each follower once; a page that posts twenty listings in a morning reaches a follower
  once that day for listings and once for jobs, so following never turns into noise.
"""

from __future__ import annotations

import base64
import uuid
from typing import TYPE_CHECKING, Any

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound, ValidationFailed

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

    from vendii.config import Settings

FOLLOW_KINDS = {"jobs": "followed_new_job"}   # any other sector: followed_new_listing
DEFAULT_KIND = "followed_new_listing"
FANOUT_LIMIT = 5000          # followers reached per post; the rest still see it on the page and in search
QUIET_HOURS = 24             # one note per page, per kind, per follower in this window
FRESH_DAYS = 2               # a renewed or re-published old listing is not news

TARGET_SQL = """
SELECT a.id, a.kind, a.status, a.is_public, a.handle, coalesce(o.trade_name, a.display_name) AS name
  FROM identity.accounts a LEFT JOIN identity.organizations o ON o.id = a.organization_id
 WHERE (a.handle = :h OR a.id::text = :h)
"""

# Who hears about a new post: followers who still want notes from this page, whose account is open, and who have
# not already heard from it today about the same kind of post.
FOLLOWERS_TO_TELL_SQL = """
SELECT f.follower_account_id
  FROM identity.follows f
  JOIN identity.accounts fa ON fa.id = f.follower_account_id AND fa.status = 'active'
 WHERE f.account_id = :a AND f.notify
   AND NOT EXISTS (SELECT 1 FROM notify.notifications n
                    WHERE n.account_id = f.follower_account_id AND n.kind = :kind
                      AND n.params->>'account_id' = :a_text
                      AND n.created_at > now() - make_interval(hours => :quiet))
 ORDER BY f.created_at
 LIMIT :lim
"""

NEW_POST_SQL = """
SELECT l.id, l.account_id, l.public_code, l.title, l.sector_key, a.kind AS account_kind,
       coalesce(o.trade_name, a.display_name) AS name, a.handle,
       l.status = 'active' AND l.published_at > now() - make_interval(days => :fresh) AS is_news
  FROM listing.listings l
  JOIN identity.accounts a ON a.id = l.account_id
  LEFT JOIN identity.organizations o ON o.id = a.organization_id
 WHERE l.id = :id AND l.deleted_at IS NULL
"""


def follow_kind(sector_key: str | None) -> str:
    return FOLLOW_KINDS.get(sector_key or "", DEFAULT_KIND)


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()))
    except Exception as exc:
        raise ValidationFailed("bad cursor", code="bad_cursor") from exc


async def personal_account(conn: AsyncConnection, ctx: RequestContext) -> uuid.UUID:
    """The signed-in person's own account, whatever business they are acting for."""
    user_id = ctx.actor.require_user()
    acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u AND kind = 'individual' "
                                   "AND status <> 'closed' ORDER BY created_at LIMIT 1", {"u": user_id})
    if acc is None:
        raise Forbidden("your account can't follow pages right now", code="no_personal_account")
    return uuid.UUID(str(acc))


async def _target(conn: AsyncConnection, handle_or_id: str) -> dict[str, Any]:
    t = await db.fetch_one(conn, TARGET_SQL, {"h": handle_or_id.lower()})
    if t is None or t["status"] == "closed" or not t["is_public"]:
        raise NotFound("profile not found")
    return t


async def followers_count(conn: AsyncConnection, account_id: uuid.UUID) -> int:
    return int(await db.fetch_val(conn, "SELECT count(*) FROM identity.follows WHERE account_id = :a",
                                  {"a": account_id}) or 0)


async def state(ctx: RequestContext, handle_or_id: str) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        t = await _target(conn, handle_or_id)
        me = await personal_account(conn, ctx)
        row = await db.fetch_one(conn, "SELECT notify FROM identity.follows WHERE follower_account_id = :me "
                                       "AND account_id = :a", {"me": me, "a": t["id"]})
        return {"following": row is not None, "notify": bool(row and row["notify"]),
                "followers": await followers_count(conn, t["id"])}


async def follow(ctx: RequestContext, handle_or_id: str, *, notify: bool = True) -> dict[str, Any]:
    from vendii.core.redis import rate_limit

    await rate_limit(f"follow:{ctx.actor.user_id}", limit=200, window_s=86_400)
    async with db.transaction(ctx) as conn:
        t = await _target(conn, handle_or_id)
        if t["kind"] != "organization":
            raise ValidationFailed("only business pages can be followed", code="not_a_business")
        if t["status"] != "active":
            raise NotFound("profile not found")
        me = await personal_account(conn, ctx)
        if me == t["id"]:
            raise ValidationFailed("you can't follow your own page", code="follow_self")
        await db.execute(conn, "INSERT INTO identity.follows (follower_account_id, account_id, notify) "
                               "VALUES (:me, :a, :n) ON CONFLICT (follower_account_id, account_id) "
                               "DO UPDATE SET notify = EXCLUDED.notify", {"me": me, "a": t["id"], "n": notify})
        return {"following": True, "notify": notify, "followers": await followers_count(conn, t["id"])}


async def unfollow(ctx: RequestContext, handle_or_id: str) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        t = await db.fetch_one(conn, TARGET_SQL, {"h": handle_or_id.lower()})
        if t is None:
            raise NotFound("profile not found")
        me = await personal_account(conn, ctx)
        await db.execute(conn, "DELETE FROM identity.follows WHERE follower_account_id = :me AND account_id = :a",
                         {"me": me, "a": t["id"]})
        return {"following": False, "notify": False, "followers": await followers_count(conn, t["id"])}


async def following(settings: Settings, ctx: RequestContext, *, cursor: str | None, limit: int) -> dict[str, Any]:
    """The pages the person follows, newest first, with whether each one sends them notes."""
    from vendii.modules.profiles.service import cards

    off = _offset(cursor)
    async with db.transaction(ctx) as conn:
        me = await personal_account(conn, ctx)
        rows = await db.fetch_all(
            conn, "SELECT f.account_id, f.notify, f.created_at, "
                  "(SELECT count(*) FROM listing.listings l WHERE l.account_id = f.account_id AND l.status = 'active' "
                  "   AND l.deleted_at IS NULL AND l.sector_key = 'jobs') AS open_jobs, "
                  "(SELECT count(*) FROM listing.listings l WHERE l.account_id = f.account_id AND l.status = 'active' "
                  "   AND l.deleted_at IS NULL AND l.sector_key <> 'jobs') AS live_listings "
                  "FROM identity.follows f JOIN identity.accounts a ON a.id = f.account_id AND a.status <> 'closed' "
                  "WHERE f.follower_account_id = :me ORDER BY f.created_at DESC LIMIT :lim OFFSET :off",
            {"me": me, "lim": limit + 1, "off": off})
        page = rows[:limit]
        c = await cards(conn, settings, [r["account_id"] for r in page])
    items = [{"profile": c[r["account_id"]], "notify": r["notify"], "followed_at": r["created_at"],
              "open_jobs": int(r["open_jobs"]), "live_listings": int(r["live_listings"])}
             for r in page if r["account_id"] in c]
    return {"items": items, "next_cursor": _cursor(off + limit) if len(rows) > limit else None}


async def set_notify(ctx: RequestContext, handle_or_id: str, notify: bool) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        t = await db.fetch_one(conn, TARGET_SQL, {"h": handle_or_id.lower()})
        if t is None:
            raise NotFound("profile not found")
        me = await personal_account(conn, ctx)
        done = await db.fetch_val(conn, "UPDATE identity.follows SET notify = :n WHERE follower_account_id = :me "
                                        "AND account_id = :a RETURNING 1", {"n": notify, "me": me, "a": t["id"]})
        if not done:
            raise NotFound("you don't follow this page", code="not_following")
        return {"following": True, "notify": notify, "followers": await followers_count(conn, t["id"])}


async def tell_followers(conn: AsyncConnection, listing_id: uuid.UUID) -> int:
    """A business page went live with a new listing or job: a note to each follower who wants one (worker)."""
    from vendii.modules.notify.service import notify

    post = await db.fetch_one(conn, NEW_POST_SQL, {"id": listing_id, "fresh": FRESH_DAYS})
    if post is None or post["account_kind"] != "organization" or not post["is_news"]:
        return 0
    kind = follow_kind(post["sector_key"])
    link = f"/l/{post['public_code']}"
    # Events arrive at least once: a post already announced is not announced again.
    if await db.fetch_val(conn, "SELECT 1 FROM notify.notifications WHERE kind = :k AND link = :l LIMIT 1",
                          {"k": kind, "l": link}):
        return 0
    followers = await db.fetch_all(conn, FOLLOWERS_TO_TELL_SQL, {"a": post["account_id"], "a_text": str(post["account_id"]),
                                                                 "kind": kind, "quiet": QUIET_HOURS, "lim": FANOUT_LIMIT})
    params = {"company": post["name"], "title": post["title"], "account_id": str(post["account_id"]),
              "handle": post["handle"]}
    for f in followers:
        await notify(conn, account_id=f["follower_account_id"], kind=kind, title_key=f"notify.{kind}",
                     params=params, link=link)
    return len(followers)
