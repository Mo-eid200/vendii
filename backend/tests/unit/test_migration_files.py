"""Every Alembic revision runs a SQL file that exists, and revisions form one unbroken chain."""

from __future__ import annotations

import re
from pathlib import Path

MIG = Path(__file__).resolve().parents[2] / "migrations"


def test_each_revision_points_to_a_real_sql_file_in_order() -> None:
    revs = sorted((MIG / "versions").glob("[0-9][0-9][0-9][0-9]_*.py"))
    assert revs
    prev = None
    for f in revs:
        src = f.read_text()
        rev_m = re.search(r"""^revision = ["'](\d+)["']""", src, re.M)
        down_m = re.search(r"""^down_revision = (None|["'](\d+)["'])""", src, re.M)
        assert rev_m and down_m, f"{f.name}: revision ids not found"
        rev, down = rev_m.group(1), down_m.group(2)
        assert f.name.startswith(rev), f"{f.name} declares revision {rev}"
        assert down == prev, f"{f.name}: down_revision {down} should be {prev}"
        for name in re.findall(r'sqlfile\.run\("([^"]+)"\)', src):
            assert (MIG / "sql" / name).is_file(), f"{f.name} runs missing {name}"
            assert name.startswith(rev), f"{f.name} runs {name} from another revision"
        prev = rev
