"""Initial AXIOM 16-table foundation schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("auth_subject", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("auth_subject"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("owner_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspaces_owner_user_id", "workspaces", ["owner_user_id"], unique=False)
    op.create_index("ix_workspaces_slug", "workspaces", ["slug"], unique=True)

    op.create_table(
        "tender_packs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("tender_reference", sa.String(length=128), nullable=True),
        sa.Column("client_name", sa.String(length=255), nullable=True),
        sa.Column("currency", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=48), nullable=False),
        sa.Column("processing_profile", sa.String(length=24), nullable=False),
        sa.Column("content_digest", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tender_packs_tender_reference", "tender_packs", ["tender_reference"])
    op.create_index("ix_tender_packs_workspace_id", "tender_packs", ["workspace_id"])
    op.create_index("ix_tender_packs_ws_status", "tender_packs", ["workspace_id", "status"])

    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("sanitized_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("detected_type", sa.String(length=48), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("document_role", sa.String(length=48), nullable=False),
        sa.Column("authority_rank", sa.Integer(), nullable=False),
        sa.Column("version_label", sa.String(length=64), nullable=False),
        sa.Column("supersedes_document_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["supersedes_document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
        sa.UniqueConstraint("tender_pack_id", "storage_key", name="uq_doc_pack_storage_key"),
    )
    op.create_index("ix_documents_sha256", "documents", ["sha256"])
    op.create_index("ix_documents_tender_pack_id", "documents", ["tender_pack_id"])
    op.create_index("ix_documents_workspace_id", "documents", ["workspace_id"])
    op.create_index("ix_documents_ws_pack", "documents", ["workspace_id", "tender_pack_id"])

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("profile", sa.String(length=24), nullable=False),
        sa.Column("trigger_type", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_stage", sa.String(length=48), nullable=False),
        sa.Column("progress_pct", sa.Float(), nullable=False),
        sa.Column("worker_id", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("telemetry_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_jobs_ws_pack_status", "processing_jobs", ["workspace_id", "tender_pack_id", "status"])
    op.create_index("ix_processing_jobs_tender_pack_id", "processing_jobs", ["tender_pack_id"])
    op.create_index("ix_processing_jobs_workspace_id", "processing_jobs", ["workspace_id"])

    op.create_table(
        "document_fragments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("sheet_name", sa.String(length=128), nullable=True),
        sa.Column("section_path", sa.String(length=255), nullable=True),
        sa.Column("clause_ref", sa.String(length=128), nullable=True),
        sa.Column("cell_ref", sa.String(length=64), nullable=True),
        sa.Column("fragment_type", sa.String(length=32), nullable=False),
        sa.Column("bbox_json", sa.JSON(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("disposition", sa.String(length=48), nullable=False),
        sa.Column("coverage_ratio", sa.Float(), nullable=False),
        sa.Column("uncovered_spans_json", sa.JSON(), nullable=False),
        sa.Column("security_flags_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_document_fragments_document_id", "document_fragments", ["document_id"])
    op.create_index("ix_document_fragments_sha256", "document_fragments", ["sha256"])
    op.create_index("ix_document_fragments_tender_pack_id", "document_fragments", ["tender_pack_id"])
    op.create_index("ix_document_fragments_workspace_id", "document_fragments", ["workspace_id"])
    op.create_index("ix_fragments_doc_page", "document_fragments", ["document_id", "page_number"])
    op.create_index(
        "ix_fragments_ws_pack_disp",
        "document_fragments",
        ["workspace_id", "tender_pack_id", "disposition"],
    )

    op.create_table(
        "pump_entities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("primary_tag", sa.String(length=128), nullable=False),
        sa.Column("service_name", sa.String(length=255), nullable=True),
        sa.Column("aliases_json", sa.JSON(), nullable=False),
        sa.Column("pump_type", sa.String(length=128), nullable=True),
        sa.Column("quantity_requested", sa.Integer(), nullable=True),
        sa.Column("quantity_raw", sa.String(length=128), nullable=True),
        sa.Column("lifecycle_class", sa.String(length=32), nullable=False),
        sa.Column("lifecycle_rationale", sa.Text(), nullable=True),
        sa.Column("parent_entity_id", sa.String(length=36), nullable=True),
        sa.Column("completeness_status", sa.String(length=32), nullable=False),
        sa.Column("attributes_summary_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["parent_entity_id"], ["pump_entities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tender_pack_id", "primary_tag", name="uq_pump_entity_pack_tag"),
    )
    op.create_index("ix_pump_entities_tender_pack_id", "pump_entities", ["tender_pack_id"])
    op.create_index("ix_pump_entities_workspace_id", "pump_entities", ["workspace_id"])
    op.create_index("ix_pump_entities_ws_lifecycle", "pump_entities", ["workspace_id", "lifecycle_class"])

    op.create_table(
        "requirements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=True),
        sa.Column("domain", sa.String(length=32), nullable=False),
        sa.Column("parameter_key", sa.String(length=128), nullable=False),
        sa.Column("parameter_label", sa.String(length=255), nullable=False),
        sa.Column("original_value", sa.Text(), nullable=False),
        sa.Column("original_unit", sa.String(length=64), nullable=True),
        sa.Column("original_wording", sa.Text(), nullable=False),
        sa.Column("normalized_value_decimal", sa.String(length=64), nullable=True),
        sa.Column("normalized_value_float", sa.Float(), nullable=True),
        sa.Column("normalized_unit", sa.String(length=64), nullable=True),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("comparator", sa.String(length=24), nullable=False),
        sa.Column("modality", sa.String(length=24), nullable=False),
        sa.Column("logic_group_json", sa.JSON(), nullable=False),
        sa.Column("effective_status", sa.String(length=32), nullable=False),
        sa.Column("current_revision_num", sa.Integer(), nullable=False),
        sa.Column("semantic_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("extraction_method", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["entity_id"], ["pump_entities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_req_entity_param", "requirements", ["entity_id", "parameter_key"])
    op.create_index(
        "ix_req_ws_pack_status",
        "requirements",
        ["workspace_id", "tender_pack_id", "effective_status"],
    )
    op.create_index("ix_requirements_domain", "requirements", ["domain"])
    op.create_index("ix_requirements_entity_id", "requirements", ["entity_id"])
    op.create_index("ix_requirements_parameter_key", "requirements", ["parameter_key"])
    op.create_index("ix_requirements_semantic_fingerprint", "requirements", ["semantic_fingerprint"])
    op.create_index("ix_requirements_tender_pack_id", "requirements", ["tender_pack_id"])
    op.create_index("ix_requirements_workspace_id", "requirements", ["workspace_id"])

    op.create_table(
        "evidence_references",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), nullable=False),
        sa.Column("fragment_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("link_role", sa.String(length=32), nullable=False),
        sa.Column("span_start", sa.Integer(), nullable=True),
        sa.Column("span_end", sa.Integer(), nullable=True),
        sa.Column("quoted_excerpt", sa.Text(), nullable=False),
        sa.Column("authority_rank", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fragment_id"], ["document_fragments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("requirement_id", "fragment_id", "link_role", name="uq_evidence_req_frag_role"),
    )
    op.create_index("ix_evidence_references_document_id", "evidence_references", ["document_id"])
    op.create_index("ix_evidence_references_fragment_id", "evidence_references", ["fragment_id"])
    op.create_index("ix_evidence_references_requirement_id", "evidence_references", ["requirement_id"])
    op.create_index("ix_evidence_references_tender_pack_id", "evidence_references", ["tender_pack_id"])
    op.create_index("ix_evidence_references_workspace_id", "evidence_references", ["workspace_id"])

    op.create_table(
        "requirement_revisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), nullable=False),
        sa.Column("revision_num", sa.Integer(), nullable=False),
        sa.Column("source_document_id", sa.String(length=36), nullable=False),
        sa.Column("source_fragment_id", sa.String(length=36), nullable=True),
        sa.Column("change_type", sa.String(length=32), nullable=False),
        sa.Column("previous_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=False),
        sa.Column("change_rationale", sa.Text(), nullable=False),
        sa.Column("effective_date_str", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_fragment_id"], ["document_fragments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("requirement_id", "revision_num", name="uq_req_revision_num"),
    )
    op.create_index("ix_requirement_revisions_requirement_id", "requirement_revisions", ["requirement_id"])
    op.create_index("ix_requirement_revisions_workspace_id", "requirement_revisions", ["workspace_id"])

    op.create_table(
        "relationships",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.String(length=36), nullable=False),
        sa.Column("relation_type", sa.String(length=48), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rel_ws_pack_type", "relationships", ["workspace_id", "tender_pack_id", "relation_type"])
    op.create_index("ix_relationships_source_id", "relationships", ["source_id"])
    op.create_index("ix_relationships_target_id", "relationships", ["target_id"])
    op.create_index("ix_relationships_tender_pack_id", "relationships", ["tender_pack_id"])
    op.create_index("ix_relationships_workspace_id", "relationships", ["workspace_id"])

    op.create_table(
        "validation_findings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=True),
        sa.Column("requirement_id", sa.String(length=36), nullable=True),
        sa.Column("finding_type", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=24), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.String(length=36), nullable=False),
        sa.Column("involved_ids_json", sa.JSON(), nullable=False),
        sa.Column("minimal_unsat_core_json", sa.JSON(), nullable=False),
        sa.Column("inputs_json", sa.JSON(), nullable=False),
        sa.Column("assumptions_json", sa.JSON(), nullable=False),
        sa.Column("results_json", sa.JSON(), nullable=False),
        sa.Column("resolution_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["entity_id"], ["pump_entities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_findings_ws_pack_sev", "validation_findings", ["workspace_id", "tender_pack_id", "severity"])
    op.create_index("ix_validation_findings_tender_pack_id", "validation_findings", ["tender_pack_id"])
    op.create_index("ix_validation_findings_workspace_id", "validation_findings", ["workspace_id"])

    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("entry_type", sa.String(length=48), nullable=False),
        sa.Column("fragment_id", sa.String(length=36), nullable=True),
        sa.Column("requirement_id", sa.String(length=36), nullable=True),
        sa.Column("disposition", sa.String(length=48), nullable=False),
        sa.Column("debit_account", sa.String(length=64), nullable=False),
        sa.Column("credit_account", sa.String(length=64), nullable=False),
        sa.Column("amount_units", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["fragment_id"], ["document_fragments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ledger_entries_tender_pack_id", "ledger_entries", ["tender_pack_id"])
    op.create_index("ix_ledger_entries_workspace_id", "ledger_entries", ["workspace_id"])
    op.create_index("ix_ledger_ws_pack_type", "ledger_entries", ["workspace_id", "tender_pack_id", "entry_type"])

    op.create_table(
        "processing_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("stage", sa.String(length=48), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=24), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["processing_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_proc_events_job_created", "processing_events", ["job_id", "created_at"])
    op.create_index("ix_processing_events_job_id", "processing_events", ["job_id"])
    op.create_index("ix_processing_events_tender_pack_id", "processing_events", ["tender_pack_id"])
    op.create_index("ix_processing_events_workspace_id", "processing_events", ["workspace_id"])

    op.create_table(
        "benchmark_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=True),
        sa.Column("benchmark_name", sa.String(length=128), nullable=False),
        sa.Column("profile", sa.String(length=24), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_benchmark_runs_tender_pack_id", "benchmark_runs", ["tender_pack_id"])
    op.create_index("ix_benchmark_runs_workspace_id", "benchmark_runs", ["workspace_id"])

    op.create_table(
        "human_review_decisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("tender_pack_id", sa.String(length=36), nullable=False),
        sa.Column("reviewer_user_id", sa.String(length=36), nullable=True),
        sa.Column("target_type", sa.String(length=48), nullable=False),
        sa.Column("target_id", sa.String(length=36), nullable=False),
        sa.Column("decision", sa.String(length=48), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("override_payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tender_pack_id"], ["tender_packs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_human_review_decisions_target_id", "human_review_decisions", ["target_id"])
    op.create_index("ix_human_review_decisions_tender_pack_id", "human_review_decisions", ["tender_pack_id"])
    op.create_index("ix_human_review_decisions_workspace_id", "human_review_decisions", ["workspace_id"])
    op.create_index("ix_human_review_ws_pack", "human_review_decisions", ["workspace_id", "tender_pack_id"])


def downgrade() -> None:
    for table in (
        "human_review_decisions",
        "benchmark_runs",
        "processing_events",
        "ledger_entries",
        "validation_findings",
        "relationships",
        "requirement_revisions",
        "evidence_references",
        "requirements",
        "pump_entities",
        "document_fragments",
        "processing_jobs",
        "documents",
        "tender_packs",
        "workspaces",
        "users",
    ):
        op.drop_table(table)
