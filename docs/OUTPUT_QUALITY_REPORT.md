# Output quality verification

This increment is provisional. It addresses confirmed faults in OCR, scope resolution, the engineering solver, schedule and commercial projections, and report generation. The private tender remains a reference case. Runtime logic contains no expected sample answers.

## Implementation and files

- OCR uses bundled RapidOCR ONNX models in the existing adaptive runner. Ingestion keeps warning context and retries degraded OCR instead of caching it as successful. This touched ingestion ocr_adapter, pdf_parser, image_parser, pipeline and package exports, HyperCore adaptive_ocr and cache_keys, API readiness, and pyproject.
- Pump registry requires supply context before promoting a drawing label. Engineering constraints, models, solver adapter and validation pipeline separate engineering and commercial logic and keep strict inequalities exact using Decimal and Z3.
- The structured extractor, deadline tracker, amendment parser and amendment resolver preserve schedule text and separate schedule event types. Amendment verification must check both the original and revised provisions against the source.
- The PDF, HTML and Excel use shared readable commercial and schedule projections. The PDF renders supply groups with tag membership, scoped technical sections, source labels, amendment history, an evidence appendix and a provisional label. The authenticated existing PDF endpoint accepts executive_summary=true. JSON projects eligibility truth from the nested evaluation record. Copilot uses the existing allowlisted compliance tools with a financial eligibility category filter and a bumped answer cache version.
- Tests touched phase3 OCR/security, phase7 engineering proofs and phase13 exports. The source-control exception exposes the previously ignored backend exports package while confidential files retain their private ignore rule.

## Reference review

The base-name archive yielded eight tender sources plus a separate six-page challenge instruction PDF. The eight were uploaded through AXIOM to a new local database. The original report was four pages and displayed 387 effective technical records, 66.4% fragment accounting, 1,062 unresolved items, no explicit deadlines, commercial UUIDs and a Z3 contradiction. Those are observed report values rather than checked ground truth.

The private inventory records PDF text page by page, worksheet values and formula strings, and image sizes. Visual review covered the two drawings and four image-only PDF pages. The private ground truth lists the eight supply groups and their tag sets from the main tender, with BOQ and drawing cross-checks, and selected amendment values from the original and revised columns. It does not cover every accepted field. The application reprocessed all eight documents locally in rules-only mode.

RapidOCR loaded the packaged detector, orientation classifier and recognition models. Its smoke test read a real rendered decimal label and validated pixel bounds. Application telemetry recorded 43 fragments for the scanned inventory page, 122 fragments across the two scanned site pages, and 33 and 32 spatial nodes for the JPEG and PNG drawings. The main tender also had an image-only page. Recognition and fragment counts do not establish word-level OCR accuracy or table reconstruction.

## Observed progress

The first OCR-enabled run promoted extra bare drawing tags into 15 supply groups. A subsequent fresh run matched all eight source-confirmed groups, all 17 individual tags and 17 requested units, with 393 effective technical records and 85 commercial records. It recorded 69.37% fragment accounting, 1,196 unresolved or missing items, 41 clarifications, zero definite engineering contradictions and eight indeterminate engineering inputs. Fragment accounting is not extraction recall. The unresolved count remains elevated.

The exported compliance section now displays the source obligation and eligibility status. The pump sections display their member tags and technical source references. The export smoke test uses a synthetic case with 40 records to verify that the PDF retains a technical record and a commercial record beyond the former caps.

## Remaining acceptance work

A stored TenderOutputSnapshot shared by the dashboard and Copilot, a complete output quality gate, validated metadata and project-title compilation, full pump-wise field reconciliation, verified workbook observation and bidder-input handling, executable eligibility ground truth, document-envelope checklist completeness and progress state, and validated clarification reduction remain open. The source-ground-truth harness verifies supply identity and quantity only. Commercial, technical, OCR and amendment coverage require further clause-by-clause evaluation. Live external AI execution was outside this private rules-only run. Published files must be treated as provisional as long as those gaps remain.

## Final reference rerun

The final analysis job completed with warnings, using eight parser cache misses and zero hits. It retained the supply, requirement and engineering counts above. The original and amended bid closing date and time and technical opening date and time matched the side-by-side source values. The private runner now asserts both pairs. Effective clear-water rated head, clear-water operating head range and dosing capacity matched the revised source values by spot check. The previous-value summary for the head range still shows only the lower bound, even though the original source wording contains the full range.

The local worksheet checks found 11 worksheets with the existing export validator. PDF spot checks covered A4 page sizes and the first two rendered pages. The full dossier grows with evidence and unresolved records, and its current layout has no table of contents or pump comparison matrix with hydraulic and driver fields.

The final API downloads returned a one-page executive PDF, a 107-page comprehensive PDF, Excel and JSON. A4 media boxes and text coordinates were verified on all 108 PDF pages, with no extracted words outside the page bounds. Visual checks covered the first two comprehensive pages and the executive summary. This does not verify every layout or identify all possible overlaps. The cover still uses the upload title because source metadata compilation remains incomplete.

Four questions executed through the ordinary Copilot endpoint in local rules-only mode. The quantity answer returned 17 units across eight groups. The clear-water pump and amendment questions returned structured records with citations. The financial eligibility answer retrieved turnover and net-worth conditions, but the source at Clause 3.1(c) also requires a bid-capacity calculation and Copilot omitted it. A verified deterministic response status does not establish complete coverage. The sample contains an explicit OR between three experience alternatives. Its complete logical reconstruction remains unverified.

The private artifacts, source inventory, visual review and spot-check assertions are under the ignored benchmarks/private/output-quality directory. The untouched inputs remain in Downloads.

## Test ledger

- Affected backend suites for ingestion, real OCR, authority, proof, compliance, exports and generalization smoke cases: 36 passed, one warning in 61.10 seconds.
- Final Copilot and export suites: 22 passed, two warnings in 31.74 seconds.
- Vitest: 28 passed across six test files.
- Playwright: the default command found port 8000 occupied. Running the same workflow with isolated loopback ports passed the full 20-step journey and the hosted authentication check. The alternate run used the existing production frontend build. It left the user's existing services running.
- Local OCR smoke on PNG, 90-degree-rotated JPEG and rasterized image-only PDF recognized all three decimal quantities, the degree character and superscript cubic character, and returned boxes inside each source frame. The diameter symbol was misread in all three formats. Its numerical label was retained. This is a known OCR fidelity gap.
- Full backend suite: 116 passed, one skipped, two warnings in 308.07 seconds. The skipped case was the opt-in live external AI integration.
