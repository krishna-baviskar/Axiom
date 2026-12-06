"""AXIOM End-to-End Runnable Demonstration Script (scripts/run_demo.py).

Demonstrates AXIOM completely offline against an isolated temporary workspace/database
using real parsers, entity/lifecycle resolution, Z3 physics proofs, surgical addendum
incremental recompilation, Zero-Loss reconciliation, and JSON/Excel/PDF exports.
Zero production database records or confidential client files are touched.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
from pathlib import Path

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import SecretStr

REPO_ROOT = Path(__file__).resolve().parent.parent
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from axiom.core.config import Settings  # noqa: E402
from axiom.main import create_app  # noqa: E402


def _make_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((48, y), line, fontsize=10)
        y += 16
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_boq_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Pump Schedule"
    ws.append(["Pump Tag", "Lifecycle", "Qty", "Rated Flow", "Differential Head", "Motor"])
    ws.append(["P-201A/B", "New Supply (1 duty + 1 standby)", "2", "180 m3/h", "65 m", "37 kW"])
    ws.append(["P-EXIST-01", "Existing Transfer Pump (retain)", "2", "100 m3/h", "40 m", "22 kW"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def main() -> None:
    print("=== AXIOM Zero-Loss Industrial Tender Intelligence — Standalone Demo ===")
    with tempfile.TemporaryDirectory(prefix="axiom_demo_", ignore_cleanup_errors=True) as tmp_raw:
        tmp = Path(tmp_raw)
        db_url = f"sqlite:///{(tmp / 'demo.db').as_posix()}"

        alembic_cfg = Config(str(API_ROOT / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(API_ROOT / "migrations"))
        alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
        command.upgrade(alembic_cfg, "head")

        settings = Settings(
            _env_file=None,
            deployment_mode="local",
            bind_host="127.0.0.1",
            auth_mode="disabled",
            database_url=db_url,
            storage_location=tmp / "storage",
            cache_location=tmp / "cache",
            export_location=tmp / "exports",
            ai_provider="rules_only",
            openai_api_key=SecretStr(""),
        )
        app = create_app(settings)

        with TestClient(app) as client:
            # 1. Create Tender Pack
            tender = client.post(
                "/api/v1/tenders",
                json={
                    "title": "Demo Synthetic Municipal Pumping Tender",
                    "reference_number": "DEMO-2026-01",
                    "client_name": "Metro Water Utility (Synthetic)",
                },
            )
            tender.raise_for_status()
            tender_id = tender.json()["id"]
            print(f"[1/6] Created tender pack: {tender_id}")

            # 2. Upload Spec PDF (with undersized motor for Z3 detection + OR eligibility) & BOQ XLSX
            spec_pdf = _make_pdf(
                [
                    "SECTION 3 - CENTRIFUGAL PUMP SUPPLY",
                    "Supply 2 new centrifugal pumps Tag P-201A/B (1 duty + 1 standby) for raw water.",
                    "Rated flow 180 m3/h, differential head 65 m, fluid density 1000 kg/m3.",
                    "Pump efficiency 75%, driver motor rating 37 kW (400 V / 50 Hz) per API 610,",
                    "except shaft sleeve material shall be Duplex 2205.",
                    "Existing station pump P-EXIST-01 (2 units) remains in place.",
                    "SECTION 8 - BIDDER QUALIFICATION",
                    "Bidder shall demonstrate past performance with 3 similar project installations >= USD 500,000 OR 2 similar project installations >= USD 800,000.",
                ]
            )
            up = client.post(
                f"/api/v1/tenders/{tender_id}/documents/batch",
                files=[
                    ("files", ("pump_specification.pdf", spec_pdf, "application/pdf")),
                    (
                        "files",
                        (
                            "boq_schedule.xlsx",
                            _make_boq_xlsx(),
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        ),
                    ),
                ],
            )
            up.raise_for_status()
            print(f"[2/6] Uploaded & validated {len(up.json()['created_documents'])} document(s) (PDF + XLSX)")

            # 3. Execute Balanced Extraction + Zero-Loss + Z3 Physics Proofs
            run_job = client.post(
                f"/api/v1/tenders/{tender_id}/jobs",
                json={"profile": "balanced", "run_async": False},
            )
            run_job.raise_for_status()

            pumps = client.get(f"/api/v1/tenders/{tender_id}/pumps").json().get("items", [])
            eng = client.get(f"/api/v1/tenders/{tender_id}/engineering/report").json()
            zl = client.get(f"/api/v1/tenders/{tender_id}/zero-loss/report").json()
            comp = client.get(f"/api/v1/tenders/{tender_id}/compliance/report").json()

            print(
                f"[3/6] Extracted {len(pumps)} consolidated pump entities; "
                f"Zero-Loss coverage={zl['coverage']['fragment_accounting_coverage']:.0%}; "
                f"Engineering findings={len(eng['findings'])}; "
                f"Commercial gates={len(comp['eligibility_items'])}"
            )
            for p in pumps:
                print(
                    f"      Pump {p['primary_tag']} | lifecycle={p['lifecycle_class']} | qty={p['quantity_requested']}"
                )
            for f in eng["findings"][:3]:
                print(f"      Physics/Z3 Finding [{f['finding_type']}/{f['severity']}]: {f['title']}")

            # 4. Upload Subsequent Addendum -> HyperCore Incremental Recompile
            corrigendum_pdf = _make_pdf(
                [
                    "CORRIGENDUM NO. 1",
                    "For Tag P-201A/B, motor power is revised from 37 kW to 55 kW to preserve API 610 margin.",
                    "All other duty parameters remain unchanged.",
                ]
            )
            up_corr = client.post(
                f"/api/v1/tenders/{tender_id}/documents",
                files={"file": ("corrigendum_1.pdf", corrigendum_pdf, "application/pdf")},
                data={"document_role": "corrigendum", "version_label": "corrigendum_1"},
            )
            up_corr.raise_for_status()

            inc = client.post(
                f"/api/v1/tenders/{tender_id}/hypercore/incremental-run",
                json={"profile": "balanced"},
            )
            inc.raise_for_status()
            inc_data = inc.json()
            tl = client.get(f"/api/v1/tenders/{tender_id}/timeline").json()
            delta_total = sum(len(cp.get("deltas", [])) for cp in tl.get("checkpoints", []))
            print(
                f"[4/6] Incremental addendum compile: changed={len(inc_data['changed_document_ids'])} doc, "
                f"reused={len(inc_data['unchanged_document_ids'])} unchanged doc(s), "
                f"recorded {delta_total} timeline delta(s)"
            )

            # 5. Pre-bid clarifications check
            clar = client.get(f"/api/v1/tenders/{tender_id}/clarifications").json()
            print(f"[5/6] Generated {len(clar.get('items', []))} evidence-cited pre-bid clarification(s)")

            # 6. Structured JSON, Excel, and PDF Exports
            j_res = client.get(f"/api/v1/tenders/{tender_id}/exports/json/download")
            x_res = client.get(f"/api/v1/tenders/{tender_id}/exports/excel")
            p_res = client.get(f"/api/v1/tenders/{tender_id}/exports/pdf")
            j_res.raise_for_status()
            x_res.raise_for_status()
            p_res.raise_for_status()
            parsed_json = json.loads(j_res.content.decode("utf-8"))
            print(
                f"[6/6] Verified exports: JSON schema={parsed_json['schema_version']} "
                f"({len(j_res.content)} B), Excel={len(x_res.content)} B, PDF={len(p_res.content)} B"
            )
            print("=== Demo Completed Cleanly (Isolated Temp Environment) ===")


if __name__ == "__main__":
    main()
