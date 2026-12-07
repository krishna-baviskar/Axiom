# Extraction accuracy and reliability

[Status ledger](IMPLEMENTATION_STATUS.md) | [Audit findings](FINAL_INTELLIGENCE_AUDIT.md) | [Benchmark methodology](BENCHMARKS.md)

## Scope

This increment addresses confirmed failures in model-assisted extraction, persisted routing, and financial conditions. It uses the existing ingestion, gateway, reconciliation and export paths. The larger readiness directive remains open. In particular, the system does not yet establish complete field-level recall or consistent canonical output across surfaces.

| Confirmed finding | Correction |
| --- | --- |
| The profile sliced raw context units before the semantic eligibility filter. | Full and incremental analyses pass all candidate units to a shared scheduler. It filters, ranks by recorded reasons and authority, and then applies the profile cap. Deferred work is reported in the completion message. |
| A schema-invalid response could hit the generic validation branch and end escalation. The gateway-only completion path also assumed a legacy provider instance. | Record failed structured responses at unit level, continue the remaining selected units, and report partial provider failure. Policy or budget denials still stop the affected pass. Completion records the actual provider returned by the gateway. |
| Semantic responses could supply an unsupported number, cite an unseen fragment, or promote names alone to requested supply. | Shortlist citations to the current supplied fragments, verify source quotation and numeric literals, and require independent entity evidence for effective scope. The same rules apply to incremental runs. Unbound technical claims are tentative. |
| Job entry points ignored persisted workspace routing policies in rules-only startup mode. | Pass an authorized workspace policy snapshot into full and incremental jobs. The rules-only default still applies when no policy has been saved. Provider policy, consent and job authorization remain separate controls. |
| The commercial classifier omitted bid-capacity wording. Financial and experience parsing could label other currencies or relative criteria as USD. | Recognize bid or bidding capacity as financial evidence without inventing its formula inputs. Require stated currencies for monetary predicates, preserve currency/scale, and return unknown when the USD profile cannot verify another currency. Relative criteria retain their original wording. |

## Private validation

The eight documents were uploaded through the normal API into an isolated database. The tender ran locally in rules-only mode, with external processing disabled. Source files, job telemetry, exports, and individually reviewed reference records stay in local ignored directories. The review checked the requested groups, individual tags and quantities, two original/effective schedule pairs, and the presence of source-cited bid-capacity wording in Copilot. It is a spot-checked reference, not a complete labeled corpus.

## Remaining limits

- A grounded number can still come from an unrelated phrase within the same citation. Full verification of meaning, operator, component binding, exception, qualified scope and numerical applicability remains open.
- Scheduling uses severity proxies and an explicit cap. It does not establish order-independent recall or mandatory-review completeness. Repeated transport or policy failures can still prevent semantic processing.
- Model discovery and live inference are separate checks. No live local daemon was reachable at the verified loopback endpoint. No live cloud inference was performed. The private rerun used no AI calls.
- OCR still has documented problems with the diameter symbol, dense tables and complex layouts. Existing partial reconciliation, checklist, metadata and submission-envelope limitations remain.
- Scope and evidence checks cannot establish physical feasibility without compatible source facts and offered manufacturer inputs. Forecasts and approval decisions require qualified review.
- The persisted shared output snapshot and complete reanalysis/version migration are unfinished. Cache keys were changed for extraction artifacts. Previously stored results require an explicit new analysis to pick up the new rules.

Developer and maintainer: Krishna Somnath Baviskar.

## Observed local results

- All eight private sources completed with warnings. The independent spot checks matched eight requested groups and 17 units, all member tags, the revised operating head and rated head, dosing capacity, and the two amended schedule events.
- The latest run reported 393 effective technical items and 86 commercial items. It reported 69.44% fragment accounting, 1,192 unresolved or missing items, and zero definite engineering contradictions. Fragment accounting is a disposition diagnostic, not technical recall. Output remains provisional.
- The quantity answer matched the reviewed units. The financial answer included bid capacity with source citations. These checks do not establish comprehensive retrieval for other queries.
- The four deliverables were generated from the local API. The PDFs opened and rendered, the Excel archive passed integrity checking, and the JSON was parsed and checked against the private reference.
- The frontend production build and 28 Vitest tests passed. The synthetic 20-step Playwright journey and hosted sign-in check passed on isolated loopback ports.

The before and after seed-42 quick benchmarks both reported AXIOM technical F1 of 0.345, quantity and amendment scores of 1.000, and 21 of 21 named mutations. The lower AXIOM technical F1 relative to the comparators remains an open accuracy gap. The [benchmark report](BENCHMARKS.md#hardening-comparison) records raw timings and workload limitations.

Final backend execution: 120 passed, one opt-in live external integration skipped, two warnings, in 327.85 seconds. Earlier attempts exposed mock state leakage and a security fixture relying on implicit consent. Both were corrected, and the final full suite passed with isolated provider state and explicit test consent.
