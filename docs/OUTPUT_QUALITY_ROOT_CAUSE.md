# Output quality root causes

## Confirmed against the private reference run

The local input files had the base filenames rather than the numbered filenames in the brief. The archive contained a separate six-page challenge document and eight source files. The pipeline rerun uploaded the eight source files via the ordinary tender document endpoint. The official instructions were inventoried separately. The original report was four pages. The private work directory contains extracted source inventories and a visual review sheet for the two drawings and four image-only PDF pages.

| Stage | Confirmed cause | Reproduction |
| --- | --- | --- |
| OCR | The default adapter loaded PaddleOCR even when the Paddle backend was unavailable. Readiness checked only the wrapper package. Degraded ingestion could be cached as a successful parser artifact. | Inspect the original report, import the former backend on the original Python 3.14 environment, or follow the old readiness and cache code in the Git baseline. |
| Scope | Drawing tag detection accepted unlabeled identifiers as independent supply mentions. Exact tag matches to a multi-tag cluster could still fail the all-members guard when other individual tags were already in that cluster. | Rerun with working OCR and inspect requested pump entities for single-tag drawing duplicates and drawing datum labels. |
| Engineering | The proof engine grouped high-criticality commercial records by category alone, then sent those variables to the first pump solver. A category does not establish a comparable quantity or a shared obligation. | Compile two commercial clauses in the same category with dissimilar units, then inspect the old solver assertions and associated pump scope. |
| Schedule | The compliance endpoint serializes deadlines under items with title and raw_value. PDF, HTML and Excel looked for events with different field names. The deterministic extractor also routed schedule rows through technical extraction. | Compare the compliance response with exported deadlines and inspect the native schedule table. |
| Commercial rendering | Eligibility evaluations place wording, status and explanation under evaluation. The PDF read absent top-level label and explanation fields and fell back to the condition UUID. It also used eligibility evaluations as its entire commercial section. | Compare a compliance item's evaluation object with the old PDF output. |
| Export coverage | The PDF capped technically and commercially relevant sections by fixed slices. The HTML evidence appendix had a separate cap. Export limitations interpolated warning dictionaries directly into text. | Render a fixture with 40 technical and commercial records and search PDF text for the last record in each set. |
| Source control | The generic exports/ ignore rule also matched the backend application source directory. | Run git check-ignore on the directory against the baseline. |

Important unresolved areas include schedule amendment precedence, scanned multi-column table structure, workbook formula intent and observations, and the assignment of partially supported requirements to pump groups. The report changes cannot establish coverage of those areas.
