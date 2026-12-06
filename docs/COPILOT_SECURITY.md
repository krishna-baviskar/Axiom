# AXIOM Copilot Security & Privacy Model (`docs/COPILOT_SECURITY.md`)

AXIOM Copilot treats every user message, tender document clause, extracted text fragment, frontend selection identifier, and LLM output as **untrusted data**.

## 1. Access Control & Tenant Isolation

- **Fail-Closed Workspace RBAC**: Every `/api/v1/copilot/*` endpoint verifies caller authentication (`get_current_principal`), CSRF headers on mutating routes (`POST`, `PATCH`, `DELETE`), and workspace/tender authorization (`resolve_authorized_workspace_and_tender` -> `403/404` on cross-workspace access).
- **Untrusted Frontend Context Sanitization (`validate_page_context_ids`)**: Selection identifiers supplied by the browser (`selected_pump_id`, `selected_requirement_id`, `selected_document_id`, `selected_evidence_id`, `selected_fragment_id`, `selected_finding_id`, `attached_document_ids`) are checked against the authorized `(workspace_id, tender_id)` before any query executes. Foreign or invalid IDs are nullified and logged.

## 2. Prompt Injection & Secret Protection

- `sanitize_user_question` applies `scan_untrusted_text_flags` (`axiom/security/prompt_guard.py`) to detect instruction overrides, shell execution markers (`run_command`, `os.system`), role escalation, and key-exfiltration attempts.
- All tool outputs passed to AI Gateway LLMs are fenced inside `<<<UNTRUSTED_TENDER_DOCUMENT_DATA_START>>> ... <<<UNTRUSTED_TENDER_DOCUMENT_DATA_END>>>`.
- `sanitize_markdown_and_secrets` applies `redact_sensitive_text` plus API-key regex scrubbing before storing or emitting responses, and the frontend `parseSafeMarkdownLines` renders plain text React nodes with `<script>`, `<iframe>`, `javascript:`, and inline event handlers stripped cleanly.

## 3. Shared Universal AI Gateway Privacy Enforcement

- Copilot never bypasses `AIGateway` privacy or spend limits (`local_only` default, `allow_cloud_processing=false`, `allow_paid_models=false`).
- If cloud inference is blocked by privacy policy, Copilot falls back to authorized local models or deterministic verified tool summaries cleanly with an explicit limitation disclosure.

## 4. Safe Actions & Navigation Allowlisting

- Both backend `action_policy.py` and frontend `action-registry.ts` restrict clickable `CopilotUIAction` targets strictly to relative internal workspace prefixes (`/dashboard`, `/tenders`, `/benchmarks`, `/workspace`, `/settings`, `/hypercore`, `/docs`, `/api/v1/tenders/...`). External HTTP/HTTPS URLs and `javascript:` URIs are rejected, and export/state-changing actions require explicit modal confirmation (`CopilotConfirmation`).
