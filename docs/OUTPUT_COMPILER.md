# Output compilation and formats

[Documentation](README.md) · [Verification](OUTPUT_QUALITY_REPORT.md) · [API reference](API_REFERENCE.md)

| Format | Implemented projection |
| --- | --- |
| Comprehensive PDF | ReportLab A4 flow, summary and schedules, requested pump groups and scoped technical rows, readable commercial conditions, amendments, findings, unresolved disclosures, and source appendix |
| Executive PDF | Existing PDF route with `executive_summary=true`; focuses on overview and critical dated milestones |
| Excel | Workbook with pump overview, technical and commercial records, checklist, evidence, findings, revisions and ledger |
| JSON | Versioned `axiom-export-v2` response with typed rows, source references, revision data, and relational warehouse projections |

The [exports package](../apps/api/axiom/exports) builds projections from persisted tender records. For the browser download path and query parameters, see [tender workspace routes](../apps/api/axiom/api/routes/tender_workspace.py). PDF and Excel share readable commercial/schedule projection logic. Dashboard and Copilot use authorized domain records through their own routes and tools. Cross-surface parity in every field and one persisted canonical snapshot remain open.

**Illustrative record:** Pump group `SYN-101A/B`, rated head `42 m`, source `Synthetic specification, page 2`. The source link supports the extracted claim. A separate engineering finding could evaluate the offered curve when provided. Review evidence, timestamps and effective revision before using results in a quotation.
