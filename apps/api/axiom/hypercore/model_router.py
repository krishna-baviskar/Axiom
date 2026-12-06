"""5-tier adaptive model router with uncalibrated-confidence guard and seeded random spot audits."""

from __future__ import annotations

import hashlib
import random
from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, Field

from axiom.hypercore.execution_profiles import HyperCoreProfileConfig


class ComputeTier(IntEnum):
    TIER_0_DETERMINISTIC = 0
    TIER_1_OCR_CLASSIFICATION = 1
    TIER_2_COMPACT_LOCAL_SEMANTIC = 2
    TIER_3_STRONG_SEMANTIC = 3
    TIER_4_HUMAN_REVIEW = 4


class RoutingDecision(BaseModel):
    item_id: str
    selected_tier: ComputeTier
    escalated_from_tier: ComputeTier | None = None
    rationale: str
    requires_spot_audit: bool = False
    requires_human_review: bool = False


class EffectiveConfidenceAssessment(BaseModel):
    """Combines raw model confidence with independent source alignment and verification signals."""

    item_id: str
    raw_model_confidence: float = Field(ge=0.0, le=1.0)
    evidence_alignment_score: float = Field(ge=0.0, le=1.0)
    ocr_quality_score: float = Field(ge=0.0, le=1.0)
    deterministic_verified: bool
    calibrated_effective_confidence: float = Field(ge=0.0, le=1.0)
    recommended_tier: ComputeTier
    trusted: bool
    warnings: list[str] = Field(default_factory=list)


class ModelRouter:
    """Adaptive multi-tier escalator refusing blind trust in raw model confidence scores."""

    def __init__(self, *, profile: HyperCoreProfileConfig, audit_seed: int = 42) -> None:
        self._profile = profile
        self._rng = random.Random(audit_seed)

    def route_task(
        self,
        *,
        item_id: str,
        complexity: Literal["low", "medium", "high"],
        evidence_quality: float,
        uncertainty: float,
        business_risk: float,
        has_deterministic_match: bool = False,
        unreadable_ocr: bool = False,
    ) -> RoutingDecision:
        """Select compute tier (0-4) dynamically based on evidence quality, risk, and profile cap."""
        if unreadable_ocr or (uncertainty >= 0.90 and business_risk >= 0.85 and evidence_quality < 0.35):
            return RoutingDecision(
                item_id=item_id,
                selected_tier=ComputeTier.TIER_4_HUMAN_REVIEW,
                rationale="Low evidence legibility with high business risk mandates Tier 4 human review.",
                requires_human_review=True,
            )

        if has_deterministic_match and uncertainty < 0.25 and evidence_quality >= 0.75:
            return RoutingDecision(
                item_id=item_id,
                selected_tier=ComputeTier.TIER_0_DETERMINISTIC,
                rationale="High-clarity deterministic extraction; Tier 0 sufficient.",
            )

        if complexity == "low" and evidence_quality >= 0.65 and uncertainty < 0.45:
            return RoutingDecision(
                item_id=item_id,
                selected_tier=ComputeTier.TIER_1_OCR_CLASSIFICATION,
                rationale="Low semantic ambiguity routed to lightweight Tier 1 classification/OCR.",
            )

        # Escalate to Tier 2 or Tier 3 if allowed by execution profile
        if (complexity == "high" or business_risk >= 0.80 or uncertainty >= 0.65) and self._profile.semantic_tier_cap >= 3:
            return RoutingDecision(
                item_id=item_id,
                selected_tier=ComputeTier.TIER_3_STRONG_SEMANTIC,
                escalated_from_tier=ComputeTier.TIER_2_COMPACT_LOCAL_SEMANTIC,
                rationale="High complexity/risk/uncertainty escalated to Tier 3 strong semantic model.",
            )

        if self._profile.enable_semantic_escalation and self._profile.semantic_tier_cap >= 2:
            return RoutingDecision(
                item_id=item_id,
                selected_tier=ComputeTier.TIER_2_COMPACT_LOCAL_SEMANTIC,
                escalated_from_tier=ComputeTier.TIER_0_DETERMINISTIC,
                rationale="Escalated residual/medium ambiguity to Tier 2 compact local semantic model.",
            )

        # In Fast mode (semantic_tier_cap < 2), route high-risk uncertainty honestly to Tier 4 human review!
        if uncertainty >= 0.55 and business_risk >= 0.65:
            return RoutingDecision(
                item_id=item_id,
                selected_tier=ComputeTier.TIER_4_HUMAN_REVIEW,
                rationale=(
                    "Semantic AI capped under active profile; flagging uncertain high-risk clause for Tier 4 human review."
                ),
                requires_human_review=True,
            )

        return RoutingDecision(
            item_id=item_id,
            selected_tier=ComputeTier.TIER_1_OCR_CLASSIFICATION,
            rationale="Handled at Tier 1 within active execution profile bounds.",
        )

    def assess_effective_confidence(
        self,
        *,
        item_id: str,
        raw_model_confidence: float,
        evidence_alignment_score: float,
        ocr_quality_score: float,
        deterministic_verified: bool,
        business_risk: float = 0.5,
    ) -> EffectiveConfidenceAssessment:
        """Never assume raw model confidence is calibrated; weight independent source & verifier proof."""
        warnings: list[str] = []
        raw_clamped = max(0.0, min(1.0, raw_model_confidence))
        ev_clamped = max(0.0, min(1.0, evidence_alignment_score))
        ocr_clamped = max(0.0, min(1.0, ocr_quality_score))

        # Geometric / bottleneck weighting so poor evidence or failed verification drags score down
        verifier_bonus = 1.0 if deterministic_verified else 0.45
        calibrated = round(
            (0.20 * raw_clamped)
            + (0.40 * ev_clamped)
            + (0.20 * ocr_clamped)
            + (0.20 * verifier_bonus),
            4,
        )
        if not deterministic_verified:
            calibrated = min(calibrated, 0.55)
            warnings.append("Failed independent deterministic verification; capping effective confidence.")
        if ev_clamped < 0.50:
            calibrated = min(calibrated, 0.45)
            warnings.append("Weak evidence alignment overrides high raw model confidence.")
        if raw_clamped >= 0.90 and calibrated < 0.60:
            warnings.append("Suspect uncalibrated overconfidence (high raw score vs weak grounding).")

        trusted = calibrated >= 0.72 and deterministic_verified and ev_clamped >= 0.60
        if not trusted and business_risk >= 0.75:
            rec_tier = ComputeTier.TIER_4_HUMAN_REVIEW
        elif not trusted and self._profile.semantic_tier_cap >= 3:
            rec_tier = ComputeTier.TIER_3_STRONG_SEMANTIC
        elif not trusted:
            rec_tier = ComputeTier.TIER_4_HUMAN_REVIEW
        else:
            rec_tier = ComputeTier.TIER_0_DETERMINISTIC

        return EffectiveConfidenceAssessment(
            item_id=item_id,
            raw_model_confidence=raw_clamped,
            evidence_alignment_score=ev_clamped,
            ocr_quality_score=ocr_clamped,
            deterministic_verified=deterministic_verified,
            calibrated_effective_confidence=calibrated,
            recommended_tier=rec_tier,
            trusted=trusted,
            warnings=warnings,
        )

    def select_spot_audit_sample(
        self,
        candidate_item_ids: list[str],
        *,
        sample_rate_override: float | None = None,
    ) -> list[str]:
        """Deterministically-seeded random audit sample over apparently reliable claims."""
        if not candidate_item_ids:
            return []
        rate = self._profile.random_audit_sample_rate if sample_rate_override is None else max(0.0, min(1.0, sample_rate_override))
        if rate <= 0.0:
            return []
        k = max(1, int(round(len(candidate_item_ids) * rate)))
        k = min(k, len(candidate_item_ids))
        ordered = sorted(candidate_item_ids, key=lambda cid: hashlib.sha256(cid.encode("utf-8")).hexdigest())
        return sorted(self._rng.sample(ordered, k))

    def can_bypass_llm(
        self,
        *,
        task_type: str,
        has_deterministic_match: bool,
        evidence_quality: float,
        uncertainty: float,
    ) -> bool:
        """Simple deterministic tasks bypass LLM inference cleanly without sacrificing safety."""
        from axiom.providers.capability_registry import TASK_REQUIREMENTS
        from axiom.providers.contracts import resolve_task_type

        t = resolve_task_type(task_type)
        req_meta = TASK_REQUIREMENTS[t]
        return bool(
            req_meta.deterministic_bypass_eligible
            and has_deterministic_match
            and evidence_quality >= 0.75
            and uncertainty < 0.25
        )

    def rank_fallback_candidates(
        self,
        *,
        task_type: object,
        candidates: list,
        policy: object,
        historical_stats: dict[tuple[str, str], dict[str, float]] | None = None,
    ) -> list:
        """Rank eligible fallback candidates across all 10 AXIOM gateway criteria (reliability, cost, latency, capabilities)."""
        from axiom.providers.capability_registry import TASK_REQUIREMENTS
        from axiom.providers.contracts import AxiomTaskType

        t = task_type if isinstance(task_type, AxiomTaskType) else AxiomTaskType.COMPLEX_CLAUSE_INTERPRETATION
        req_meta = TASK_REQUIREMENTS[t]
        hist = historical_stats or {}
        budget = getattr(policy, "budget", None)
        ai_mode = getattr(budget, "ai_mode", "local_only") if budget else "local_only"

        def _score(cand: object) -> float:
            caps = getattr(cand, "capabilities")
            pricing = getattr(cand, "pricing", None)
            pid = getattr(cand, "provider_id")
            mid = getattr(cand, "model_id")
            m_stats = hist.get((pid, mid), {})
            reliability = float(m_stats.get("reliability", 0.85))
            avg_lat_ms = float(m_stats.get("avg_latency_ms", 1200.0))

            # Penalize cheap/compact model assigned to frontier-required task unless manual mode
            tier_pen = 0.0
            if ai_mode != "manual" and req_meta.min_reliability_tier == "frontier":
                if getattr(caps, "reliability_tier", "standard") == "compact":
                    tier_pen = -50.0
                elif getattr(caps, "reliability_tier", "standard") == "frontier":
                    tier_pen = 20.0

            ctx_bonus = min(10.0, ((getattr(caps, "context_window", None) or 16_384) / 16_384.0))
            schema_bonus = 15.0 if (not req_meta.requires_json_schema or getattr(caps, "supports_json_schema", False)) else -20.0
            cost_bonus = 0.0
            if ai_mode in {"free_only", "cost_aware"}:
                if pricing and getattr(pricing, "pricing_status", "unknown") == "free":
                    cost_bonus = 18.0
                elif pricing and getattr(pricing, "pricing_status", "unknown") == "paid":
                    cost_bonus = -10.0

            lat_bonus = max(0.0, 10.0 - (avg_lat_ms / 500.0))
            return round((reliability * 30.0) + tier_pen + ctx_bonus + schema_bonus + cost_bonus + lat_bonus, 3)

        return sorted(candidates, key=_score, reverse=True)

    def select_challenger_target(
        self,
        *,
        primary_provider: str | None,
        primary_model: str | None,
        candidates: list,
    ) -> object | None:
        """Choose an independent challenger distinct from the primary extractor when justified."""
        for cand in candidates:
            if getattr(cand, "provider_id") != primary_provider or getattr(cand, "model_id") != primary_model:
                return cand
        return candidates[0] if candidates else None
