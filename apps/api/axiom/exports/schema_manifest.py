"""Published versioned JSON Schema and database-ready relational catalog for AXIOM exports."""

from __future__ import annotations

from typing import Any

from axiom.exports.export_models import (
    EXPORT_SCHEMA_ID,
    EXPORT_SCHEMA_VERSION,
    DatabaseReadyTables,
)

DATABASE_READY_TABLE_SPECS: dict[str, dict[str, Any]] = {
    "tenders": {
        "primary_key": "tender_id",
        "foreign_keys": ["workspace_id"],
        "description": "Top-level tender pack identity and lifecycle metadata.",
    },
    "pump_types": {
        "primary_key": "pump_type_id",
        "foreign_keys": ["tender_id", "pump_id"],
        "description": "Discovered pump type and family classifications per entity.",
    },
    "pump_applications": {
        "primary_key": "application_id",
        "foreign_keys": ["tender_id", "pump_id"],
        "description": "Process services and explicit equipment lifecycle classes (new/existing/dismantle/spare).",
    },
    "requested_quantities": {
        "primary_key": "quantity_id",
        "foreign_keys": ["tender_id", "pump_id"],
        "description": "Reconciled supply counts distinguishing duty/standby vs existing/dismantled mentions.",
    },
    "technical_parameters": {
        "primary_key": "requirement_id",
        "foreign_keys": ["tender_id", "entity_id"],
        "description": "Extracted requirement assertions preserving original wording and observation flags.",
    },
    "measurement_dimensions": {
        "primary_key": "dimension_id",
        "foreign_keys": ["requirement_id", "tender_id"],
        "description": "Canonical engineering physical dimensions (flow, head, power, pressure, viscosity, temp).",
    },
    "normalized_values": {
        "primary_key": "value_id",
        "foreign_keys": ["requirement_id", "tender_id"],
        "description": "Pint/Decimal canonical numeric values paired immutably with raw source values/units.",
    },
    "operating_conditions": {
        "primary_key": "condition_id",
        "foreign_keys": ["tender_id", "entity_id"],
        "description": "Operating point specs separated cleanly from site/field environmental observations.",
    },
    "materials": {
        "primary_key": "material_id",
        "foreign_keys": ["tender_id", "entity_id", "source_requirement_id"],
        "description": "Extracted pump metallurgy and construction component requirements.",
    },
    "standards": {
        "primary_key": "standard_id",
        "foreign_keys": ["tender_id", "entity_id", "source_requirement_id"],
        "description": "Normalized API/ISO/EN/IEC/ATEX design and test standard references.",
    },
    "commercial_conditions": {
        "primary_key": "condition_id",
        "foreign_keys": ["tender_id"],
        "description": "Commercial/eligibility clauses with AST logic trees, criticality, and 3-valued status.",
    },
    "evidence": {
        "primary_key": "evidence_id",
        "foreign_keys": ["tender_id", "requirement_id", "fragment_id", "document_id"],
        "description": "Claim-to-fragment verbatim provenance spans with authority rank.",
    },
    "revisions": {
        "primary_key": "revision_id",
        "foreign_keys": ["tender_id", "requirement_id", "source_document_id"],
        "description": "Addendum/corrigendum deltas tracing requirement changes across tender revisions.",
    },
}


def get_export_schema_manifest(*, root_model_cls: type[Any] | None = None) -> dict[str, Any]:
    """Return the complete versioned JSON Schema + normalized warehouse contract."""
    if root_model_cls is None:
        from axiom.api.schemas import TenderJsonExportResponse

        root_model_cls = TenderJsonExportResponse

    from axiom.exports.export_validator import REQUIRED_EXCEL_WORKSHEETS

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": EXPORT_SCHEMA_ID,
        "schema_id": EXPORT_SCHEMA_ID,
        "schema_version": EXPORT_SCHEMA_VERSION,
        "title": "AXIOM Structured Tender & Market-Ready Export Schema",
        "description": (
            "Published stable contract separating extracted facts, normalized Pint/Decimal units, "
            "derived engineering proofs, hypothetical counterfactual boundaries, and 13 flat relational tables."
        ),
        "guaranteed_invariants": [
            "original_value and original_wording are preserved immutably alongside normalized_value_decimal/normalized_unit",
            "extracted_facts are explicitly separated from derived_calculations (origin_kind='engineering_calculation') and hypothetical_scenarios",
            "database_ready_tables uses fixed snake_case field names across all 13 downstream relational tables",
            "unresolved and missing items are explicitly preserved as 'not_stated'/'unresolved'/'unknown'/'unreadable'",
        ],
        "database_ready_table_catalog": DATABASE_READY_TABLE_SPECS,
        "database_ready_tables_schema": DatabaseReadyTables.model_json_schema(),
        "json_schema": root_model_cls.model_json_schema(),
        "required_excel_worksheets": list(REQUIRED_EXCEL_WORKSHEETS),
        "printable_report_sections": [
            "Tender Overview",
            "Key Deadlines",
            "Requested Pumps",
            "Effective Requirements",
            "Critical Conditions",
            "Engineering Concerns & Unresolved Findings",
            "Source References",
            "Outstanding Questions",
            "Unresolved Information",
            "Processing Limitations",
        ],
    }
