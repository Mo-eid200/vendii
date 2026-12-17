"""Agency tools: listing feeds, leads, team

Revision ID: 0033
Revises: 0032
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlfile  # noqa: E402

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sqlfile.run("0033_agency_tools.sql")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations: write a new revision to undo")
