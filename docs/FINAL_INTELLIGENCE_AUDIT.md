# Intelligence red-team audit

[Status ledger](IMPLEMENTATION_STATUS.md) | [Extraction report](EXTRACTION_ACCURACY_REPORT.md)

| Severity | Attack or failure probe | Expected and observed behavior | Regression |
| --- | --- | --- | --- |
| High | Submit a real excerpt with a fabricated commercial threshold, or quote the suffix of a decimal | A plausible excerpt does not substantiate an absent literal. Semantic candidate rejection records an issue. | [Phase 4 tests](../apps/api/tests/test_phase4_extraction.py) |
| High | Return an unfamiliar pump name outside any independent acquisition evidence | Model-proposed names no longer create supply entities; unresolved technical scope cannot become effective. | [Hybrid extraction test](../apps/api/tests/test_phase4_extraction.py) |
| High | Queue ordinary early sections ahead of eligible later sections; make the first selected provider response schema-invalid | The cap applies after filtering and an isolated invalid response leaves later eligible work runnable. The degraded outcome is recorded. | [Semantic scheduling test](../apps/api/tests/test_phase4_extraction.py) |
| High | Give a non-USD financial threshold to the USD profile or express experience as a percentage | Foreign monetary values retain their currency and compare as unknown. Percentage language is not converted into an executable USD amount. | [Commercial regression](../apps/api/tests/test_phase8_compliance.py) |
| High | Ask Copilot for all financial eligibility on the private reference | The prior bid-capacity omission was reproduced in the previous run. The new run retrieves the clause with source citations. The bid-capacity formula itself is not evaluated. | Private API replay and manual source spot check |
| High | Supply private documents while default local processing is selected | The private validation job used local rules and disabled external authorization. Public commits exclude source PDFs, spreadsheets, images and output artifacts. | Private run and staged-path audit |
| Medium | Read a raster source or inspect an amended date and engineering result | OCR models loaded, the two checked deadline pairs matched, and the previous mixed-domain contradiction did not recur. | Private reference run and [engineering tests](../apps/api/tests/test_phase7_engineering_proofs.py) |
| Open | Present a qualified claim that misuses an otherwise valid number in the same excerpt | Numeric grounding is necessary but insufficient. Complete semantic consistency, provider execution, stale answers across all surfaces, and output snapshot parity still need independent verification. | [Known limitations](KNOWN_LIMITATIONS.md) |

The audit used reviewed fixtures and targeted regression paths. It does not certify production readiness, complete unseen-format accuracy or protection against every form of prompt injection.
