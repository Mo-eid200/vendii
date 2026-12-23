"""The outbox relay's LISTEN connection on a real PostgreSQL, with both drivers.

asyncpg can LISTEN; psycopg's async connection has no listener callbacks, so the relay falls back to polling.
Either way the connection must go back to the pool the async way: a sync close from async code made the pool
log MissingGreenlet tracebacks on every worker start (seen in production on Dec 23, 2026).

Each case runs in a fresh interpreter, because other test modules replace SQLAlchemy with stubs for the psql
harness, and this one needs the real driver stack."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

BACKEND = Path(__file__).resolve().parents[2]

SCRIPT = r'''
import asyncio, json, logging, sys
from sqlalchemy.ext.asyncio import create_async_engine
from vendii.core import db
from vendii.workers import relay

url = sys.argv[1]
errors, started = [], []

class Catch(logging.Handler):
    def emit(self, record):
        errors.append(record.getMessage()[:200])

logging.getLogger("sqlalchemy").addHandler(Catch(level=logging.ERROR))

async def no_heartbeat(name):
    return None

async def nothing_to_send():
    return 0

def capture(event, **kw):
    if event == "relay_started":
        started.append(bool(kw.get("listen")))

relay.heartbeat, relay.relay_once = no_heartbeat, nothing_to_send
relay.log.info = capture

async def main():
    engine = create_async_engine(url, pool_size=2, pool_pre_ping=True)
    try:
        async with engine.connect():
            pass
    except Exception as e:
        print(json.dumps({"unreachable": str(e)[:200]}))
        return
    db._engine = engine
    stop = asyncio.Event()
    task = asyncio.create_task(relay.run_relay(stop))
    await asyncio.sleep(0.3)
    stop.set()
    await asyncio.wait_for(task, timeout=5)
    out = engine.pool.checkedout()
    await engine.dispose()
    print(json.dumps({"started": started, "checked_out": out, "errors": errors}))

asyncio.run(main())
'''


def _url(driver: str) -> str:
    user, password = os.environ.get("PGUSER", ""), os.environ.get("PGPASSWORD", "")
    auth = f"{quote(user)}:{quote(password)}@" if user and password else (f"{quote(user)}@" if user else "")
    host, port = os.environ.get("PGHOST", "/var/run/postgresql"), os.environ.get("PGPORT", "5432")
    if host.startswith("/"):
        return f"postgresql+{driver}://{auth}/{pgsession.DB}?host={quote(host)}"
    return f"postgresql+{driver}://{auth}{host}:{port}/{pgsession.DB}"


@pytest.mark.parametrize(("driver", "listens"), [("asyncpg", True), ("psycopg", False)])
def test_relay_listen_connection_closes_cleanly(driver: str, listens: bool) -> None:
    env = {**os.environ, "PYTHONPATH": str(BACKEND / "src")}
    run = subprocess.run([sys.executable, "-c", SCRIPT, _url(driver)], capture_output=True, text=True, timeout=60,
                         cwd=BACKEND, env=env)
    assert run.returncode == 0, run.stderr[-2000:]
    result = json.loads(run.stdout.strip().splitlines()[-1])
    if "unreachable" in result:  # locally as root, peer auth only lets psql in through `su postgres`
        pytest.skip(f"this process can't connect to the test database directly: {result['unreachable']}")
    assert result["started"] == [listens]
    assert result["checked_out"] == 0, "the LISTEN connection went back to the pool"
    assert result["errors"] == [], result["errors"]
