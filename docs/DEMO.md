# AXIOM Live Demonstration Guide (`docs/DEMO.md`)

## 1. Standalone CLI End-to-End Demo (Zero Database Side Effects)

Run the standalone offline demo against an ephemeral SQLite + temporary filesystem environment:

```powershell
apps\api\.venv\Scripts\python.exe scripts/run_demo.py
```

### What the Script Demonstrates Live

1. **Multi-Format Upload & Hygiene**: Validates and ingests a synthetic multi-clause centrifugal pump PDF specification paired with a multi-row Excel BOQ.
2. **Lifecycle Separation**: Consolidates `P-201A/B` (`new_equipment`, `qty=2`) cleanly apart from existing station asset `P-EXIST-01` (`existing_equipment`).
3. **Physics & Z3 Contradiction Check**: Detects that `P-201A/B` operating at `180 m3/h` @ `65 m` (`eta=75%`) requires ~`42.5 kW` shaft power, flagging the initial `37 kW` motor specification as physically undersized (`DEFINITE_CONTRADICTION`).
4. **Surgical Corrigendum + Incremental Compile**: Uploads `corrigendum_1.pdf` revising `motor_power` from `37 kW` to `55 kW`, invokes `POST /api/v1/tenders/{id}/hypercore/incremental-run`, reuses the unchanged base PDF/BOQ caches (`len(unchanged_document_ids) == 2`), records revision history, and preserves unaffected duty requirements (`180 m3/h`, `65 m`).
5. **Auditable Exports**: Downloads and verifies `axiom-export-v2` JSON, multi-sheet `.xlsx`, and `%PDF-` executive report outputs.

---

## 2. Full-Stack Interactive Browser Demo

Launch the full web UI + backend (`powershell -ExecutionPolicy Bypass -File scripts/dev.ps1`) and open:

- Landing Page (`http://127.0.0.1:3000`): Interactive Zero-Loss residual recovery showcase, hydraulic/Z3 feasibility explorer, and HyperCore architecture walkthrough.
- Launch AXIOM (`http://127.0.0.1:3000/workspace` -> `/tenders/new`): Upload synthetic documents, track live SSE stage execution (`/processing`), audit Zero-Loss coverage masks (`/zero-loss`), run counterfactual physics scenarios (`/engineering`), upload a follow-up addendum, and export validated JSON/Excel/PDF deliverables (`/export`).
