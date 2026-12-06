"""Phase 17 Universal AI Gateway routing, usage tracking, and health persistence tables.

Revision ID: 0003_phase17_ai_gateway
Revises: 0002_phase12_security_privacy
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phase17_ai_gateway"
down_revision: str | Sequence[str] | None = "0002_phase12_security_privacy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_routing_configs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("preset_profile", sa.String(length=32), nullable=False),
        sa.Column("ai_mode", sa.String(length=32), nullable=False),
        sa.Column("allow_cloud_processing", sa.Boolean(), nullable=False),
        sa.Column("allow_paid_models", sa.Boolean(), nullable=False),
        sa.Column("allow_paid_fallback", sa.Boolean(), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("consent_json", sa.JSON(), nullable=False),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", name="uq_ai_routing_ws"),
    )
    op.create_index("ix_ai_routing_configs_workspace_id", "ai_routing_configs", ["workspace_id"])

    op.create_table(
        "ai_usage_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=True),
        sa.Column("processing_job_id", sa.String(length=36), nullable=True),
        sa.Column("task_type", sa.String(length=64), nullable=False),
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=False),
        sa.Column("protocol", sa.String(length=32), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("actual_cost_usd", sa.Float(), nullable=True),
        sa.Column("pricing_status", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("cache_hit", sa.Boolean(), nullable=False),
        sa.Column("fallback_from_provider", sa.String(length=32), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["processing_job_id"], ["processing_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_usage_records_workspace_id", "ai_usage_records", ["workspace_id"])
    op.create_index("ix_ai_usage_records_tender_pack_id", "ai_usage_records", ["tender_pack_id"])
    op.create_index("ix_ai_usage_records_processing_job_id", "ai_usage_records", ["processing_job_id"])
    op.create_index("ix_ai_usage_records_task_type", "ai_usage_records", ["task_type"])
    op.create_index("ix_ai_usage_records_provider_id", "ai_usage_records", ["provider_id"])
    op.create_index("ix_ai_usage_ws_created", "ai_usage_records", ["workspace_id", "created_at"])
    op.create_index("ix_ai_usage_pack_provider", "ai_usage_records", ["tender_pack_id", "provider_id"])

    op.create_table(
        "ai_provider_health",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=False),
        sa.Column("health_state", sa.String(length=32), nullable=False),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_latency_ms", sa.Float(), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "provider_id", "model_id", name="uq_ai_health_ws_prov_model"),
    )
    op.create_index("ix_ai_provider_health_workspace_id", "ai_provider_health", ["workspace_id"])
    op.create_index("ix_ai_provider_health_provider_id", "ai_provider_health", ["provider_id"])


def downgrade() -> None:
    op.drop_table("ai_provider_health")
    op.drop_table("ai_usage_records")
    op.drop_table("ai_routing_configs")
