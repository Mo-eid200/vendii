"""Listing codes (VH-482913) and listings live at once unless they look copied

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlfile  # noqa: E402

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sqlfile.run("0023_listing_codes_autopublish.sql")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations: write a new revision to undo")
