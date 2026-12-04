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
    wake = asyncio.Event()
    raw = await db.engine().raw_connection()
    driver = raw.driver_connection  # asyncpg.Connection
    assert driver is not None, "relay needs a live asyncpg connection"

    def _on_notify(*_: Any) -> None:
        wake.set()

    await driver.add_listener("vendii_outbox", _on_notify)
    log.info("relay_started")
    try:
        while not stop.is_set():
            sent = await relay_once()
            if sent == BATCH:
                continue  # backlog: keep draining
            wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), timeout=2.0)
    finally:
        await driver.remove_listener("vendii_outbox", _on_notify)
        raw.close()
