"""Versioned HyperCore engineering proof and semantic verification cache adapter."""

from __future__ import annotations

from typing import Any

from axiom.engineering.engineering_models import EngineeringValidationReport
from axiom.hypercore.cache_keys import (
    CURRENT_ENGINEERING_RULE_VERSION,
    build_cache_key,
    hash_canonical_json,
)
from axiom.hypercore.cache_store import HyperCoreCacheStore


class HyperCoreProofCache:
    """Tenant-scoped persistent cache for deterministic engineering proofs & semantic verifications."""

    def __init__(
        self,
        store: HyperCoreCacheStore,
        *,
        rule_version: str = CURRENT_ENGINEERING_RULE_VERSION,
    ) -> None:
        self._store = store
        self._rule_version = rule_version

    def compute_proof_key(
        self,
        *,
        workspace_id: str,
        payload: dict[str, Any],
        dependency_hashes: list[str] | None = None,
    ) -> str:
        content_hash = hash_canonical_json(payload)
        return build_cache_key(
            workspace_id=workspace_id,
            namespace="engineering_proofs",
            input_content_hash=content_hash,
            engineering_rule_version=self._rule_version,
            context_dependency_hashes=dependency_hashes,
        )

    def get_engineering_report(
        self,
        *,
        workspace_id: str,
        payload: dict[str, Any],
        dependency_hashes: list[str] | None = None,
    ) -> EngineeringValidationReport | None:
        key = self.compute_proof_key(
            workspace_id=workspace_id,
            payload=payload,
            dependency_hashes=dependency_hashes,
        )
        raw = self._store.get(
            workspace_id=workspace_id,
            namespace="engineering_proofs",
            cache_key=key,
        )
        if not isinstance(raw, dict):
            return None
        try:
            # Rehydrate dataclass cleanly from persisted dict
            from axiom.engineering.engineering_models import (
                ConflictCoreResult,
                DerivedEngineeringCalculation,
                OperatingPointSummary,
                ProofFinding,
            )

            return EngineeringValidationReport(
                tender_id=str(raw["tender_id"]),
                calculations=[DerivedEngineeringCalculation.model_validate(c) for c in raw.get("calculations", [])],
                findings=[ProofFinding.model_validate(f) for f in raw.get("findings", [])],
                conflict_cores=[ConflictCoreResult.model_validate(cc) for cc in raw.get("conflict_cores", [])],
                operating_points=[OperatingPointSummary.model_validate(op) for op in raw.get("operating_points", [])],
                definite_contradictions_count=int(raw.get("definite_contradictions_count", 0)),
                engineering_concerns_count=int(raw.get("engineering_concerns_count", 0)),
                advisories_count=int(raw.get("advisories_count", 0)),
                indeterminate_missing_count=int(raw.get("indeterminate_missing_count", 0)),
                cache_hits=int(raw.get("cache_hits", 0)) + 1,
                requires_pump_curve_and_oem_data=bool(raw.get("requires_pump_curve_and_oem_data", True)),
            )
        except Exception:
            return None

    def put_engineering_report(
        self,
        *,
        workspace_id: str,
        payload: dict[str, Any],
        report: EngineeringValidationReport,
        dependency_hashes: list[str] | None = None,
    ) -> bool:
        key = self.compute_proof_key(
            workspace_id=workspace_id,
            payload=payload,
            dependency_hashes=dependency_hashes,
        )
        serialized = {
            "tender_id": report.tender_id,
            "calculations": [c.model_dump(mode="json") for c in report.calculations],
            "findings": [f.model_dump(mode="json") for f in report.findings],
            "conflict_cores": [cc.model_dump(mode="json") for cc in report.conflict_cores],
            "operating_points": [op.model_dump(mode="json") for op in report.operating_points],
            "definite_contradictions_count": report.definite_contradictions_count,
            "engineering_concerns_count": report.engineering_concerns_count,
            "advisories_count": report.advisories_count,
            "indeterminate_missing_count": report.indeterminate_missing_count,
            "cache_hits": report.cache_hits,
            "requires_pump_curve_and_oem_data": report.requires_pump_curve_and_oem_data,
        }
        return self._store.put(
            workspace_id=workspace_id,
            namespace="engineering_proofs",
            cache_key=key,
            payload=serialized,
            status="ok",
        )
