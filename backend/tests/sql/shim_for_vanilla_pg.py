"""Rewrite VENDII migrations so they run on a vanilla PostgreSQL 16 without PostGIS / pgvector.

Only used by CI-less local smoke tests (`make sql-test-vanilla`). The real stack (docker compose)
uses the vendii-postgres image, which ships both extensions, and never needs this shim.

    python shim_for_vanilla_pg.py 0001_foundation.sql > /tmp/0001.sql
"""

from __future__ import annotations

import re
import sys

GEO_INDEXES = {
    "ix_locations_centroid",
    "ix_locations_boundary",
    "ix_poi_point",
    "ix_listings_point",
    "ix_sd_point",
}


def shim(sql: str) -> str:
    sql = re.sub(r"^CREATE EXTENSION IF NOT EXISTS (postgis|vector);\n", "", sql, flags=re.M)
    sql = re.sub(r"geography\((Point|MultiPolygon), 4326\)", "bytea", sql)
    sql = re.sub(r"vector\(1024\)", "real[]", sql)
    # Drop spatial GiST and HNSW indexes (statement may span two lines).
    out: list[str] = []
    skip = False
    for line in sql.splitlines(keepends=True):
        if skip:
            skip = not line.rstrip().endswith(";")
            continue
        m = re.match(r"CREATE INDEX (\w+) ", line)
        if m and (m.group(1) in GEO_INDEXES or "USING hnsw" in line):
            skip = not line.rstrip().endswith(";")
            continue
        out.append(line)
    return "".join(out)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        with open(path, encoding="utf-8") as fh:
            sys.stdout.write(shim(fh.read()))
