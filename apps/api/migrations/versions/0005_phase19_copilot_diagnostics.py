"""Phase 19 Copilot conversation focus state and turn diagnostics persistence.

Revision ID: 0005_phase19_copilot_diagnostics
Revises: 0004_phase18_copilot
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase19_copilot_diagnostics"
down_revision: str | Sequence[str] | None = "0004_phase18_copilot"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("copilot_conversations") as batch_op:
        batch_op.add_column(
            sa.Column("focus_state_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )

    with op.batch_alter_table("copilot_messages") as batch_op:
        batch_op.add_column(
            sa.Column("diagnostics_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )


def downgrade() -> None:
    with op.batch_alter_table("copilot_messages") as batch_op:
        batch_op.drop_column("diagnostics_json")

    with op.batch_alter_table("copilot_conversations") as batch_op:
        batch_op.drop_column("focus_state_json")
