# AXIOM Security, Privacy & Multi-User Controls (`docs/SECURITY.md`)

> [!IMPORTANT]
> AXIOM implements defense-in-depth application security, workspace isolation, file hygiene, secret encryption, and privacy controls. No formal third-party penetration test or compliance certification (e.g., SOC 2, ISO 27001) is claimed by this repository.

## 1. Deployment Modes & Fail-Closed Configuration

Configured in [`apps/api/axiom/core/config.py`](../apps/api/axiom/core/config.py):

| Mode (`AXIOM_DEPLOYMENT_MODE`) | Default Bind Host | Default Auth (`AXIOM_AUTH_MODE`) | Behavior |
|---|---|---|---|
| `local` | `127.0.0.1` | `disabled` | Single-user loopback workbench; rejects `auth_mode="disabled"` if bound to any non-loopback host (`0.0.0.0`, external IP). |
| `docker` | Configurable | Explicit env | Containerized runtime supporting `local_session` or `bearer_token`. |
| `hosted` | Configurable | Mandatory (`local_session` / `bearer_token`) | Multi-user deployment; startup fails closed if `auth_mode="disabled"` or `AXIOM_AUTH_TOKEN_SECRET` < 16 chars. |
| `production` | Configurable | Mandatory (`local_session` / `bearer_token`) | Fails closed on missing secret, `auth_mode="disabled"`, or wildcard CORS (`*`). |

## 2. Security Control Verification Checklist

- **Authentication (`apps/api/axiom/api/routes/auth.py`, `apps/api/axiom/security/passwords.py`, `apps/api/axiom/security/auth.py`)**:
  - [x] Passwords hashed with `hashlib.scrypt` (`n=16384`, `r=8`, `p=1`, per-user 16-byte random salt) and verified via constant-time `hmac.compare_digest`.
  - [x] Password minimum complexity check (`>= 10` characters with letters and digits/symbols).
  - [x] Database-backed `user_sessions` store only `SHA-256` digests of session tokens (never raw tokens).
  - [x] `HttpOnly`, `SameSite=Lax`, conditional `Secure` session cookies (`axiom_session`) with sliding activity tracking and configurable expiry (`session_ttl_minutes`).
  - [x] CSRF verification via `X-CSRF-Token` tied per session on all cookie-authenticated `POST`/`PUT`/`PATCH`/`DELETE` requests (`403 csrf_validation_failed`).
  - [x] Session revocation (`revoked_at`) + browser cache wipe (`queryClient.clear()`) on `POST /api/v1/auth/logout`.
  - [x] Zero credentials, API keys, or session secrets persisted in `localStorage` or `sessionStorage`.

- **Workspace Authorization & IDOR Prevention (`apps/api/axiom/security/auth.py`, route firewall)**:
  - [x] `WorkspaceMembership` table (`owner`, `editor`, `viewer`) enforced server-side.
  - [x] Router dependency `enforce_tender_scope_and_auth` protects every `/api/v1/tenders/{tender_id}/...` endpoint in `tenders.py` and `tender_workspace.py`.
  - [x] `/dashboard`, `/workspaces`, `/tenders`, `/benchmarks`, and `/audit-events` scope queries strictly to caller memberships.
  - [x] Cross-workspace IDOR attempts (`GET`, `POST`, `DELETE`) fail server-side with `403 workspace_access_denied` and log a denied `AuditEvent`.
  - [x] System runtime settings, credential updates/deletions, and Ollama host probes require `admin` role in authenticated deployments (`require_admin_or_local`).

- **File Security & Storage Confinement (`apps/api/axiom/ingestion/`, `apps/api/axiom/security/files.py`, `apps/api/axiom/security/maintenance.py`)**:
  - [x] Magic-byte inspection (`mime_detector.py`) blocking PE/ELF/Mach-O/shebang payloads regardless of filename suffix.
  - [x] OOXML macro detection blocking `.xlsx` files carrying `xl/vbaProject.bin`, `xl/activeX/`, `xl/macrosheets/`, or embedded scripts.
  - [x] Upload size (`max_upload_mb`), streaming chunked cap, request body size (`max_request_body_mb` -> `413`), page limit (`max_pdf_pages`), cell budget (`max_xlsx_cells_per_sheet`), image pixel cap (`max_image_pixels`), and processing timeout (`processing_timeout_seconds`).
  - [x] Safe ZIP expansion (`archive_handler.py`) rejecting traversal (`..`), absolute paths, null bytes, symlinks, nesting > `max_depth`, compression-ratio bombs, and oversized extracted byte totals.
  - [x] Filename sanitization + `resolve_confined_path` + UUID storage keys + quarantine directory outside storage root.
  - [x] Managed temporary directories (`_tmp`) wiped deterministically and stale/abandoned uploads cleaned via `run_privacy_cleanup`.
  - [x] Controlled downloads stream with `X-Content-Type-Options: nosniff` and `Content-Security-Policy: sandbox; default-src 'none'`.
  - [x] Documents are parsed as passive data; macros, scripts, and formulas/embedded actions are never executed.

- **AI Extraction & Network Security (`apps/api/axiom/security/prompt_guard.py`, `apps/api/axiom/security/network.py`)**:
  - [x] Uploaded document text treated strictly as passive untrusted data wrapped in `<<<UNTRUSTED_TENDER_DOCUMENT_DATA_START/END>>>` markers (`spoof` markers stripped inside context formatting).
  - [x] Prompt-injection patterns (`prompt_override_attempt`, `role_escalation_marker`, `tool_invocation_marker`, `secret_exfiltration_attempt`, `markup_script_tag`) scanned while leaving source evidence immutable.
  - [x] Constrained JSON-schema structured extraction without exposing tool execution, filesystem, shell, or arbitrary network primitives.
  - [x] Pre-persistence claim validation (`validate_ai_output_claim`) drops AI claims with directive payloads or ungrounded quoted excerpts.
  - [x] `privacy_mode="local_strict"` blocks outbound cloud provider calls even when per-run `external_data_authorized=true` is passed; explicit `"authorized_escalation"` + per-run consent are both required.
  - [x] SSRF prevention (`validate_provider_endpoint`) validates host allowlists (`allowed_ollama_hosts`, `allowed_external_ai_hosts`), blocks metadata (`169.254.0.0/16`) & disallowed private IPs after DNS resolution, rejects embedded URL credentials, and sets `follow_redirects=False`.

- **Secret Management (`apps/api/axiom/security/credentials.py`, `apps/api/axiom/security/redaction.py`)**:
  - [x] Write-only server-side API credentials stored encrypted at rest using Fernet authenticated encryption (`_runtime/runtime_credentials.enc`), keyed by `AXIOM_CREDENTIAL_ENCRYPTION_KEY` / `AXIOM_AUTH_TOKEN_SECRET` (or local `0600` master key file).
  - [x] Redacting JSON logger (`RedactingJsonFormatter`), redacted exception payloads, and redacted audit metadata scrub keys (`sk-...`, `AIza...`, `Bearer ...`, cookies, CSRF tokens, passwords).
  - [x] Explicit credential deletion (`DELETE /api/v1/settings/credentials/{provider}`).

- **Container & Operational Hardening (`infrastructure/docker/`, `compose.yaml`, `compose.hosted.yaml`)**:
  - [x] Both `api.Dockerfile` (`axiom` UID 1000) and `web.Dockerfile` (`node` UID 1000) execute as non-root container users with `no-new-privileges:true` and bounded CPU/memory limits.
  - [x] Default `compose.yaml` binds ports strictly to `127.0.0.1`; public/team deployment via `compose.hosted.yaml` fails closed unless `AXIOM_DEPLOYMENT_MODE=production`, `AXIOM_AUTH_MODE=local_session`, non-empty secrets (`AXIOM_AUTH_TOKEN_SECRET`, `AXIOM_CREDENTIAL_ENCRYPTION_KEY`), `AXIOM_SESSION_COOKIE_SECURE=true`, and explicit non-wildcard `AXIOM_ALLOWED_ORIGINS` are supplied.

## 3. Threat Model Matrix

| Threat / Attack Vector | Trust Boundary Crossed | Mitigations Implemented | Verification Coverage |
|---|---|---|---|
| **Prompt Injection in Tender Text / Cells / Scans** | Untrusted uploaded bytes -> Extraction / AI prompt context | `scan_untrusted_text_flags`, delimiter wrapping (`<<<UNTRUSTED_TENDER_DOCUMENT_DATA_START/END>>>`), marker stripping, no AI tool execution, `validate_ai_output_claim` grounding gate | `test_phase12_security_privacy.py`, `prompt_injection_text` mutation |
| **Malicious Uploads (Zip Bombs, Macros, Polyglots, Path Traversal)** | Browser multipart upload -> `upload_manager.py` & parsers | Magic-byte binary blocking (`PE`/`ELF`/`Mach-O`), OOXML macro blocking (`vbaProject.bin`, `activeX`), ZIP depth/ratio/symlink limits, UUID storage keys, `resolve_confined_path`, pixel/page/cell caps | `test_phase3_ocr_and_security.py`, `test_config_and_security.py` |
| **Cross-Workspace IDOR / Privilege Escalation** | HTTP client -> FastAPI route dependencies | `WorkspaceMembership` RBAC, `enforce_tender_scope_and_auth`, scoped list/graph/dashboard queries, `require_admin_or_local`, denied `AuditEvent` logging | `test_phase12_security_privacy.py` |
| **Cookie Session Hijacking & CSRF** | Cross-origin browser request -> Cookie-auth endpoints | `HttpOnly` + `SameSite=Lax` + configurable `Secure` cookies, SHA-256 session digests, per-session `X-CSRF-Token`, zero secrets in `localStorage` | `test_phase12_security_privacy.py`, hosted Playwright E2E |
| **SSRF via AI Endpoint Overrides** | Admin runtime config -> Outbound HTTP client | `validate_provider_endpoint` allowlists (`allowed_ollama_hosts`, `allowed_external_ai_hosts`), post-DNS private/metadata IP blocking (`169.254.0.0/16`), embedded credential rejection, `follow_redirects=False` | `test_phase12_security_privacy.py`, `test_phase4_providers.py` |
| **Confidential Data Leakage to External LLMs** | Server runtime -> Cloud AI APIs | `rules_only` default, `privacy_mode="local_strict"` hard block, dual-opt-in (`authorized_escalation` + per-run `external_data_authorized=true`), redacted logs, `DELETE` purge & privacy cleanup | `test_phase12_security_privacy.py` |

- **Privacy & Operational Controls (`apps/api/axiom/api/routes/privacy.py`, `apps/api/axiom/main.py`, `apps/web/next.config.ts`)**:
  - [x] Full deletion of tender packs (`DELETE /api/v1/tenders/{id}`), individual documents, individual export artifacts (`DELETE .../exports/{id}`), HyperCore caches, expired sessions, and retention-expired packs (`POST /api/v1/privacy/cleanup`).
  - [x] Workspace-scoped security & privacy `AuditEvent` logging across auth, IDOR denials, quarantines, deletions, settings, and exports.
  - [x] Sliding-window HTTP rate limiter (`429` + `Retry-After`) + stricter login/register rate cap, concurrent job cap (`max_concurrent_jobs`), restricted CORS methods/headers (no wildcard origins), security headers on backend & Next.js responses, and CI dependency scanning (`pip-audit`, `npm audit`, `scripts/axiom.py audit-deps`).

## 4. Data Boundary: What Stays Local vs. What Leaves the Machine

| Data / Artifact | `rules_only` (Default) | `ollama_local` (Verified Local Weights) | External Cloud (`ollama_cloud`, `openrouter`, `opencode_zen`, `gemini`, `openai_compatible` — ONLY with `AXIOM_ALLOW_CLOUD_PROCESSING=true`, workspace provider consent & `external_data_authorized=true`) |
|---|---|---|---|
| Raw uploaded PDF / XLSX / PNG / JPG binaries | **Local only** (`storage_location`) | **Local only** | **Local only** (raw binaries never uploaded) |
| Encrypted API credentials (`_runtime/*.enc`) | **Local only** | **Local only** (local runtime requires zero API key) | Used server-side in auth header only; masked in API responses (`abcd...wxyz`) |
| Extracted DB records, ledger, proofs, audit logs | **Local only** (`database_url`) | **Local only** | **Local only** |
| Generated Excel / PDF / JSON exports | **Local only** (`export_location` / download) | **Local only** | **Local only** |
| Ambiguous clause text / drawing crops queued for semantic escalation | **Never leaves** (rules fallback) | Loopback / `AXIOM_ALLOWED_OLLAMA_HOSTS` only (`:cloud` delegates blocked under `local_only`) | Minimal delimited `[FRAG:...]` excerpts transmitted over TLS to SSRF-validated allowlisted hosts (`openrouter.ai`, `ollama.com`, `opencode.ai`, `generativelanguage.googleapis.com`, `api.openai.com`) |

## 5. Documented Remaining Limitations

1. **In-Memory Rate Limiter Scope**: `SlidingWindowRateLimiter` stores sliding windows per Python worker process. Multi-worker / multi-replica cloud deployments behind a load balancer should back rate limiting with Redis or an ingress API gateway.
2. **Local Key Management**: When `AXIOM_CREDENTIAL_ENCRYPTION_KEY` and `AXIOM_AUTH_TOKEN_SECRET` are omitted in local single-user mode, `_runtime/.master.key` protects credentials at rest on local disk (`0600` POSIX permissions); hosted deployments MUST supply an external KMS-injected `AXIOM_AUTH_TOKEN_SECRET` and `AXIOM_CREDENTIAL_ENCRYPTION_KEY`.
3. **Enterprise SSO / MFA / Email Reset**: Hosted mode implements first-party `scrypt` authentication with database-backed `HttpOnly` sessions; SAML/OIDC SSO federation, TOTP MFA, and outbound SMTP password reset workflows are intentionally out of scope for Phase 12.
4. **Offline Vulnerability Feed Check**: Automated `pip-audit` and `npm audit` advisory lookups require outbound internet connectivity during CI execution (`.github/workflows/ci.yml`); offline local environments run `pip check` structural dependency consistency verification cleanly without fabricating vulnerability-free assertions.
