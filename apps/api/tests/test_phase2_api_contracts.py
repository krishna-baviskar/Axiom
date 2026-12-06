"""Phase 2 API contract tests: document upload, jobs/SSE/cancel, pagination, evidence, reviews."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.core.config import Settings
from axiom.main import create_app
from axiom.persistence.database import create_session_factory
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    LedgerEntry,
    PumpEntity,
    Requirement,
    RequirementRevision,
    ValidationFinding,
)


def _setup_app(tmp_path: Path):
    db_path = tmp_path / "phase2_api.db"
    db_url = f"sqlite:///{db_path.as_posix()}"

    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        _env_file=None,
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )
    return create_app(settings)


def test_upload_validation_jobs_sse_and_pagination_contracts(tmp_path: Path) -> None:
    app = _setup_app(tmp_path)
    with TestClient(app) as client:
        tender_res = client.post(
            "/api/v1/tenders",
            json={
                "title": "Cooling Water Pump Tender Pack",
                "tender_reference": "CW-2026-09",
                "client_name": "HydroCorp",
                "currency": "USD",
                "processing_profile": "balanced",
            },
        )
        assert tender_res.status_code == 201
        tender_id = tender_res.json()["id"]
        ws_id = tender_res.json()["workspace_id"]

        # Reject starting analysis before any documents are uploaded
        empty_job = client.post(f"/api/v1/tenders/{tender_id}/jobs", json={"profile": "balanced"})
        assert empty_job.status_code == 422

        # Reject spoofed PDF upload without PDF magic bytes
        spoofed = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("fake.pdf", b"not really a pdf", "application/pdf")},
        )
        assert spoofed.status_code == 400
        assert spoofed.json()["error_code"] == "storage_security_violation"

        # Upload real PDF header bytes + UTF-8 text addendum
        pdf_upload = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("../../Spec_Vol1.pdf", b"%PDF-1.4\n%sample", "application/pdf")},
            data={"document_role": "technical_spec", "version_label": "rev0"},
        )
        assert pdf_upload.status_code == 201
        doc_id = pdf_upload.json()["id"]
        assert pdf_upload.json()["sanitized_filename"] == "Spec_Vol1.pdf"

        txt_upload = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("Addendum_1.txt", b"Clause 4.1 amended.", "text/plain")},
            data={"document_role": "addendum", "version_label": "rev1"},
        )
        assert txt_upload.status_code == 201

        docs_page = client.get(f"/api/v1/tenders/{tender_id}/documents?page=1&page_size=1")
        assert docs_page.status_code == 200
        assert docs_page.json()["total"] == 2
        assert docs_page.json()["total_pages"] == 2
        assert len(docs_page.json()["items"]) == 1

        # Start analysis job in queue_only mode -> inspect status, events, SSE stream, and cancel
        job_res = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "forensic", "trigger_type": "initial", "execution_mode": "queue_only"},
        )
        assert job_res.status_code == 202
        job_id = job_res.json()["id"]

        job_status = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}")
        assert job_status.status_code == 200
        assert job_status.json()["profile"] == "forensic"

        events_res = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}/events")
        assert events_res.status_code == 200
        assert events_res.json()["total"] == 1

        sse_res = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}/events/stream")
        assert sse_res.status_code == 200
        assert "event: job_queued" in sse_res.text

        cancel_res = client.post(
            f"/api/v1/tenders/{tender_id}/jobs/{job_id}/cancel",
            json={"reason": "Switching to balanced profile"},
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        # Seed verified DB records directly to verify double-entry evidence, revisions, findings, ledger, and export
        with create_session_factory(app.state.db_engine)() as db:
            frag = DocumentFragment(
                workspace_id=ws_id,
                tender_pack_id=tender_id,
                document_id=doc_id,
                page_number=4,
                clause_ref="4.2",
                fragment_type="paragraph",
                raw_text="Pump P-201 rated flow 120 m3/h and API 610 construction.",
                normalized_text="pump p-201 rated flow 120 m3/h and api 610 construction.",
                sha256="a" * 64,
                disposition="technical_requirement",
                coverage_ratio=1.0,
            )
            db.add(frag)
            db.flush()

            pump = PumpEntity(
                workspace_id=ws_id,
                tender_pack_id=tender_id,
                primary_tag="P-201",
                service_name="Cooling Water Booster",
                lifecycle_class="new_equipment",
            )
            db.add(pump)
            db.flush()

            req_flow = Requirement(
                workspace_id=ws_id,
                tender_pack_id=tender_id,
                entity_id=pump.id,
                domain="technical",
                parameter_key="rated_flow",
                parameter_label="Rated Flow",
                original_value="120",
                original_unit="m3/h",
                original_wording="Pump P-201 rated flow 120 m3/h",
                normalized_value_decimal="120",
                normalized_value_float=120.0,
                normalized_unit="m^3/h",
                normalized_text="120 m^3/h",
                comparator="gte",
                modality="mandatory",
                effective_status="effective",
                current_revision_num=2,
                semantic_fingerprint="b" * 64,
            )
            req_std = Requirement(
                workspace_id=ws_id,
                tender_pack_id=tender_id,
                entity_id=pump.id,
                domain="technical",
                parameter_key="design_standard",
                parameter_label="Design Standard",
                original_value="API 610",
                original_wording="API 610 construction",
                normalized_text="API 610",
                comparator="eq",
                modality="mandatory",
                effective_status="effective",
                current_revision_num=1,
                semantic_fingerprint="c" * 64,
            )
            req_comm = Requirement(
                workspace_id=ws_id,
                tender_pack_id=tender_id,
                entity_id=None,
                domain="commercial",
                parameter_key="bid_bond_emd",
                parameter_label="Bid Bond / EMD",
                original_value="2%",
                original_wording="Bid bond of 2% required",
                normalized_text="2%",
                comparator="gte",
                modality="mandatory",
                effective_status="effective",
                current_revision_num=1,
                semantic_fingerprint="d" * 64,
            )
            db.add_all([req_flow, req_std, req_comm])
            db.flush()

            doc_row = db.get(Document, doc_id)
            assert doc_row is not None
            db.add_all(
                [
                    EvidenceReference(
                        workspace_id=ws_id,
                        tender_pack_id=tender_id,
                        requirement_id=req_flow.id,
                        fragment_id=frag.id,
                        document_id=doc_id,
                        link_role="primary_source",
                        quoted_excerpt="rated flow 120 m3/h",
                    ),
                    EvidenceReference(
                        workspace_id=ws_id,
                        tender_pack_id=tender_id,
                        requirement_id=req_std.id,
                        fragment_id=frag.id,
                        document_id=doc_id,
                        link_role="primary_source",
                        quoted_excerpt="API 610 construction",
                    ),
                    RequirementRevision(
                        workspace_id=ws_id,
                        requirement_id=req_flow.id,
                        revision_num=1,
                        source_document_id=doc_id,
                        source_fragment_id=frag.id,
                        change_type="created",
                        new_value="100 m3/h",
                        change_rationale="Base spec",
                    ),
                    RequirementRevision(
                        workspace_id=ws_id,
                        requirement_id=req_flow.id,
                        revision_num=2,
                        source_document_id=doc_id,
                        source_fragment_id=frag.id,
                        change_type="amended",
                        previous_value="100 m3/h",
                        new_value="120 m3/h",
                        change_rationale="Updated per Addendum 1",
                    ),
                    ValidationFinding(
                        workspace_id=ws_id,
                        tender_pack_id=tender_id,
                        entity_id=pump.id,
                        requirement_id=req_flow.id,
                        finding_type="hydraulic_power_check",
                        severity="medium",
                        title="Motor sizing margin check",
                        description="Derived calculation record",
                        source_kind="derived_engineering_calculation",
                        results_json={"power_kw": 45.2},
                    ),
                    LedgerEntry(
                        workspace_id=ws_id,
                        tender_pack_id=tender_id,
                        entry_type="conservation",
                        fragment_id=frag.id,
                        requirement_id=req_flow.id,
                        disposition="technical_requirement",
                        debit_account="source_fragments",
                        credit_account="technical_requirements",
                        amount_units=1.0,
                        status="reconciled",
                    ),
                ]
            )
            db.commit()

            flow_id = req_flow.id
            frag_id = frag.id

        # Query all Phase 2 endpoints and verify filtering + separation
        frags = client.get(f"/api/v1/tenders/{tender_id}/documents/{doc_id}/fragments?disposition=technical_requirement")
        assert frags.status_code == 200
        assert frags.json()["total"] == 1

        pumps = client.get(f"/api/v1/tenders/{tender_id}/pumps?lifecycle_class=new_equipment")
        assert pumps.status_code == 200
        assert pumps.json()["total"] == 1

        tech_reqs = client.get(f"/api/v1/tenders/{tender_id}/requirements")
        assert tech_reqs.status_code == 200
        assert tech_reqs.json()["total"] == 2

        comm_reqs = client.get(f"/api/v1/tenders/{tender_id}/commercial-conditions")
        assert comm_reqs.status_code == 200
        assert comm_reqs.json()["total"] == 1

        ev_by_frag = client.get(f"/api/v1/tenders/{tender_id}/evidence?fragment_id={frag_id}")
        assert ev_by_frag.status_code == 200
        assert ev_by_frag.json()["total"] == 2

        revs = client.get(f"/api/v1/tenders/{tender_id}/requirements/{flow_id}/revisions")
        assert revs.status_code == 200
        assert len(revs.json()) == 2
        assert revs.json()[0]["new_value"] == "100 m3/h"
        assert revs.json()[1]["previous_value"] == "100 m3/h"

        findings = client.get(
            f"/api/v1/tenders/{tender_id}/findings?source_kind=derived_engineering_calculation"
        )
        assert findings.status_code == 200
        assert findings.json()["total"] == 1

        ledger = client.get(f"/api/v1/tenders/{tender_id}/ledger")
        assert ledger.status_code == 200
        assert ledger.json()["total"] == 1

        review = client.post(
            f"/api/v1/tenders/{tender_id}/reviews",
            json={
                "target_type": "requirement",
                "target_id": flow_id,
                "decision": "approve",
                "rationale": "Verified with process lead.",
            },
        )
        assert review.status_code == 201
        assert review.json()["origin_kind"] == "human_review_decision"

        export = client.get(f"/api/v1/tenders/{tender_id}/exports/json")
        assert export.status_code == 200
        assert len(export.json()["technical_requirements"]) == 2
        assert len(export.json()["commercial_conditions"]) == 1
        assert len(export.json()["human_reviews"]) == 1

        metrics = client.get(f"/api/v1/tenders/{tender_id}/metrics")
        assert metrics.status_code == 200
        assert metrics.json()["total_documents"] == 2
        assert len(metrics.json()["jobs"]) == 1
