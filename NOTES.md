# AXIOM submission notes

[Run AXIOM first](QUICKSTART.md) · [Evaluator guide](docs/EVALUATOR_GUIDE.md) · [Challenge mapping](docs/CHALLENGE_REQUIREMENTS_MAPPING.md)

Krishna Somnath Baviskar developed AXIOM individually with AI-assisted development where applicable. The project addresses industrial pump tender evaluation, where technical data, commercial terms, addenda and evidence must remain connected through review.

## Approach and design rationale

The modular monolith keeps ingestion, evidence, extraction, authority, validation and export logic in one local deployment with explicit domain boundaries. Deterministic document and engineering routines handle repeatable tasks. Optional semantic assistance is policy-controlled and its outputs go through evidence checks. HyperCore manages execution profiles, invalidation and bounded jobs. The application retains separate records for extracted facts, findings and hypothetical scenarios.

## Defects repaired and open work

The project replaced the missing Paddle runtime with RapidOCR on the native intelligence install, filtered drawing-only tags from supply grouping, matched schedule amendments without equating unrelated clauses, separated commercial conditions from engineering constraints, and improved the reports. The locally reprocessed reference verified supply identities, quantities and selected deadlines. Commercial completeness, full source coverage and a shared output snapshot remain open. [Output verification](docs/OUTPUT_QUALITY_REPORT.md) · [Root causes](docs/OUTPUT_QUALITY_ROOT_CAUSE.md)

The synthetic benchmark and tests report observed outcomes for specific inputs. Current single-seed benchmark figures and their limits appear in [Benchmarks](docs/BENCHMARKS.md). [Testing](docs/TESTING.md) records suite versions and verification scope. Confidential challenge documents and derived private fixtures remain outside the submission package.
