"""Database access: one async engine, explicit transactions, SQL-first repositories.

The schema is SQL-first (migrations/sql), so repositories use SQLAlchemy Core `text()` with
bound parameters instead of an ORM mirror of 116 tables. Two rules for every query:

* Bind values only via `:name`. For casts write CAST(:x AS jsonb) — `:x::jsonb` is NOT a bind.
* Never format user input into SQL. Dynamic fragments (sort columns, filter shapes) come from
  whitelists in code.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any

import orjson
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from vendii.config import Settings
from vendii.core.context import RequestContext

_engine: AsyncEngine | None = None


def _json_dumps(obj: Any) -> str:
    out: str = orjson.dumps(obj, option=orjson.OPT_NON_STR_KEYS).decode()
    return out


def init_engine(settings: Settings) -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            json_serializer=_json_dumps,
            json_deserializer=orjson.loads,
            connect_args={
                "server_settings": {
                    "application_name": settings.service_name,
                    "statement_timeout": str(settings.db_statement_timeout_ms),
                    "idle_in_transaction_session_timeout": "15000",
                },
            },
        )
    return _engine


def engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("database engine not initialised; call init_engine() at startup")
    return _engine


async def dispose_engine() -> None:
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None


@asynccontextmanager
async def transaction(ctx: RequestContext | None = None) -> AsyncIterator[AsyncConnection]:
    """One unit of work. Sets the request context for triggers (migration 0003, section 1)."""
    async with engine().begin() as conn:
        if ctx is not None:
            await conn.execute(
                text(
                    "SELECT set_config('vendii.actor_user_id', :u, true),"
                    "       set_config('vendii.actor_account_id', :a, true),"
                    "       set_config('vendii.actor_kind', :k, true),"
                    "       set_config('vendii.trace_id', :t, true)"
                ),
                {
                    "u": str(ctx.actor.user_id or ""),
                    "a": str(ctx.actor.account_id or ""),
                    "k": ctx.actor.kind,
                    "t": ctx.trace_id,
                },
            )
        yield conn


@asynccontextmanager
async def read_only() -> AsyncIterator[AsyncConnection]:
    async with engine().connect() as conn:
        await conn.execute(text("SET TRANSACTION READ ONLY"))
        yield conn
        await conn.rollback()


# --- small helpers -------------------------------------------------------------------------------


def jsonb(value: Any) -> str:
    """Serialise for CAST(:x AS jsonb)."""
    return _json_dumps(value)


async def fetch_one(conn: AsyncConnection, sql: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    row = (await conn.execute(text(sql), dict(params or {}))).mappings().first()
    return dict(row) if row else None


async def fetch_all(
    conn: AsyncConnection, sql: str, params: Mapping[str, Any] | None = None
) -> list[dict[str, Any]]:
    return [dict(r) for r in (await conn.execute(text(sql), dict(params or {}))).mappings().all()]


async def fetch_val(conn: AsyncConnection, sql: str, params: Mapping[str, Any] | None = None) -> Any:
    return (await conn.execute(text(sql), dict(params or {}))).scalar()


async def execute(conn: AsyncConnection, sql: str, params: Mapping[str, Any] | None = None) -> int:
    result = await conn.execute(text(sql), dict(params or {}))
    return result.rowcount or 0


def uuids(values: Sequence[uuid.UUID | str]) -> list[str]:
    return [str(v) for v in values]
