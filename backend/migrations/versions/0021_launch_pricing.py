"""Launch pricing v1: lower prices, social add-ons, launch discount

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlfile  # noqa: E402

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sqlfile.run("0021_launch_pricing.sql")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations: write a new revision to undo")
