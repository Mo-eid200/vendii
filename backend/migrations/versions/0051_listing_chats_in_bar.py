"""Listing chats open in the messages bar

Revision ID: 0051
Revises: 0050
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlfile  # noqa: E402

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sqlfile.run("0051_listing_chats_in_bar.sql")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations: write a new revision to undo")
