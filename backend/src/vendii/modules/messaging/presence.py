"""Presence: online / away / busy / offline, custom status, last seen, and the privacy rules around them.

Live state is in Redis, per connection, with an expiry, so a crashed server or a closed laptop never leaves
someone "online": every socket pings every 25 s and is considered gone 75 s after its last ping.

    presence:conn:{account}   ZSET  member = connection id, score = expiry (unix seconds)
    presence:idle:{account}   SET   connection ids whose tab is hidden or untouched for a while

What others see (effective status):
    invisible                          → offline, no last seen
    no live connection                 → offline (+ last seen, if both people share it)
    mode away / busy                   → away / busy
    every live connection idle         → away
    otherwise                          → online

Privacy is reciprocal, like the messengers people know: if you hide your last seen, you don't see others'.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, cast

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext

Status = Literal["online", "away", "busy", "offline"]
Mode = Literal["auto", "away", "busy", "invisible"]
CONN_TTL_S = 75
LIVE_SET = "presence:live"   # accounts last announced as live: the sweeper checks them for silent departures


class RedisLike(Protocol):
    async def zadd(self, name: str, mapping: dict[str, float]) -> Any: ...
    async def zrem(self, name: str, *values: str) -> Any: ...
    async def zremrangebyscore(self, name: str, lo: float, hi: float) -> Any: ...
    async def zrangebyscore(self, name: str, lo: float, hi: float) -> Any: ...
    async def sadd(self, name: str, *values: str) -> Any: ...
    async def srem(self, name: str, *values: str) -> Any: ...
    async def smembers(self, name: str) -> Any: ...
    async def expire(self, name: str, seconds: int) -> Any: ...


def _r() -> RedisLike:
    from vendii.core.redis import redis

    return cast("RedisLike", redis())


def effective(mode: str, live: bool, all_idle: bool) -> Status:
    if mode == "invisible" or not live:
        return "offline"
    if mode in ("away", "busy"):
        return mode  # type: ignore[return-value]
    return "away" if all_idle else "online"


async def live_state(account_id: uuid.UUID | str, r: RedisLike | None = None, now: float | None = None) -> tuple[bool, bool]:
    """(has a live connection, every live connection is idle)."""
    r = r or _r()
    now = now or time.time()
    key = f"presence:conn:{account_id}"
    await r.zremrangebyscore(key, 0, now)
    conns = {c.decode() if isinstance(c, bytes) else str(c) for c in await r.zrangebyscore(key, now, float("inf"))}
    if not conns:
        return False, False
    idle = {c.decode() if isinstance(c, bytes) else str(c) for c in await r.smembers(f"presence:idle:{account_id}")}
    return True, conns <= idle


async def touch(account_id: uuid.UUID | str, conn_id: str, *, idle: bool | None = None, r: RedisLike | None = None,
                now: float | None = None) -> None:
    r = r or _r()
    now = now or time.time()
    await r.zadd(f"presence:conn:{account_id}", {conn_id: now + CONN_TTL_S})
    await r.expire(f"presence:conn:{account_id}", CONN_TTL_S * 2)
    if idle is True:
        await r.sadd(f"presence:idle:{account_id}", conn_id)
        await r.expire(f"presence:idle:{account_id}", CONN_TTL_S * 2)
    elif idle is False:
        await r.srem(f"presence:idle:{account_id}", conn_id)


async def drop(account_id: uuid.UUID | str, conn_id: str, r: RedisLike | None = None) -> None:
    r = r or _r()
    await r.zrem(f"presence:conn:{account_id}", conn_id)
    await r.srem(f"presence:idle:{account_id}", conn_id)


# --- preferences ---------------------------------------------------------------------------------------------

PREF_COLS = ("mode, status_text, status_emoji, status_until, last_seen_at, show_last_seen, read_receipts, sound, "
             "desktop_alerts, dock_skin")
DEFAULTS: dict[str, Any] = {"mode": "auto", "status_text": None, "status_emoji": None, "status_until": None,
                            "last_seen_at": None, "show_last_seen": True, "read_receipts": True, "sound": True,
                            "desktop_alerts": False, "dock_skin": None}


async def prefs(conn: AsyncConnection, ids: list[uuid.UUID]) -> dict[str, dict[str, Any]]:
    rows = await db.fetch_all(conn, f"SELECT account_id, {PREF_COLS} FROM messaging.presence WHERE account_id = ANY(:ids)",
                              {"ids": ids})
    out = {str(i): dict(DEFAULTS) for i in ids}
    for r in rows:
        out[str(r["account_id"])] = {k: r[k] for k in DEFAULTS}
    now = datetime.now(UTC)
    for p in out.values():  # an expired custom status is simply gone
        if p["status_until"] and p["status_until"] < now:
            p["status_text"] = p["status_emoji"] = p["status_until"] = None
    return out


class PresenceIn(BaseModel):
    mode: Mode | None = None
    status_text: str | None = Field(default=None, max_length=80)
    status_emoji: str | None = Field(default=None, max_length=8)
    status_until: datetime | None = None
    clear_status: bool = False
    show_last_seen: bool | None = None
    read_receipts: bool | None = None
    sound: bool | None = None
    desktop_alerts: bool | None = None
    # The messages bar's look for this account; "" goes back to the site's default.
    dock_skin: str | None = Field(default=None, pattern="^(|neon|aurora|sunset|ocean|glass)$")


async def update_mine(ctx: RequestContext, body: PresenceIn) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    sets: dict[str, Any] = {k: v for k, v in body.model_dump(exclude={"clear_status"}).items() if v is not None}
    if sets.get("dock_skin") == "":
        sets["dock_skin"] = None
    if body.clear_status:
        sets.update(status_text=None, status_emoji=None, status_until=None)
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "INSERT INTO messaging.presence (account_id) VALUES (:a) ON CONFLICT DO NOTHING", {"a": acc})
        if sets:
            await db.execute(conn, "UPDATE messaging.presence SET " + ", ".join(f"{k} = :{k}" for k in sets)
                             + " WHERE account_id = :a", {**sets, "a": acc})
        mine = (await prefs(conn, [acc]))[str(acc)]
    status = await broadcast(acc)
    return {**mine, "status": status}  # the picker shows the new dot at once


async def mine(ctx: RequestContext) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        p = (await prefs(conn, [acc]))[str(acc)]
    live, idle = await live_state(acc)
    return {**p, "status": effective(p["mode"], live, idle)}


def visible(viewer: dict[str, Any], subject: dict[str, Any], status: Status) -> dict[str, Any]:
    """What `viewer` may see of `subject`."""
    show_seen = subject["mode"] != "invisible" and subject["show_last_seen"] and viewer["show_last_seen"]
    return {"status": status, "status_text": subject["status_text"], "status_emoji": subject["status_emoji"],
            "last_seen_at": subject["last_seen_at"] if show_seen and status == "offline" else None}


async def statuses(ctx: RequestContext, ids: list[uuid.UUID]) -> dict[str, dict[str, Any]]:
    """Only for people you share a conversation with (no presence-probing strangers)."""
    me = ctx.actor.require_account()
    async with db.read_only() as conn:
        allowed = {str(r["account_id"]) for r in await db.fetch_all(
            conn, "SELECT DISTINCT op.account_id FROM messaging.participants mp JOIN messaging.participants op "
                  "ON op.conversation_id = mp.conversation_id WHERE mp.account_id = :me AND op.account_id = ANY(:ids) "
                  "AND mp.left_at IS NULL", {"me": me, "ids": ids[:200]})}
        ids = [i for i in ids if str(i) in allowed]
        p = await prefs(conn, [me, *ids])
    out = {}
    for i in ids:
        live, idle = await live_state(i)
        out[str(i)] = visible(p[str(me)], p[str(i)], effective(p[str(i)]["mode"], live, idle))
    return out


async def contacts(conn: AsyncConnection, account_id: uuid.UUID | str) -> list[str]:
    rows = await db.fetch_all(
        conn, "SELECT DISTINCT op.account_id FROM messaging.participants mp "
              "JOIN messaging.participants op ON op.conversation_id = mp.conversation_id AND op.account_id <> mp.account_id "
              "JOIN messaging.conversations c ON c.id = mp.conversation_id "
              "WHERE mp.account_id = CAST(:a AS uuid) AND mp.left_at IS NULL AND op.left_at IS NULL "
              "AND c.last_message_at > now() - interval '45 days' LIMIT 500", {"a": str(account_id)})
    return [str(r["account_id"]) for r in rows]


async def broadcast(account_id: uuid.UUID | str, *, went_offline: bool = False) -> Status:
    """Tell the people this account talks to about its new status (no last-seen times in pushes)."""
    from vendii.modules.notify.service import push_realtime

    async with db.engine().begin() as conn:
        if went_offline:
            await db.execute(conn, "INSERT INTO messaging.presence (account_id, last_seen_at) VALUES (CAST(:a AS uuid), now()) "
                                   "ON CONFLICT (account_id) DO UPDATE SET last_seen_at = now()", {"a": str(account_id)})
        p = (await prefs(conn, [uuid.UUID(str(account_id))]))[str(account_id)]
        people = await contacts(conn, account_id)
    live, idle = await live_state(account_id)
    status = effective(p["mode"], live, idle)
    event = {"type": "presence", "account_id": str(account_id), "status": status,
             "status_text": p["status_text"], "status_emoji": p["status_emoji"]}
    for other in people:
        await push_realtime(other, event)
    # Their own tabs and devices: the dot on their avatar follows too (idle → away, back → online).
    await push_realtime(str(account_id), {**event, "type": "my_presence"})
    try:  # bookkeeping for the sweeper; a Redis hiccup must not fail a status change
        r = _r()
        if live:
            await r.sadd(LIVE_SET, str(account_id))
        else:
            await r.srem(LIVE_SET, str(account_id))
    except Exception:  # noqa: S110
        pass
    return status


async def sweep(_conn: AsyncConnection | None = None) -> int:
    """A tab that vanished without saying goodbye (closed laptop, lost network, crashed browser) stops pinging;
    75 s later its connection expires. Nobody would announce that, so every 20 s this tells the contacts of
    everyone whose last connection expired that they are now offline."""
    r = _r()
    gone = 0
    members = await r.smembers(LIVE_SET)
    for m in members:
        account = m.decode() if isinstance(m, bytes) else str(m)
        live, _ = await live_state(account, r)
        if not live:
            await broadcast(account, went_offline=True)
            gone += 1
    return gone
