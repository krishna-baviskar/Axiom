"""AXIOM Adapter executing the full HyperCore + Zero-Loss + Entity/Authority + Physics architecture."""

from __future__ import annotations

from decimal import Decimal
import time
import tracemalloc
from typing import Any

from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.entities.models import PumpLifecycleClass
from axiom.hypercore.execution_engine import HyperCoreExecutionEngine
from axiom.hypercore.execution_profiles import HyperCoreProfileConfig
from benchmarks.baselines.baseline_models import (
    BenchmarkPredictionBundle,
    PredictedCommercialItem,
    PredictedPumpItem,
    PredictedRequirementItem,
    probe_nvidia_vram_mb,
)


def _extract_or_branches_from_node(node: dict[str, Any] | None) -> tuple[bool, list[str]]:
    if not isinstance(node, dict):
        return False, []
    op = str(node.get("operator") or node.get("node_type") or "").upper()
    children = node.get("children") or []
    is_or = op == "OR"
    labels: list[str] = []
    for ch in children:
        if isinstance(ch, dict):
            sub_or, sub_lbls = _extract_or_branches_from_node(ch)
            is_or = is_or or sub_or
            labels.extend(sub_lbls)
            lbl = ch.get("label") or ch.get("raw_text") or ""
            if lbl:
                labels.append(str(lbl))
    return is_or, labels


def run_axiom_benchmark(
    doc_index: DocumentIndex,
    *,
    tender_id: str,
    workspace_id: str,
    settings: Settings,
    profile_name: str = "balanced",
    profile_override: HyperCoreProfileConfig | None = None,
    ingestion_telemetry: dict[str, Any] | None = None,
    system_label: str = "AXIOM (Full Architecture)",
) -> BenchmarkPredictionBundle:
    """Run full AXIOM HyperCore + Zero-Loss + Engineering + Compliance pipeline cleanly."""
    doc_names = {d.document_id: d.original_filename for d in doc_index.list_documents()}
    tel = ingestion_telemetry or {}

    t0 = time.perf_counter()
    tracemalloc.start()
    engine = HyperCoreExecutionEngine(
        settings,
        profile_name=profile_name,
        profile_override=profile_override,
        external_data_authorized=False,
    )
    hc_res = engine.run_extraction_dag(
        doc_index=doc_index,
        tender_id=tender_id,
        workspace_id=workspace_id,
        job_id=None,
        recover_if_present=False,
    )
    _, peak_ram = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    vram_mb, vram_note = probe_nvidia_vram_mb()
    ext_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    ext = hc_res.extraction
    assert ext is not None

    pred_pumps: list[PredictedPumpItem] = []
    total_new_units = 0
    pump_tag_by_id: dict[str, str] = {}
    for p in ext.pumps:
        lc = p.lifecycle_classification.value
        rec_q = ext.quantities_by_pump.get(p.pump_id)
        qty = (
            rec_q.total_supply_quantity
            if rec_q is not None and rec_q.total_supply_quantity is not None
            else (
                (p.duty_quantity or 0) + (p.standby_quantity or 0)
                if (p.duty_quantity is not None or p.standby_quantity is not None)
                else None
            )
        )
        tag = (
            p.equipment_tags[0]
            if p.equipment_tags
            else (p.original_names[0] if p.original_names else p.pump_id)
        )
        pump_tag_by_id[p.pump_id] = tag
        if p.lifecycle_classification == PumpLifecycleClass.NEW_EQUIPMENT and qty:
            total_new_units += int(qty)
        pred_pumps.append(
            PredictedPumpItem(
                primary_tag=tag,
                aliases=list({*p.equipment_tags, *p.original_names, *p.aliases}),
                lifecycle_class=lc,
                requested_quantity=qty,
            )
        )

    pred_reqs: list[PredictedRequirementItem] = []
    pump_lc_by_id = {p.pump_id: p.lifecycle_classification.value for p in ext.pumps}
    for req in ext.technical_requirements:
        ev0 = req.evidence_references[0] if req.evidence_references else None
        src_doc = doc_names.get(ev0.document_id, "") if ev0 else ""
        norm_val: float | None = None
        if isinstance(req.normalized_value, (int, float, Decimal)):
            norm_val = float(req.normalized_value)
        elif req.lower_bound is not None:
            norm_val = float(req.lower_bound)
        is_residual = any("residual" in ev.extraction_method.value.lower() for ev in req.evidence_references)
        pred_reqs.append(
            PredictedRequirementItem(
                parameter_key=req.canonical_parameter_name,
                parameter_label=req.canonical_parameter_name.replace("_", " ").title(),
                pump_tag=pump_tag_by_id.get(req.associated_pump_id or "", req.associated_pump_id),
                pump_lifecycle=pump_lc_by_id.get(req.associated_pump_id or ""),
                original_value=req.original_value,
                original_unit=req.original_unit,
                normalized_value=norm_val,
                normalized_unit=req.normalized_unit,
                exceptions=list(req.exceptions or []),
                effective_state=req.effective_state.value,
                has_evidence=len(req.evidence_references) > 0,
                source_doc_name=src_doc,
                quoted_excerpt=ev0.exact_supporting_text if ev0 else "",
                from_amendment=req.current_revision_num > 1,
                is_residual_recovered=is_residual,
            )
        )

    pred_comm: list[PredictedCommercialItem] = []
    for cond in ext.commercial_conditions:
        ev0 = cond.evidence[0] if cond.evidence else None
        src_doc = doc_names.get(ev0.document_id, "") if ev0 else ""
        ast_dict = cond.logical_condition_tree.model_dump(mode="json") if cond.logical_condition_tree else None
        is_or, branches = _extract_or_branches_from_node(ast_dict)
        if not is_or and (" OR " in cond.original_obligation or " or " in cond.original_obligation):
            is_or = True
        is_residual_comm = any("residual" in ev.extraction_method.value.lower() for ev in cond.evidence)
        pred_comm.append(
            PredictedCommercialItem(
                category=cond.category.value,
                title=cond.custom_category_label or cond.category.value.replace("_", " ").title(),
                criticality=cond.criticality.value,
                is_nested_or=is_or,
                branches=branches,
                has_exception=bool(cond.exceptions),
                has_evidence=len(cond.evidence) > 0,
                source_doc_name=src_doc,
                is_residual_recovered=is_residual_comm,
            )
        )

    sec_flags = sum(
        len(f.security_flags)
        for d in doc_index.list_documents()
        for f in doc_index.fragments_for_document(d.document_id)
    )
    conflicts_cnt = (
        (ext.engineering_report.definite_contradictions_count if ext.engineering_report else 0)
        + len(ext.authority_findings)
    )
    missing_cnt = len(ext.missing_records) + (
        ext.engineering_report.indeterminate_missing_count if ext.engineering_report else 0
    ) + sum(1 for r in ext.technical_requirements if r.resolution_status.value == "not_stated")

    ing_ms = float(tel.get("ingestion_latency_ms", 0.0))
    total_hits = int(tel.get("cache_hits", 0)) + hc_res.metrics.cache_hits
    total_misses = int(tel.get("cache_misses", 0)) + hc_res.metrics.cache_misses
    stage_map = dict(hc_res.metrics.stage_runtimes_ms)
    stage_map["ingestion"] = ing_ms

    return BenchmarkPredictionBundle(
        system_name=system_label,
        tender_id=tender_id,
        runtime_backend=f"{settings.ai_provider}:{settings.ai_model}" if settings.ai_provider != "rules_only" else "rules_only+pint+z3+zero_loss",
        prompt_fairness_note=(
            "Full AXIOM multi-stage architecture: ingestion layout/OCR, rules+adaptive escalation, "
            "entity/lifecycle/quantity resolution, authority precedence & surgical amendments, "
            "Zero-Loss double-entry + residual extraction + reverse reconstruction, Z3 proofs & compliance AST."
        ),
        pumps=pred_pumps,
        requirements=pred_reqs,
        commercial_conditions=pred_comm,
        total_new_pump_units=total_new_units,
        conflicts_count=conflicts_cnt,
        missing_fields_count=missing_cnt,
        security_flags_count=sec_flags,
        residual_recovered_count=(
            ext.zero_loss_audit.coverage.residual_obligations_recovered if ext.zero_loss_audit else 0
        ),
        end_to_end_latency_ms=round(ing_ms + ext_ms, 2),
        ingestion_latency_ms=ing_ms,
        extraction_latency_ms=ext_ms,
        stage_latencies_ms=stage_map,
        peak_ram_bytes=peak_ram,
        peak_vram_mb=vram_mb,
        vram_measurement_note=vram_note,
        ai_requests=hc_res.metrics.ai_request_count,
        actual_tokens_used=hc_res.metrics.actual_tokens_used,
        ocr_pages=int(tel.get("ocr_pages", 0)) + hc_res.metrics.ocr_page_count,
        ocr_retries=hc_res.metrics.ocr_retry_count,
        cache_hits=total_hits,
        cache_misses=total_misses,
        telemetry_extra={
            "coverage_ratio": (
                ext.zero_loss_audit.coverage.fragment_accounting_coverage if ext.zero_loss_audit else 0.0
            ),
            "rejected_unsupported": (
                ext.zero_loss_audit.unsupported_rejected_count if ext.zero_loss_audit else 0
            ),
        },
    )
