"""Outbox relay: core.outbox_events → Redis Stream `vendii:events`.

Woken instantly by NOTIFY vendii_outbox (migration 0003), with a 2 s poll as a safety net.
Rows are claimed with FOR UPDATE SKIP LOCKED, so several relays can run side by side. Delivery
is at-least-once; consumers are idempotent by event id.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import orjson
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.logging import log
from vendii.core.redis import EVENTS_STREAM, redis

BATCH = 200
STREAM_MAXLEN = 1_000_000


async def relay_once() -> int:
    async with db.engine().begin() as conn:
        rows = (await conn.execute(text(
            "SELECT id, event_type, event_version, aggregate_type, aggregate_id, actor_account_id, actor_kind, payload, "
            "trace_id, occurred_at FROM core.outbox_events WHERE published_at IS NULL AND attempts < 20 "
            "ORDER BY occurred_at LIMIT :n FOR UPDATE SKIP LOCKED"), {"n": BATCH})).mappings().all()
        if not rows:
            return 0
        pipe = redis().pipeline(transaction=False)
        for r in rows:
            fields: dict[Any, Any] = dict(_fields(r))
            pipe.xadd(EVENTS_STREAM, fields, maxlen=STREAM_MAXLEN, approximate=True)
        try:
            await pipe.execute()
        except Exception as exc:
            await conn.execute(text("UPDATE core.outbox_events SET attempts = attempts + 1, last_error = :e "
                                    "WHERE id = ANY(:ids)"), {"e": str(exc)[:500], "ids": [r["id"] for r in rows]})
            log.error("outbox_publish_failed", count=len(rows), error=str(exc))
            return 0
        await conn.execute(text("UPDATE core.outbox_events SET published_at = now() WHERE id = ANY(:ids)"),
                           {"ids": [r["id"] for r in rows]})
    return len(rows)


def _fields(r: Any) -> dict[str, str]:
    return {
        "id": str(r["id"]),
        "type": r["event_type"],
        "v": str(r["event_version"]),
        "agg": r["aggregate_type"],
        "agg_id": str(r["aggregate_id"]),
        "actor": str(r["actor_account_id"] or ""),
        "actor_kind": r["actor_kind"],
        "payload": orjson.dumps(r["payload"]).decode(),
        "trace": r["trace_id"] or "",
        "at": r["occurred_at"].isoformat(),
    }


async def run_relay(stop: asyncio.Event) -> None:
    """Drain the outbox. LISTEN makes it instant where the database allows it; behind a transaction pooler (e.g.
    Neon's -pooler endpoint), or with a driver that has no listener API (psycopg), the 2 s poll alone carries it.

    The LISTEN connection is held as an AsyncConnection and always closed with ``await conn.close()``: returning a
    raw pooled connection with its sync ``close()`` from async code makes the pool reset it outside SQLAlchemy's
    greenlet, which logs MissingGreenlet tracebacks ("Exception during reset or similar")."""
    wake = asyncio.Event()
    conn: AsyncConnection | None = None
    driver: Any = None

    def _on_notify(*_: Any) -> None:
        wake.set()

    try:
        conn = await db.engine().connect()
        raw = await conn.get_raw_connection()
        driver = raw.driver_connection
        if not callable(getattr(driver, "add_listener", None)):
            raise RuntimeError(f"{type(driver).__module__} has no LISTEN callback API")
        await driver.add_listener("vendii_outbox", _on_notify)
    except Exception as exc:
        log.warning("relay_listen_unavailable", error=str(exc)[:300])
        await _close(conn)
        conn = driver = None
    log.info("relay_started", listen=driver is not None)
    try:
        while not stop.is_set():
            await heartbeat("relay")
            sent = await relay_once()
            if sent == BATCH:
                continue  # backlog: keep draining
            wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), timeout=2.0)
    finally:
        if driver is not None:
            with contextlib.suppress(Exception):
                await driver.remove_listener("vendii_outbox", _on_notify)
        await _close(conn)


async def _close(conn: AsyncConnection | None) -> None:
    """Give the connection back to the pool the async way; if it is already broken, drop it quietly."""
    if conn is None:
        return
    try:
        await conn.close()
    except Exception as exc:
        log.info("relay_listen_close_failed", error=str(exc)[:200])
        with contextlib.suppress(Exception):
            await conn.invalidate()


async def heartbeat(name: str) -> None:
    """'I'm alive' for the owner dashboard's system card (kept 90 s)."""
    import time

    with contextlib.suppress(Exception):
        await redis().set(f"vendii:hb:{name}", str(int(time.time())), ex=90)
