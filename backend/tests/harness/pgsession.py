"""Run the real service code against PostgreSQL without a Python driver.

For sandboxes where asyncpg/SQLAlchemy cannot be installed: stubs the driver-level modules,
then routes vendii.core.db's helpers through one persistent `psql` session. Each test runs in a
transaction that is rolled back; service-level transactions become savepoints, so error paths
behave like production (a failed statement rolls back only its own unit of work).

CI with the full dependency set does not need this — the same tests can run on asyncpg.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import types
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Any

DB = os.environ.get("VENDII_SQLTEST_DB", "vendii_sqltest")
END = "__VENDII_END__"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


# --- stubs for modules that are not installable here ----------------------------------------------------

class DBAPIError(Exception):
    def __init__(self, orig: Any):
        super().__init__(str(orig))
        self.orig = orig


class PgError(Exception):
    def __init__(self, sqlstate: str, message: str):
        super().__init__(message)
        self.sqlstate = sqlstate


def install_stubs() -> None:
    if "sqlalchemy" not in sys.modules:
        sa = types.ModuleType("sqlalchemy")
        sa.text = lambda s: s  # type: ignore[attr-defined]
        exc = types.ModuleType("sqlalchemy.exc")
        exc.DBAPIError = DBAPIError  # type: ignore[attr-defined]
        ext = types.ModuleType("sqlalchemy.ext")
        aio = types.ModuleType("sqlalchemy.ext.asyncio")
        aio.AsyncConnection = object  # type: ignore[attr-defined]
        aio.AsyncEngine = object  # type: ignore[attr-defined]
        aio.create_async_engine = lambda *a, **k: None  # type: ignore[attr-defined]
        sys.modules.update({"sqlalchemy": sa, "sqlalchemy.exc": exc, "sqlalchemy.ext": ext, "sqlalchemy.ext.asyncio": aio})
    if "orjson" not in sys.modules:
        oj = types.ModuleType("orjson")
        oj.OPT_NON_STR_KEYS = 0  # type: ignore[attr-defined]
        oj.JSONDecodeError = json.JSONDecodeError  # type: ignore[attr-defined]
        oj.dumps = lambda o, option=0, default=None: json.dumps(o, default=default or str).encode()  # type: ignore[attr-defined]
        oj.loads = json.loads  # type: ignore[attr-defined]
        sys.modules["orjson"] = oj
    if "redis" not in sys.modules:
        r = types.ModuleType("redis")
        ra = types.ModuleType("redis.asyncio")
        ra.Redis = object  # type: ignore[attr-defined]
        rx = types.ModuleType("redis.exceptions")  # the worker module imports it (the media pipeline runs through it)
        rx.ResponseError = Exception  # type: ignore[attr-defined]
        sys.modules.update({"redis": r, "redis.asyncio": ra, "redis.exceptions": rx})
    if "pydantic_settings" not in sys.modules:
        from pydantic import BaseModel

        ps = types.ModuleType("pydantic_settings")
        ps.BaseSettings = BaseModel  # type: ignore[attr-defined]
        ps.SettingsConfigDict = dict  # type: ignore[attr-defined]
        ps.NoDecode = object()  # type: ignore[attr-defined]  # marker only
        sys.modules["pydantic_settings"] = ps
    try:
        import httpx  # noqa: F401
    except ImportError:  # only the network-facing helpers need it; tests never call out
        hx = types.ModuleType("httpx")
        hx.AsyncClient = object  # type: ignore[attr-defined]
        hx.HTTPError = Exception  # type: ignore[attr-defined]
        hx.Timeout = lambda *a, **k: None  # type: ignore[attr-defined]
        sys.modules["httpx"] = hx
    try:
        import email_validator  # noqa: F401
    except ImportError:  # EmailStr needs it; a minimal stand-in keeps schemas importable in tests
        import pydantic.networks as pn

        ev = types.ModuleType("email_validator")

        class EmailNotValidError(ValueError):
            pass

        def validate_email(email: str, check_deliverability: bool = False):
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise EmailNotValidError("bad email")
            return types.SimpleNamespace(normalized=email, local_part=email.split("@")[0])

        ev.EmailNotValidError = EmailNotValidError  # type: ignore[attr-defined]
        ev.validate_email = validate_email  # type: ignore[attr-defined]
        sys.modules["email_validator"] = ev
        pn.email_validator = ev  # type: ignore[attr-defined]
        pn.import_email_validator = lambda: None  # type: ignore[attr-defined]
    if "structlog" not in sys.modules:
        try:
            import structlog  # noqa: F401
        except ImportError:
            import logging

            sl = types.ModuleType("structlog")
            sl.get_logger = lambda *a, **k: logging.getLogger("vendii")  # type: ignore[attr-defined]
            sl.configure = lambda *a, **k: None  # type: ignore[attr-defined]
            for sub in ("contextvars", "processors", "stdlib", "dev"):
                m = types.ModuleType(f"structlog.{sub}")
                m.__getattr__ = lambda name: (lambda *a, **k: None)  # type: ignore[attr-defined]
                setattr(sl, sub, m)
                sys.modules[f"structlog.{sub}"] = m
            sl.make_filtering_bound_logger = lambda *a, **k: object  # type: ignore[attr-defined]
            sl.PrintLoggerFactory = lambda *a, **k: None  # type: ignore[attr-defined]
            sys.modules["structlog"] = sl


# --- psql session -----------------------------------------------------------------------------------------

def _literal(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, Decimal)):
        return str(v)
    if isinstance(v, (list, tuple)):
        if not v:
            return "'{}'"  # untyped: Postgres infers the array type from context, like asyncpg does
        if all(isinstance(x, uuid.UUID) for x in v):
            return "ARRAY[" + ",".join(f"'{x}'" for x in v) + "]::uuid[]"
        return "ARRAY[" + ",".join(_literal(x) for x in v) + "]::text[]"
    if isinstance(v, bytes):
        return "'\\x" + v.hex() + "'::bytea"
    if isinstance(v, (datetime, date, uuid.UUID)):
        v = v.isoformat() if not isinstance(v, uuid.UUID) else str(v)
    return "'" + str(v).replace("'", "''") + "'"


def render(sql: str, params: dict[str, Any] | None) -> str:
    params = params or {}
    return re.sub(r"(?<![:\w]):(\w+)(?!:)", lambda m: _literal(params[m.group(1)]), sql)


def _revive(v: Any) -> Any:
    if isinstance(v, str) and v.startswith("\\x") and re.fullmatch(r"\\x(?:[0-9a-f]{2})+", v):
        return bytes.fromhex(v[2:])  # bytea comes back from json_agg as '\x…' hex
    if isinstance(v, str):
        if UUID_RE.match(v):
            return uuid.UUID(v)
        if TS_RE.match(v):
            try:
                return datetime.fromisoformat(v)
            except ValueError:
                return v
    if isinstance(v, list):
        return [_revive(x) for x in v]
    return v


class Session:
    def __init__(self) -> None:
        cmd = ["psql", "-X", "-q", "-A", "-t", "-d", DB, "-v", "ON_ERROR_STOP=0"]
        if os.geteuid() == 0:
            cmd = ["su", "postgres", "-c", " ".join(cmd)]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, bufsize=1)
        self._raw("\\set VERBOSITY verbose")
        self._sp = 0
        self.log: list[str] = []

    def _raw(self, text: str) -> list[str]:
        assert self.p.stdin and self.p.stdout
        self.p.stdin.write(text + "\n\\echo " + END + "\n")
        self.p.stdin.flush()
        lines = []
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("psql exited")
            if line.strip() == END:
                return lines
            lines.append(line.rstrip("\n"))

    def run(self, sql: str) -> Any:
        self.log.append(sql)
        lines = self._raw(sql.rstrip().rstrip(";") + ";")
        err = next((ln for ln in lines if "ERROR:" in ln), None)
        if err:
            m = re.search(r"ERROR:\s+([0-9A-Z]{5}):\s*(.*)", err)
            detail = " ".join(ln for ln in lines if "DETAIL:" in ln)
            raise DBAPIError(PgError(m.group(1) if m else "XX000", (m.group(2) if m else err) + " " + detail))
        body = "\n".join(ln for ln in lines if not ln.startswith(("NOTICE", "psql:", "WARNING")) and "NOTICE:" not in ln)
        return body.strip()

    def query(self, sql: str, params: dict[str, Any] | None) -> list[dict[str, Any]]:
        s = render(sql, params).strip()
        head = s.lstrip("(").split(None, 1)[0].upper()
        if head in {"INSERT", "UPDATE", "DELETE"}:
            if " RETURNING " not in s.upper():
                s += " RETURNING 1 AS _affected"
            wrapped = f"WITH _q AS ({s}) SELECT coalesce(json_agg(_q), '[]') FROM _q"
        else:
            wrapped = f"SELECT coalesce(json_agg(_q), '[]') FROM ({s}) _q"
        out = self.run(wrapped)
        rows = json.loads(out) if out else []
        return [{k: _revive(v) for k, v in r.items()} for r in rows]

    def begin(self) -> None:
        self.run("BEGIN")

    def rollback(self) -> None:
        self.run("ROLLBACK")

    @asynccontextmanager
    async def savepoint(self):  # type: ignore[no-untyped-def]
        self._sp += 1
        name = f"sp{self._sp}"
        self.run(f"SAVEPOINT {name}")
        try:
            yield self
        except BaseException:
            self.run(f"ROLLBACK TO SAVEPOINT {name}")
            raise
        else:
            self.run(f"RELEASE SAVEPOINT {name}")

    def begin_nested(self):  # type: ignore[no-untyped-def]  # SQLAlchemy-compatible name
        return self.savepoint()

    def close(self) -> None:
        if self.p.stdin:
            self.p.stdin.close()
        self.p.wait(timeout=10)


def patch_db(session: Session) -> None:
    """Point vendii.core.db at the psql session."""
    from vendii.core import db

    async def fetch_all(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return session.query(sql, params)

    async def fetch_one(conn: Any, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        rows = session.query(sql, params)
        return rows[0] if rows else None

    async def fetch_val(conn: Any, sql: str, params: dict[str, Any] | None = None) -> Any:
        rows = session.query(sql, params)
        return next(iter(rows[0].values())) if rows else None

    async def execute(conn: Any, sql: str, params: dict[str, Any] | None = None) -> int:
        return len(session.query(sql, params))

    @asynccontextmanager
    async def transaction(ctx: Any = None):  # type: ignore[no-untyped-def]
        async with session.savepoint():
            if ctx is not None:
                session.run(render("SELECT set_config('vendii.actor_user_id', :u, true), "
                                   "set_config('vendii.actor_kind', :k, true)",
                                   {"u": str(ctx.actor.user_id or ""), "k": ctx.actor.kind}))
            yield session

    @asynccontextmanager
    async def read_only():  # type: ignore[no-untyped-def]
        yield session

    db.fetch_all, db.fetch_one, db.fetch_val, db.execute = fetch_all, fetch_one, fetch_val, execute  # type: ignore[assignment]
    db.transaction, db.read_only = transaction, read_only  # type: ignore[assignment]

    class _Engine:  # workers use db.engine().begin()
        def begin(self):  # type: ignore[no-untyped-def]
            return transaction(None)

    db.engine = lambda: _Engine()  # type: ignore[assignment]


def available() -> bool:
    try:
        cmd = ["psql", "-X", "-tAc", "select 1", "-d", DB]
        if os.geteuid() == 0:
            cmd = ["su", "postgres", "-c", " ".join(f"'{c}'" for c in cmd)]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip() == "1"
    except (OSError, subprocess.SubprocessError):
        return False
