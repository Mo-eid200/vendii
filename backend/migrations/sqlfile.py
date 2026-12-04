"""Run a .sql file through the raw DBAPI cursor.

Not via sa.text(): it would treat ':0' inside JSON literals as bind parameters. psycopg 3 with no
parameters sends the script as-is, multiple statements included.
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

SQL_DIR = Path(__file__).parent / "sql"


def run(name: str) -> None:
    sql = (SQL_DIR / name).read_text(encoding="utf-8")
    dbapi = op.get_bind().connection.dbapi_connection
    with dbapi.cursor() as cur:  # type: ignore[union-attr]
        cur.execute(sql)
