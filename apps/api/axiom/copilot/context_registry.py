"""Semantic dashboard context definitions explaining metrics, formulas, units, and charts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.models import ChartDataContext, MetricDefinition, PageContext, TableContextSnapshot
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_semantic_dashboard_metrics(
    db: Session,
    *,
    workspace_id: str,
    tender: TenderPack | None,
    page_context: PageContext,
    revision_num: int,
) -> tuple[list[MetricDefinition], list[ChartDataContext], list[TableContextSnapshot]]:
    """Produce structured semantic metric definitions, chart underlying data, and table summaries."""
    metrics: list[MetricDefinition] = []
    charts: list[ChartDataContext] = []
    tables: list[TableContextSnapshot] = []
    now_iso = _now_iso()

    if tender is None:
        tender_rows = list(
            db.scalars(
                select(TenderPack)
                .where(TenderPack.workspace_id == workspace_id)
                .order_by(TenderPack.updated_at.desc())
                .limit(25)
            ).all()
        )
        t_ids = [t.id for t in tender_rows]
        new_pump_tags = (
            int(
                db.scalar(
                    select(func.count())
                    .select_from(PumpEntity)
                    .where(
                        PumpEntity.tender_pack_id.in_(t_ids),
                        PumpEntity.lifecycle_class == "new_equipment",
                    )
                )
                or 0
            )
            if t_ids
            else 0
        )
        new_pump_units = (
            int(
                db.scalar(
                    select(func.coalesce(func.sum(PumpEntity.quantity_requested), 0))
                    .where(
                        PumpEntity.tender_pack_id.in_(t_ids),
                        PumpEntity.lifecycle_class == "new_equipment",
                        PumpEntity.quantity_requested.is_not(None),
                    )
                )
                or 0
            )
            if t_ids
            else 0
        )
        open_critical = (
            int(
                db.scalar(
                    select(func.count())
                    .select_from(ValidationFinding)
                    .where(
                        ValidationFinding.tender_pack_id.in_(t_ids),
                        ValidationFinding.severity.in_(["critical", "high"]),
                        ValidationFinding.resolution_status == "open",
                    )
                )
                or 0
            )
            if t_ids
            else 0
        )
        metrics.extend(
            [
                MetricDefinition(
                    metric_id="ws.tender_count",
                    label="Authorized Tender Packs",
                    value=len(tender_rows),
                    unit="tenders",
                    calculation_method="COUNT(tender_packs WHERE workspace_id = caller.workspace_id)",
                    data_source="SQLite `tender_packs` table",
                    active_filters=page_context.active_filters,
                    computed_at=now_iso,
                    backend_query="GET /api/v1/dashboard",
                ),
                MetricDefinition(
                    metric_id="ws.requested_pump_units",
                    label="New Pumps Requested",
                    value=new_pump_units,
                    unit="units",
                    calculation_method=(
                        f"SUM(pump_entities.quantity_requested) across {new_pump_tags} consolidated tag(s) "
                        "strictly where lifecycle_class = 'new_equipment' (excluding existing, dismantled, installation-service, and spare counts)."
                    ),
                    data_source="SQLite `pump_entities` table",
                    active_filters=page_context.active_filters,
                    computed_at=now_iso,
                    backend_query="GET /api/v1/dashboard",
                ),
                MetricDefinition(
                    metric_id="ws.unresolved_critical_issues",
                    label="Unresolved Critical / High Findings",
                    value=open_critical,
                    unit="findings",
                    calculation_method="COUNT(validation_findings WHERE severity IN ('critical','high') AND resolution_status='open')",
                    data_source="SQLite `validation_findings` table",
                    computed_at=now_iso,
                    backend_query="GET /api/v1/dashboard",
                ),
            ]
        )
        tables.append(
            TableContextSnapshot(
                table_id="workspace_tenders",
                title="Authorized Workspace Tenders",
                columns=["id", "title", "reference", "status", "profile"],
                row_count=len(tender_rows),
                sample_rows=[
                    {
                        "id": t.id,
                        "title": t.title,
                        "reference": t.tender_reference,
                        "status": t.status,
                        "profile": t.processing_profile,
                    }
                    for t in tender_rows[:8]
                ],
            )
        )
        return metrics, charts, tables

    # Tender-scoped semantic metrics
    pumps = list(
        db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tender.id)).all()
    )
    new_pumps = [p for p in pumps if p.lifecycle_class == "new_equipment"]
    total_qty = sum(int(p.quantity_requested) for p in new_pumps if p.quantity_requested is not None)
    tech_count = int(
        db.scalar(
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.tender_pack_id == tender.id,
                Requirement.domain.notin_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        )
        or 0
    )
    comm_count = int(
        db.scalar(
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.tender_pack_id == tender.id,
                Requirement.domain.in_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        )
        or 0
    )
    frags_total = int(
        db.scalar(
            select(func.count()).select_from(DocumentFragment).where(DocumentFragment.tender_pack_id == tender.id)
        )
        or 0
    )
    frags_unres = int(
        db.scalar(
            select(func.count())
            .select_from(DocumentFragment)
            .where(DocumentFragment.tender_pack_id == tender.id, DocumentFragment.disposition == "unresolved")
        )
        or 0
    )
    cov_pct = round(((frags_total - frags_unres) / frags_total) * 100.0, 2) if frags_total else 0.0
    findings = list(
        db.scalars(select(ValidationFinding).where(ValidationFinding.tender_pack_id == tender.id)).all()
    )
    contra_ids = [f.id for f in findings if f.finding_type == "engineering_contradiction" and f.resolution_status == "open"]

    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender.id)
        .order_by(ProcessingJob.created_at.desc())
    )
    zl_meta = (latest_job.telemetry_json or {}).get("zero_loss", {}) if latest_job else {}
    cov_raw = zl_meta.get("coverage", {})
    if "fragment_accounting_coverage" in cov_raw:
        cov_pct = round(float(cov_raw["fragment_accounting_coverage"]) * 100.0, 2)

    metrics.extend(
        [
            MetricDefinition(
                metric_id="tender.new_pump_tags",
                label="New Requested Pump Tags",
                value=len(new_pumps),
                unit="tags",
                calculation_method="COUNT(pump_entities WHERE lifecycle_class='new_equipment')",
                data_source="SQLite `pump_entities`",
                revision_id=revision_num,
                computed_at=now_iso,
                backend_query=f"GET /api/v1/tenders/{tender.id}/overview",
            ),
            MetricDefinition(
                metric_id="tender.effective_supply_quantity",
                label="Total Requested Pump Quantity",
                value=total_qty,
                unit="units",
                calculation_method=(
                    "SUM(quantity_requested) over `new_equipment` consolidated entities after excluding "
                    "existing plant assets, dismantled pumps, installation services, and spare kits."
                ),
                data_source="SQLite `pump_entities` + `QuantityResolver`",
                revision_id=revision_num,
                computed_at=now_iso,
                backend_query=f"GET /api/v1/tenders/{tender.id}/pumps",
            ),
            MetricDefinition(
                metric_id="tender.effective_requirements",
                label="Effective Requirements",
                value={"technical": tech_count, "commercial": comm_count},
                unit="requirements",
                calculation_method="COUNT(requirements WHERE effective_status='effective') partitioned by domain",
                data_source="SQLite `requirements` (post-corrigendum precedence)",
                revision_id=revision_num,
                computed_at=now_iso,
                backend_query=f"GET /api/v1/tenders/{tender.id}/requirements",
            ),
            MetricDefinition(
                metric_id="tender.fragment_accounting_coverage",
                label="Zero-Loss Fragment Accounting Coverage",
                value=cov_pct,
                unit="%",
                calculation_method="(total_fragments - unresolved_fragments) / total_fragments * 100",
                data_source="SQLite `document_fragments` + Zero-Loss ledger",
                revision_id=revision_num,
                computed_at=now_iso,
                backend_query=f"GET /api/v1/tenders/{tender.id}/zero-loss/report",
                limitations="Measures source accounting & evidence-link completeness, not unlabelled ground-truth recall.",
            ),
            MetricDefinition(
                metric_id="tender.engineering_contradictions",
                label="Open Engineering Contradictions",
                value=len(contra_ids),
                unit="findings",
                calculation_method="COUNT(validation_findings WHERE finding_type='engineering_contradiction' AND resolution_status='open')",
                data_source="SQLite `validation_findings` (Pint + Decimal + Z3 proof engine)",
                revision_id=revision_num,
                associated_finding_ids=contra_ids[:20],
                computed_at=now_iso,
                backend_query=f"GET /api/v1/tenders/{tender.id}/engineering/report",
            ),
        ]
    )

    charts.append(
        ChartDataContext(
            chart_id="pump_lifecycle_breakdown",
            title="Pump Mentions & Units by Lifecycle Classification",
            chart_type="bar",
            series=[
                {
                    "lifecycle": lc,
                    "entity_count": len([p for p in pumps if p.lifecycle_class == lc]),
                    "quantity_sum": sum(
                        int(p.quantity_requested or 0) for p in pumps if p.lifecycle_class == lc
                    ),
                }
                for lc in sorted({p.lifecycle_class for p in pumps})
            ],
            notes="Only `new_equipment` units count toward total requested supply quantity.",
        )
    )
    tables.append(
        TableContextSnapshot(
            table_id="requested_pumps",
            title="Consolidated Pump Entities",
            columns=["id", "primary_tag", "service_name", "lifecycle_class", "quantity_requested"],
            row_count=len(pumps),
            sample_rows=[
                {
                    "id": p.id,
                    "primary_tag": p.primary_tag,
                    "service_name": p.service_name,
                    "lifecycle_class": p.lifecycle_class,
                    "quantity_requested": p.quantity_requested,
                }
                for p in pumps[:15]
            ],
        )
    )
    return metrics, charts, tables


def get_effective_revision_number(db: Session, tender_id: str | None) -> int:
    if not tender_id:
        return 0
    max_rev = db.scalar(
        select(func.max(RequirementRevision.revision_num)).where(
            RequirementRevision.requirement_id.in_(
                select(Requirement.id).where(Requirement.tender_pack_id == tender_id)
            )
        )
    )
    if max_rev is not None:
        return int(max_rev)
    doc_count = int(
        db.scalar(select(func.count()).select_from(Document).where(Document.tender_pack_id == tender_id)) or 0
    )
    return 1 if doc_count > 0 else 0
