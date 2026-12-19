"""Mediation fees: one rule for every country

Revision ID: 0045
Revises: 0044
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlfile  # noqa: E402

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sqlfile.run("0045_mediation_global_fee.sql")


def downgrade() -> None:
    raise NotImplementedError("forward-only migrations: write a new revision to undo")
