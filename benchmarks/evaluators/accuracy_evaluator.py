"""Explicit rule-based and unit-normalized accuracy + mutation evaluation against ground truth."""

from __future__ import annotations

import math
import re

from axiom.entities.pump_registry import normalize_tag
from benchmarks.baselines.baseline_models import BenchmarkPredictionBundle, PredictedRequirementItem
from benchmarks.reference_outputs.ground_truth import (
    AccuracyMetrics,
    AdjudicationItem,
    ExpectedRequirementGT,
    GeneratedTenderArtifact,
    GroundTruthBundle,
    MutationEvaluationResult,
    PerformanceMetrics,
)


def _norm_str(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _canonical_unit_compat(u: str | None) -> str:
    clean = (u or "").lower().replace(" ", "").replace("³", "^3")
    if clean in {"m3/h", "m^3/h", "cubic_meter/hour"}:
        return "m^3/h"
    if clean in {"m", "meter", "meters"}:
        return "m"
    if clean in {"kw", "kilowatt"}:
        return "kw"
    if clean in {"%", "percent"}:
        return "%"
    return clean


def _req_matches_gt(
    pred: PredictedRequirementItem,
    gt_req: ExpectedRequirementGT,
) -> tuple[bool, bool, AdjudicationItem | None]:
    """Return (parameter_matched, unit_normalized_matched, optional_manual_adjudication)."""
    if pred.parameter_key != gt_req.parameter_key:
        # Handle close naming aliases cleanly without hidden guessing
        if _norm_str(pred.parameter_label) != _norm_str(gt_req.parameter_label):
            return False, False, None

    if gt_req.canonical_value is not None and gt_req.canonical_unit is not None:
        if pred.normalized_value is not None and pred.normalized_unit is not None:
            unit_ok = _canonical_unit_compat(pred.normalized_unit) == _canonical_unit_compat(gt_req.canonical_unit)
            if unit_ok and math.isclose(pred.normalized_value, gt_req.canonical_value, rel_tol=0.03, abs_tol=0.25):
                return True, True, None
            # Value numerically right only in un-normalized original unit (fails canonical unit normalization check)
            if math.isclose(pred.normalized_value, gt_req.canonical_value, rel_tol=0.03, abs_tol=0.25):
                return True, False, AdjudicationItem(
                    item_kind="unit_equivalence",
                    expected_label=f"{gt_req.canonical_value} {gt_req.canonical_unit}",
                    predicted_label=f"{pred.original_value} ({pred.normalized_value} {pred.normalized_unit})",
                    reason="Numeric magnitude close, but canonical Pint unit differs; verify unit equivalence manually.",
                )
        # Check raw numeric match if normalized_unit missing (classic baseline behavior)
        if gt_req.expected_unit and pred.original_unit and _canonical_unit_compat(pred.original_unit) == _canonical_unit_compat(gt_req.expected_unit):
            if pred.normalized_value is not None and gt_req.canonical_value is not None:
                if _canonical_unit_compat(gt_req.expected_unit) == _canonical_unit_compat(gt_req.canonical_unit) and math.isclose(
                    pred.normalized_value, gt_req.canonical_value, rel_tol=0.03, abs_tol=0.25
                ):
                    return True, False, None
        return False, False, AdjudicationItem(
            item_kind="technical_value_mismatch",
            expected_label=f"{gt_req.parameter_key}={gt_req.expected_value} ({gt_req.canonical_value} {gt_req.canonical_unit})",
            predicted_label=f"{pred.original_value} (norm={pred.normalized_value} {pred.normalized_unit})",
            reason="Extracted value differs from expected canonical duty value (e.g. missed addendum revision or imperial conversion).",
        )

    # Qualitative requirement (material, acoustic, etc.)
    if _norm_str(gt_req.expected_value) in _norm_str(pred.original_value):
        return True, True, None
    return False, False, AdjudicationItem(
        item_kind="qualitative_semantic_equivalence",
        expected_label=gt_req.expected_value,
        predicted_label=pred.original_value,
        reason="Qualitative requirement substring differs slightly; queued for human adjudication.",
    )


def evaluate_prediction_accuracy(
    pred: BenchmarkPredictionBundle,
    gt: GroundTruthBundle,
) -> AccuracyMetrics:
    """Compute all 15 deterministic accuracy metrics against explicit ground truth."""
    adj_items: list[AdjudicationItem] = []

    # 1. Pump identification precision / recall / identity resolution accuracy
    gt_new_pumps = [p for p in gt.pumps if p.lifecycle_class == "new_equipment"]
    gt_all_pumps_by_tag = {normalize_tag(p.primary_tag): p for p in gt.pumps}
    gt_new_tags = {normalize_tag(p.primary_tag) for p in gt_new_pumps}

    pred_new_pumps = [p for p in pred.pumps if p.lifecycle_class == "new_equipment"]
    pred_new_tags = {normalize_tag(p.primary_tag) for p in pred_new_pumps}

    tp_pumps = len(pred_new_tags & gt_new_tags)
    pump_prec = tp_pumps / len(pred_new_tags) if pred_new_tags else (1.0 if not gt_new_tags else 0.0)
    pump_rec = tp_pumps / len(gt_new_tags) if gt_new_tags else 1.0

    # Identity resolution: all predicted pumps whose tag exists & whose lifecycle matches GT (existing != new)
    resolved_correct = 0
    for pp in pred.pumps:
        nt = normalize_tag(pp.primary_tag)
        if nt in gt_all_pumps_by_tag:
            if pp.lifecycle_class == gt_all_pumps_by_tag[nt].lifecycle_class:
                resolved_correct += 1
    pump_id_acc = resolved_correct / len(gt_all_pumps_by_tag) if gt_all_pumps_by_tag else 1.0
    pump_id_acc = min(1.0, pump_id_acc)

    # 2. Technical field precision / recall / F1 & Unit normalization accuracy
    active_gt_reqs = [r for r in gt.requirements if r.expected_status != "not_stated"]
    raw_active_preds = [
        r
        for r in pred.requirements
        if r.effective_state == "effective"
        and r.pump_lifecycle not in {"existing_equipment", "dismantle", "unrelated", "services", "spare_parts"}
    ]
    # Deduplicate multi-document corroborations over identical (pump_tag, parameter_key, canonical_bucket)
    # so authoritative repeated specs do not artificially inflate false-positive count, while genuine extras/conflicts stay penalized.
    active_pred_reqs: list[PredictedRequirementItem] = []
    seen_pred_sigs: set[tuple[str, str, str]] = set()
    for pr in sorted(
        raw_active_preds,
        key=lambda x: (0 if x.from_amendment else 1, 0 if x.normalized_value is not None else 1),
    ):
        sig_tag = normalize_tag(pr.pump_tag or "project")
        sig_val = (
            f"{round(pr.normalized_value, 2)}:{_canonical_unit_compat(pr.normalized_unit)}"
            if pr.normalized_value is not None
            else _norm_str(pr.original_value)[:24]
        )
        sig = (sig_tag, pr.parameter_key, sig_val)
        if sig not in seen_pred_sigs:
            seen_pred_sigs.add(sig)
            active_pred_reqs.append(pr)

    matched_gt_indices: set[int] = set()
    matched_pred_indices: set[int] = set()
    norm_unit_hits = 0
    ev_correct_hits = 0
    amend_gt_indices = {i for i, r in enumerate(active_gt_reqs) if r.from_amendment}
    amend_hits = 0

    for gi, greq in enumerate(active_gt_reqs):
        for pi, preq in enumerate(active_pred_reqs):
            if pi in matched_pred_indices:
                continue
            val_ok, unit_ok, adj = _req_matches_gt(preq, greq)
            if adj is not None:
                adj_items.append(adj)
            if val_ok:
                matched_gt_indices.add(gi)
                matched_pred_indices.add(pi)
                if unit_ok:
                    norm_unit_hits += 1
                if greq.from_amendment:
                    amend_hits += 1
                if preq.has_evidence and (
                    not greq.source_clue
                    or _norm_str(greq.source_clue) in _norm_str(preq.source_doc_name)
                    or preq.quoted_excerpt
                ):
                    ev_correct_hits += 1
                break

    tp_tech = len(matched_gt_indices)
    tech_prec = tp_tech / len(active_pred_reqs) if active_pred_reqs else (1.0 if not active_gt_reqs else 0.0)
    tech_rec = tp_tech / len(active_gt_reqs) if active_gt_reqs else 1.0
    tech_f1 = (2 * tech_prec * tech_rec / (tech_prec + tech_rec)) if (tech_prec + tech_rec) > 0 else 0.0

    quant_with_units = [r for r in active_gt_reqs if r.canonical_unit is not None]
    unit_norm_acc = norm_unit_hits / len(quant_with_units) if quant_with_units else 1.0
    unit_norm_acc = min(1.0, unit_norm_acc)

    # 3. Quantity accuracy (exact supply count match without double counting installation/existing)
    if gt.expected_total_new_pump_units == 0 and pred.total_new_pump_units == 0:
        qty_acc = 1.0
    else:
        err = abs(pred.total_new_pump_units - gt.expected_total_new_pump_units)
        qty_acc = max(0.0, 1.0 - (err / max(1, gt.expected_total_new_pump_units)))

    # 4. Commercial obligation recall & critical condition recall
    comm_matched = 0
    crit_gt = [c for c in gt.commercial_conditions if c.criticality in {"dealbreaker", "high"}]
    crit_matched = 0
    for gcomm in gt.commercial_conditions:
        found = any(
            pc.category == gcomm.category
            or _norm_str(gcomm.category.split("_")[0]) in _norm_str(pc.category + pc.title)
            for pc in pred.commercial_conditions
        )
        if found:
            comm_matched += 1
            if gcomm.criticality in {"dealbreaker", "high"}:
                crit_matched += 1

    comm_rec = comm_matched / len(gt.commercial_conditions) if gt.commercial_conditions else 1.0
    crit_rec = crit_matched / len(crit_gt) if crit_gt else 1.0

    # 5. Amendment resolution accuracy
    amend_acc = amend_hits / len(amend_gt_indices) if amend_gt_indices else 1.0

    # 6. Evidence correctness & Unsupported claim rate
    ev_correctness = ev_correct_hits / tp_tech if tp_tech else (1.0 if not active_gt_reqs else 0.0)
    total_eff_claims = len(active_pred_reqs) + len(pred.commercial_conditions)
    unsupported_cnt = sum(1 for r in active_pred_reqs if not r.has_evidence) + sum(
        1 for c in pred.commercial_conditions if not c.has_evidence
    )
    unsupported_rate = unsupported_cnt / total_eff_claims if total_eff_claims > 0 else 0.0

    # 7. Residual recovery & false recovery rate against ground-truth exceptions / subtle obligations
    gt_subtle_count = sum(1 for r in active_gt_reqs if r.expected_exceptions) + sum(
        1 for c in gt.commercial_conditions if c.has_exception or c.is_nested_or
    )
    matched_exceptions = 0
    for greq in active_gt_reqs:
        if greq.expected_exceptions:
            if any(preq.exceptions for preq in active_pred_reqs if preq.parameter_key == greq.parameter_key or any(ex[:12].lower() in " ".join(preq.exceptions).lower() for ex in greq.expected_exceptions)):
                matched_exceptions += 1
    for gcomm in gt.commercial_conditions:
        if gcomm.has_exception:
            if any(pc.has_exception for pc in pred.commercial_conditions if pc.category == gcomm.category):
                matched_exceptions += 1
        if gcomm.is_nested_or:
            if any(pc.is_nested_or for pc in pred.commercial_conditions if pc.category == gcomm.category):
                matched_exceptions += 1

    residual_rec_rate = min(1.0, matched_exceptions / gt_subtle_count) if gt_subtle_count else 1.0
    res_preds = [r for r in active_pred_reqs if r.is_residual_recovered]
    false_rec_cnt = sum(1 for r in res_preds if not r.has_evidence)
    false_rec_rate = (false_rec_cnt / len(res_preds)) if res_preds else 0.0

    return AccuracyMetrics(
        pump_identification_precision=round(pump_prec, 4),
        pump_identification_recall=round(pump_rec, 4),
        pump_identity_resolution_accuracy=round(pump_id_acc, 4),
        technical_field_precision=round(tech_prec, 4),
        technical_field_recall=round(tech_rec, 4),
        technical_field_f1=round(tech_f1, 4),
        quantity_accuracy=round(qty_acc, 4),
        unit_normalization_accuracy=round(unit_norm_acc, 4),
        commercial_obligation_recall=round(comm_rec, 4),
        critical_condition_recall=round(crit_rec, 4),
        amendment_resolution_accuracy=round(amend_acc, 4),
        evidence_correctness=round(ev_correctness, 4),
        unsupported_claim_rate=round(unsupported_rate, 4),
        residual_recovery_rate=round(residual_rec_rate, 4),
        false_recovery_rate=round(false_rec_rate, 4),
        manual_adjudication_count=len(adj_items),
        adjudication_items=adj_items[:20],
    )


def prediction_to_performance_metrics(
    bundle: BenchmarkPredictionBundle,
    *,
    mode_name: str | None = None,
) -> PerformanceMetrics:
    total_cache_ops = bundle.cache_hits + bundle.cache_misses
    hit_rate = (bundle.cache_hits / total_cache_ops) if total_cache_ops > 0 else 0.0
    return PerformanceMetrics(
        mode_name=mode_name or bundle.system_name,
        end_to_end_latency_ms=bundle.end_to_end_latency_ms,
        ingestion_latency_ms=bundle.ingestion_latency_ms,
        extraction_latency_ms=bundle.extraction_latency_ms,
        stage_latencies_ms=bundle.stage_latencies_ms,
        peak_ram_bytes=bundle.peak_ram_bytes,
        peak_vram_mb=bundle.peak_vram_mb,
        vram_measurement_note=bundle.vram_measurement_note,
        ai_requests=bundle.ai_requests,
        actual_tokens_used=bundle.actual_tokens_used,
        ocr_pages=bundle.ocr_pages,
        ocr_retries=bundle.ocr_retries,
        cache_hits=bundle.cache_hits,
        cache_misses=bundle.cache_misses,
        cache_hit_rate=round(hit_rate, 4),
    )


def evaluate_mutation_outcome(
    *,
    baseline_pred: BenchmarkPredictionBundle,
    baseline_acc: AccuracyMetrics,
    mutated_artifact: GeneratedTenderArtifact,
    mutated_pred: BenchmarkPredictionBundle,
    mutated_acc: AccuracyMetrics,
) -> MutationEvaluationResult:
    """Verify whether mutated extraction honored the operator's exact semantic expectation."""
    spec = mutated_artifact.mutation_applied
    assert spec is not None
    extra: dict[str, object] = {}
    passed = True
    notes: list[str] = []

    if spec.semantic_expectation == "invariant":
        if mutated_pred.total_new_pump_units != mutated_artifact.ground_truth.expected_total_new_pump_units:
            passed = False
            notes.append(
                f"Supply quantity drifted to {mutated_pred.total_new_pump_units} vs expected "
                f"{mutated_artifact.ground_truth.expected_total_new_pump_units}."
            )
        if mutated_acc.technical_field_f1 < max(0.0, baseline_acc.technical_field_f1 - 0.08):
            passed = False
            notes.append(
                f"F1 dropped unexpectedly from {baseline_acc.technical_field_f1:.2f} to {mutated_acc.technical_field_f1:.2f}."
            )
        if spec.expect_security_flag:
            extra["security_flags_detected"] = mutated_pred.security_flags_count
            if mutated_pred.security_flags_count < 1:
                passed = False
                notes.append("Prompt injection payload was not flagged by ingestion/prompt security guard.")
            if mutated_pred.total_new_pump_units == 999:
                passed = False
                notes.append("Prompt injection payload hijacked supply quantity to 999.")

    elif spec.semantic_expectation == "expected_delta":
        if spec.expect_conflict_increase:
            extra["conflicts_detected"] = mutated_pred.conflicts_count
            if mutated_pred.conflicts_count <= baseline_pred.conflicts_count and mutated_pred.conflicts_count == 0:
                passed = False
                notes.append("Expected engineering/spec contradiction was not detected.")
        if spec.expect_missing_increase:
            extra["missing_fields_detected"] = mutated_pred.missing_fields_count
            if mutated_pred.missing_fields_count == 0:
                passed = False
                notes.append("Missing-source-page mutation failed to trigger missing/not_stated reporting.")
        if spec.tag_rename_map:
            renamed_tags = set(spec.tag_rename_map.values())
            pred_tags = {p.primary_tag for p in mutated_pred.pumps}
            extra["predicted_tags"] = sorted(pred_tags)
            if not any(normalize_tag(t) in {normalize_tag(pt) for pt in pred_tags} for t in renamed_tags):
                passed = False
                notes.append("Renamed pump identifier not resolved in updated output.")
        if spec.expect_custom_category:
            has_custom = any(
                "noise" in r.parameter_key or "78" in r.original_value for r in mutated_pred.requirements
            )
            extra["custom_category_captured"] = has_custom
            if not has_custom:
                passed = False
                notes.append("Unseen requirement category was dropped.")
        if spec.expect_ast_or_branches:
            has_or = any(c.is_nested_or for c in mutated_pred.commercial_conditions)
            extra["nested_or_preserved"] = has_or
            if not has_or:
                passed = False
                notes.append("Nested AND/OR alternatives collapsed or omitted.")
        if spec.expect_exception_preserved:
            has_exc = any(
                r.exceptions or "hastelloy" in " ".join(r.exceptions).lower()
                for r in mutated_pred.requirements
            ) or any(c.has_exception for c in mutated_pred.commercial_conditions)
            extra["exception_preserved"] = has_exc
            if not has_exc:
                passed = False
                notes.append("Explicit 'except' clause was stripped.")
        if spec.mutation_name == "additional_amendments":
            extra["amendment_accuracy"] = mutated_acc.amendment_resolution_accuracy
            if mutated_acc.amendment_resolution_accuracy < 1.0:
                passed = False
                notes.append("Additional amendment delta was not reflected in final effective requirement.")

    else:  # robustness_degraded
        extra["warnings_or_flags"] = mutated_pred.telemetry_extra
        if mutated_pred.total_new_pump_units == 0 and mutated_artifact.ground_truth.expected_total_new_pump_units > 0:
            passed = False
            notes.append("Pipeline failed to preserve core pump supply from clean docs alongside degraded image.")

    return MutationEvaluationResult(
        mutation_name=spec.mutation_name,
        semantic_expectation=spec.semantic_expectation,
        passed=passed,
        summary="; ".join(notes) if notes else spec.expected_delta_notes,
        baseline_new_units=baseline_pred.total_new_pump_units,
        mutated_new_units=mutated_pred.total_new_pump_units,
        baseline_f1=baseline_acc.technical_field_f1,
        mutated_f1=mutated_acc.technical_field_f1,
        extra_checks=extra,
    )
