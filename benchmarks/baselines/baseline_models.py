"""Shared normalized prediction contract and host VRAM probe for fair benchmark evaluation."""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

from pydantic import BaseModel, Field


def probe_nvidia_vram_mb() -> tuple[float | None, str]:
    """Probe actual GPU VRAM via nvidia-smi if available; otherwise return None (never fabricated)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None, "No nvidia-smi executable found; Peak VRAM unavailable on host (never fabricated)."
    try:
        proc = subprocess.run(
            [exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=True,
        )
        vals = [float(line.strip()) for line in proc.stdout.splitlines() if line.strip()]
        if vals:
            return round(max(vals), 2), f"Measured via nvidia-smi across {len(vals)} GPU(s)."
    except Exception as exc:
        return None, f"nvidia-smi probe failed ({type(exc).__name__}); Peak VRAM reported as unavailable."
    return None, "No active GPU memory reported by nvidia-smi."


class PredictedPumpItem(BaseModel):
    primary_tag: str
    aliases: list[str] = Field(default_factory=list)
    lifecycle_class: str = "new_equipment"
    requested_quantity: int | None = None


class PredictedRequirementItem(BaseModel):
    parameter_key: str
    parameter_label: str = ""
    pump_tag: str | None = None
    pump_lifecycle: str | None = None
    original_value: str
    original_unit: str | None = None
    normalized_value: float | None = None
    normalized_unit: str | None = None
    exceptions: list[str] = Field(default_factory=list)
    effective_state: str = "effective"
    has_evidence: bool = True
    source_doc_name: str = ""
    quoted_excerpt: str = ""
    from_amendment: bool = False
    is_residual_recovered: bool = False


class PredictedCommercialItem(BaseModel):
    category: str
    title: str
    criticality: str = "medium"
    is_nested_or: bool = False
    branches: list[str] = Field(default_factory=list)
    has_exception: bool = False
    has_evidence: bool = True
    source_doc_name: str = ""
    is_residual_recovered: bool = False


class BenchmarkPredictionBundle(BaseModel):
    system_name: str
    tender_id: str
    runtime_backend: str
    prompt_fairness_note: str
    pumps: list[PredictedPumpItem] = Field(default_factory=list)
    requirements: list[PredictedRequirementItem] = Field(default_factory=list)
    commercial_conditions: list[PredictedCommercialItem] = Field(default_factory=list)
    total_new_pump_units: int = 0
    conflicts_count: int = 0
    missing_fields_count: int = 0
    security_flags_count: int = 0
    residual_recovered_count: int = 0
    end_to_end_latency_ms: float = 0.0
    ingestion_latency_ms: float = 0.0
    extraction_latency_ms: float = 0.0
    stage_latencies_ms: dict[str, float] = Field(default_factory=dict)
    peak_ram_bytes: int = 0
    peak_vram_mb: float | None = None
    vram_measurement_note: str = ""
    ai_requests: int = 0
    actual_tokens_used: int = 0
    ocr_pages: int = 0
    ocr_retries: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    telemetry_extra: dict[str, Any] = Field(default_factory=dict)
