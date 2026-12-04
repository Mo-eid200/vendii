"""Transactional outbox + audit log writers.

`emit()` must be called with the SAME connection that performs the state change, so the event
exists if and only if the change committed. The relay worker (vendii.workers.outbox_relay)
publishes rows to Redis Streams.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext

FORBIDDEN_PAYLOAD_KEYS = frozenset({"reservation_amount", "reservation_amount_enc", "password", "password_hash"})


def _scrub_check(payload: dict[str, Any], path: str = "") -> None:
    for key, value in payload.items():
        if key in FORBIDDEN_PAYLOAD_KEYS:
            raise ValueError(f"refusing to emit secret field {path}{key} in an event")
        if isinstance(value, dict):
            _scrub_check(value, f"{path}{key}.")


async def emit(
    conn: AsyncConnection,
    ctx: RequestContext | None,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    payload: dict[str, Any] | None = None,
    version: int = 1,
) -> None:
    body = payload or {}
    _scrub_check(body)
    await db.execute(
        conn,
        """
        INSERT INTO core.outbox_events
          (event_type, event_version, aggregate_type, aggregate_id, actor_account_id, actor_kind, payload, trace_id)
        VALUES (:event_type, :version, :aggregate_type, :aggregate_id, :actor_account_id, :actor_kind,
                CAST(:payload AS jsonb), :trace_id)
        """,
        {
            "event_type": event_type,
            "version": version,
            "aggregate_type": aggregate_type,
            "aggregate_id": aggregate_id,
            "actor_account_id": ctx.actor.account_id if ctx else None,
            "actor_kind": ctx.actor.kind if ctx else "system",
            "payload": db.jsonb(body),
            "trace_id": ctx.trace_id if ctx else None,
        },
    )


async def audit(
    conn: AsyncConnection,
    ctx: RequestContext,
    *,
    action: str,
    target_type: str,
    target_id: uuid.UUID | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    await db.execute(
        conn,
        """
        INSERT INTO core.audit_log
          (actor_user_id, actor_account_id, on_behalf_of_account_id, actor_kind, action, target_type,
           target_id, before, after, ip_hash, user_agent, trace_id)
        VALUES (:uid, :aid, :obo, :kind, :action, :ttype, :tid,
                CAST(:before AS jsonb), CAST(:after AS jsonb), :ip, :ua, :trace)
        """,
        {
            "uid": ctx.actor.user_id,
            "aid": ctx.actor.account_id,
            "obo": ctx.actor.on_behalf_of_account_id,
            "kind": ctx.actor.kind,
            "action": action,
            "ttype": target_type,
            "tid": target_id,
            "before": db.jsonb(before) if before is not None else None,
            "after": db.jsonb(after) if after is not None else None,
            "ip": ctx.ip_hash,
            "ua": (ctx.user_agent or "")[:400] or None,
            "trace": ctx.trace_id,
        },
    )
