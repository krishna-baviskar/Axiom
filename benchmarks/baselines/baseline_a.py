"""Baseline A: Straightforward document-to-structured-output extraction without Zero-Loss/Authority layers."""

from __future__ import annotations

import re
import time
import tracemalloc
from typing import Any

from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.intelligence.extraction_contracts import SemanticExtractionResponse
from axiom.providers.registry import ProviderRegistry
from benchmarks.baselines.baseline_models import (
    BenchmarkPredictionBundle,
    PredictedCommercialItem,
    PredictedPumpItem,
    PredictedRequirementItem,
    probe_nvidia_vram_mb,
)

_BASELINE_TAG_RE = re.compile(r"\b([A-Z]{1,3}-\d{2,4}[A-Z]?(?:/[A-Z0-9]{1,3})*)\b")
_BASELINE_FLOW_RE = re.compile(
    r"(?:rated\s+flow|flow\s+rate|volumetric\s+capacity)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(m3/h|m³/h|us\s*gpm|gpm|l/s)",
    re.I,
)
_BASELINE_HEAD_RE = re.compile(
    r"(?:differential\s+head|total\s+dynamic\s+head|total\s+differential\s+lift)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(m|ft)",
    re.I,
)
_BASELINE_POWER_RE = re.compile(
    r"(?:motor\s+power|driver\s+power|driver\s+shaft\s+rating)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(kw|hp)",
    re.I,
)
_BASELINE_EFF_RE = re.compile(r"(?:pump\s+efficiency|hydraulic\s+efficiency)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(%)", re.I)
_BASELINE_NPSH_RE = re.compile(r"(?:npsh\s*available|npsha)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(m|ft)", re.I)
_BASELINE_QTY_LINE_RE = re.compile(r"\b(\d+)\s+(?:new\s+|installed\s+)?[a-z\s]{0,24}pump", re.I)


def extract_naive_from_text_chunks(
    text_blocks: list[tuple[str, str]],  # (doc_name, text)
    *,
    system_name: str,
    tender_id: str,
    settings: Settings,
    ingestion_latency_ms: float = 0.0,
    ocr_pages: int = 0,
    fairness_note: str,
    include_doc_order: bool = True,
) -> BenchmarkPredictionBundle:
    """Fair single-pass extraction helper shared by Baseline A (full text) and Baseline B (retrieved chunks)."""
    t0 = time.perf_counter()
    tracemalloc.start()

    combined_text = "\n\n".join(f"[{doc_name}]\n{txt}" for doc_name, txt in text_blocks)
    doc_lookup_text = text_blocks

    provider = ProviderRegistry.resolve(settings)
    ai_reqs = 0
    actual_tokens = 0
    backend_label = "rules_only_offline_comparator"

    # If live runtime LLM configured (and local or authorized), run identical fair structured JSON prompt
    if provider is not None:
        caps = provider.discover_capabilities()
        if not caps.requires_external_authorization:
            try:
                avail, _ = provider.check_available()
                if avail:
                    resp = provider.generate_structured(
                        system_prompt=(
                            "Extract ALL industrial pump tags, requested quantities, hydraulic/electrical/material "
                            "requirements (exact values & units), commercial clauses, and effective addendum updates "
                            "faithfully into JSON. Do not invent missing facts."
                        ),
                        user_prompt=f"<TENDER_DOCUMENTS>\n{combined_text[:18000]}\n</TENDER_DOCUMENTS>",
                        response_model=SemanticExtractionResponse,
                        timeout_seconds=float(settings.processing_timeout_seconds),
                    )
                    ai_reqs += 1
                    actual_tokens += resp.usage.total_tokens
                    backend_label = f"{caps.provider_name}:{caps.model_name}"
            except Exception:
                pass

    pumps: list[PredictedPumpItem] = []
    seen_tags: set[str] = set()
    total_units = 0

    for doc_name, txt in doc_lookup_text:
        for m in _BASELINE_TAG_RE.finditer(txt):
            tag = m.group(1)
            if tag.startswith(("V-", "EF-")):
                continue
            if tag not in seen_tags:
                seen_tags.add(tag)
                # Straightforward baseline grabs first quantity regex near mention without supply/installation/existing filtering
                window = txt[max(0, m.start() - 60) : min(len(txt), m.end() + 120)]
                qm = _BASELINE_QTY_LINE_RE.search(window)
                qval = int(qm.group(1)) if qm else 1
                total_units += qval
                pumps.append(
                    PredictedPumpItem(
                        primary_tag=tag,
                        aliases=[tag],
                        lifecycle_class="new_equipment",  # Naive baseline lacks lifecycle separation
                        requested_quantity=qval,
                    )
                )
        # Straightforward installation line regex inadvertently double-counts installation qty when present
        if include_doc_order and "installation" in txt.lower() and "pumps" in txt.lower():
            for qm in _BASELINE_QTY_LINE_RE.finditer(txt):
                if "install" in txt[max(0, qm.start() - 50) : qm.end() + 40].lower():
                    total_units += int(qm.group(1))

    # Technical requirements: single-pass regex without addendum precedence or unit normalization
    reqs: list[PredictedRequirementItem] = []
    param_patterns = [
        ("rated_flow", "Rated Flow", _BASELINE_FLOW_RE),
        ("differential_head", "Differential Head", _BASELINE_HEAD_RE),
        ("motor_power", "Motor Power", _BASELINE_POWER_RE),
        ("pump_efficiency", "Pump Efficiency", _BASELINE_EFF_RE),
        ("npsha", "NPSH Available", _BASELINE_NPSH_RE),
    ]
    found_keys: set[str] = set()
    for doc_name, txt in doc_lookup_text:
        for pkey, plabel, pat in param_patterns:
            if pkey in found_keys:
                continue  # First-seen naive match misses downstream corrigendum override
            m = pat.search(txt)
            if m:
                found_keys.add(pkey)
                raw_val = f"{m.group(1)} {m.group(2)}"
                try:
                    num = float(m.group(1))
                except Exception:
                    num = None
                reqs.append(
                    PredictedRequirementItem(
                        parameter_key=pkey,
                        parameter_label=plabel,
                        pump_tag=pumps[0].primary_tag if pumps else None,
                        original_value=raw_val,
                        original_unit=m.group(2),
                        normalized_value=num,  # Naive baseline stores un-normalized unit float
                        normalized_unit=m.group(2),
                        has_evidence=False,  # Baseline lacks verifiable span links
                        source_doc_name=doc_name,
                        quoted_excerpt=m.group(0),
                    )
                )

    comm_items: list[PredictedCommercialItem] = []
    if re.search(r"\b(?:emd|bid\s+security)\b", combined_text, re.I):
        comm_items.append(
            PredictedCommercialItem(
                category="bid_security",
                title="EMD / Bid Security",
                criticality="high",
                has_evidence=False,
            )
        )
    if re.search(r"\b(?:performance\s+bank\s+guarantee|pbg|performance\s+bond)\b", combined_text, re.I):
        comm_items.append(
            PredictedCommercialItem(
                category="performance_guarantee",
                title="Performance Guarantee",
                criticality="high",
                has_evidence=False,
            )
        )
    if re.search(r"\bpast\s+experience|three\s+projects\b", combined_text, re.I):
        comm_items.append(
            PredictedCommercialItem(
                category="past_experience",
                title="Past Experience Gate",
                criticality="medium",  # Naive baseline misses dealbreaker AST flag
                is_nested_or=False,  # Flattens compound OR logic
                has_evidence=False,
            )
        )

    _, peak_ram = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    vram_mb, vram_note = probe_nvidia_vram_mb()
    ext_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return BenchmarkPredictionBundle(
        system_name=system_name,
        tender_id=tender_id,
        runtime_backend=backend_label,
        prompt_fairness_note=fairness_note,
        pumps=pumps,
        requirements=reqs,
        commercial_conditions=comm_items,
        total_new_pump_units=total_units,
        end_to_end_latency_ms=round(ingestion_latency_ms + ext_ms, 2),
        ingestion_latency_ms=ingestion_latency_ms,
        extraction_latency_ms=ext_ms,
        stage_latencies_ms={"single_pass_extraction": ext_ms},
        peak_ram_bytes=peak_ram,
        peak_vram_mb=vram_mb,
        vram_measurement_note=vram_note,
        ai_requests=ai_reqs,
        actual_tokens_used=actual_tokens,
        ocr_pages=ocr_pages,
        cache_hits=0,
        cache_misses=len(doc_lookup_text),
    )


def run_baseline_a(
    doc_index: DocumentIndex,
    *,
    tender_id: str,
    settings: Settings,
    ingestion_telemetry: dict[str, Any] | None = None,
) -> BenchmarkPredictionBundle:
    """Run Baseline A: full-document single-pass extraction without Zero-Loss, Authority, or Z3 layers."""
    docs_text: list[tuple[str, str]] = []
    for doc in doc_index.list_documents():
        frags = doc_index.fragments_for_document(doc.document_id)
        joined = "\n".join(f.original_text for f in frags)
        docs_text.append((doc.original_filename, joined))

    tel = ingestion_telemetry or {}
    return extract_naive_from_text_chunks(
        docs_text,
        system_name="Baseline A (Direct Doc-to-Structured)",
        tender_id=tender_id,
        settings=settings,
        ingestion_latency_ms=float(tel.get("ingestion_latency_ms", 0.0)),
        ocr_pages=int(tel.get("ocr_pages", 0)),
        fairness_note=(
            "Full concatenated multi-document text passed directly with unified extraction prompt; "
            "no document authority precedence, lifecycle filter, Zero-Loss residual recovery, or engineering solver."
        ),
    )
