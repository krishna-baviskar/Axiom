"""Fast, Balanced, and Forensic execution profiles enforcing zero silent drops of critical data."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProfileName = Literal["fast", "balanced", "forensic"]


class HyperCoreProfileConfig(BaseModel):
    """Bounded optimization parameters per profile without sacrificing incomplete-data reporting."""

    model_config = ConfigDict(frozen=True)

    profile_name: ProfileName
    config_version: str
    max_workers: int = Field(ge=1, le=32)
    enable_adaptive_ocr: bool = True
    ocr_skip_native_text_pages: bool = True
    ocr_retry_low_confidence_regions: bool = True
    ocr_dpi_base: int = 150
    ocr_dpi_escalated: int = 300
    enable_semantic_escalation: bool = True
    max_semantic_units: int = 24
    semantic_tier_cap: Literal[0, 1, 2, 3] = 2
    enable_residual_recovery: bool = True
    enable_reverse_reconstruction: bool = True
    enable_evidence_reconciliation: bool = True
    enable_adaptive_routing: bool = True
    enable_proof_caching: bool = True
    max_investigation_iterations: int = 3
    enable_independent_challenger: bool = True
    challenger_high_risk_only: bool = True
    reverse_reconstruction_limit: int = 200
    random_audit_sample_rate: float = Field(default=0.05, ge=0.0, le=1.0)
    enforce_zero_loss_accounting: bool = True
    report_all_unresolved: bool = True


_PROFILE_REGISTRY: dict[ProfileName, HyperCoreProfileConfig] = {
    "fast": HyperCoreProfileConfig(
        profile_name="fast",
        config_version="hypercore-fast-v1",
        max_workers=4,
        enable_adaptive_ocr=True,
        ocr_skip_native_text_pages=True,
        ocr_retry_low_confidence_regions=False,
        ocr_dpi_base=150,
        ocr_dpi_escalated=200,
        enable_semantic_escalation=False,
        max_semantic_units=0,
        semantic_tier_cap=1,
        enable_residual_recovery=True,
        max_investigation_iterations=1,
        enable_independent_challenger=True,
        challenger_high_risk_only=True,
        reverse_reconstruction_limit=80,
        random_audit_sample_rate=0.02,
        enforce_zero_loss_accounting=True,
        report_all_unresolved=True,
    ),
    "balanced": HyperCoreProfileConfig(
        profile_name="balanced",
        config_version="hypercore-balanced-v1",
        max_workers=4,
        enable_adaptive_ocr=True,
        ocr_skip_native_text_pages=True,
        ocr_retry_low_confidence_regions=True,
        ocr_dpi_base=150,
        ocr_dpi_escalated=300,
        enable_semantic_escalation=True,
        max_semantic_units=24,
        semantic_tier_cap=2,
        enable_residual_recovery=True,
        max_investigation_iterations=3,
        enable_independent_challenger=True,
        challenger_high_risk_only=True,
        reverse_reconstruction_limit=200,
        random_audit_sample_rate=0.05,
        enforce_zero_loss_accounting=True,
        report_all_unresolved=True,
    ),
    "forensic": HyperCoreProfileConfig(
        profile_name="forensic",
        config_version="hypercore-forensic-v1",
        max_workers=4,
        enable_adaptive_ocr=True,
        ocr_skip_native_text_pages=False,
        ocr_retry_low_confidence_regions=True,
        ocr_dpi_base=200,
        ocr_dpi_escalated=350,
        enable_semantic_escalation=True,
        max_semantic_units=96,
        semantic_tier_cap=3,
        enable_residual_recovery=True,
        max_investigation_iterations=5,
        enable_independent_challenger=True,
        challenger_high_risk_only=False,
        reverse_reconstruction_limit=1000,
        random_audit_sample_rate=0.15,
        enforce_zero_loss_accounting=True,
        report_all_unresolved=True,
    ),
}


def get_execution_profile(name: str | None) -> HyperCoreProfileConfig:
    """Resolve Fast/Balanced/Forensic execution profile safely (defaults to balanced)."""
    key = (name or "balanced").strip().lower()
    if key in _PROFILE_REGISTRY:
        return _PROFILE_REGISTRY[key]  # type: ignore[index]
    return _PROFILE_REGISTRY["balanced"]
