# AXIOM Universal AI Gateway (`docs/AI_GATEWAY.md`)

[Start with the provider setup guide](PROVIDER_SETUP.md).

**AXIOM Universal AI Gateway** routes every optional semantic extraction, ambiguity resolution, vision inspection, verification challenge, and pre-bid clarification task through one unified, privacy-first, cost-aware interface (`apps/api/axiom/providers/gateway.py`) built cleanly atop `HyperCore`'s `ModelRouter` and `HyperCoreCacheStore`.

Deterministic parsing, Pint/Decimal normalization, Z3 constraint proofs, Kleene compliance trees, and double-entry Zero-Loss reconciliation **never** delegate numerical proofs or mandatory obligations to an LLM and remain 100% functional with zero external providers (`AXIOM_AI_MODE=local_only`).

---

## 1. Supported Providers & Official Wire Protocols

| Provider ID | Endpoint Base URL (Default) | Auth Mechanism | Wire Protocol(s) | Locality & Privacy |
|---|---|---|---|---|
| `ollama_local` | `http://localhost:11434` | None (local loopback daemon) | `/api/tags`, `/api/show`, `/api/chat` | Strictly local weights (`is_truly_local=true`). Tags referencing `:cloud` or `remote_host` are separated and **blocked** under `local_only`. |
| `ollama_cloud` | `https://ollama.com` | `Authorization: Bearer <OLLAMA_CLOUD_API_KEY>` | `/api/tags`, `/api/chat` (independent of local Ollama) | External cloud. Bounded syntactic JSON extraction/repair + strict Pydantic/schema validation applied cleanly. |
| `openrouter` | `https://openrouter.ai/api/v1` | `Authorization: Bearer <OPENROUTER_API_KEY>` (+ optional attribution headers) | `/auth/key`, `/models`, `/chat/completions` (`response_format`, `provider.require_parameters`) | External cloud. Models, capabilities, context limits, and free/paid pricing retrieved dynamically from `/models` (zero hardcoded free lists). |
| `opencode_zen` | `https://opencode.ai/zen/v1` | `Authorization: Bearer <OPENCODE_ZEN_API_KEY>` + `x-api-key` for `/messages` | Protocol-dispatched per model family (`OPENCODE_ZEN_PROTOCOL_CATALOG_VERSION = "2026-12-zen-v1"`): `gpt-*` -> `/responses`, `claude-*` -> `/messages`, `gemini-*` -> `/models/{id}:generateContent`, open-weights (`glm-*`, `kimi-*`, `qwen*`, `big-pickle`) -> `/chat/completions` | External cloud. Unpriced models marked `unknown` cleanly (never assumed permanently free). |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta` | `x-goog-api-key: <GEMINI_API_KEY>` | `/models`, `:generateContent`, `:streamGenerateContent?alt=sse` (`responseSchema` + `responseMimeType`) | External cloud. Supports vision `inline_data` & 1M+ token contexts. |
| `openai_compatible` | `CUSTOM_AI_BASE_URL` or `https://api.openai.com/v1` | `Authorization: Bearer <CUSTOM_AI_API_KEY>` | `/models`, `/chat/completions` | External cloud (or explicit allowlisted custom endpoint). Subject to strict SSRF validation. |

> [!IMPORTANT]
> **Coding Agents Are Not Runtime Inference Providers**: Development agents cannot fulfill runtime tenant inference; configure explicit local Ollama weights or explicit API credentials in the server environment / Workspace Settings UI.

---

## 2. Environment Configuration (`.env.example`)

- **Credentials & Endpoints**: `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OLLAMA_CLOUD_API_KEY`, `OLLAMA_CLOUD_BASE_URL`, `OLLAMA_LOCAL_BASE_URL`, `OPENCODE_ZEN_API_KEY`, `OPENCODE_ZEN_BASE_URL`, `GEMINI_API_KEY`, `CUSTOM_AI_BASE_URL`, `CUSTOM_AI_API_KEY`.
- **Gateway Controls**:
  - `AXIOM_AI_MODE=local_only` (`local_only` | `free_only` | `cost_aware` | `quality_first` | `manual`)
  - `AXIOM_ALLOW_CLOUD_PROCESSING=false`
  - `AXIOM_ALLOW_PAID_MODELS=false`
  - `AXIOM_AI_MAX_RETRIES=2`
  - `AXIOM_AI_TIMEOUT_SECONDS=120`
  - `AXIOM_AI_MAX_CONCURRENT_REQUESTS=2`
  - `AXIOM_AI_MAX_COST_PER_TENDER=0`

Credentials uploaded in the UI are encrypted at rest with Fernet (`_runtime/runtime_credentials.enc`, `0600` permissions) keyed by workspace (`gw:<workspace_id>:<provider_id>:api_key`), masked cleanly (`abcd...wxyz`) in API responses, and omitted from default application logs and execution traces.

---

## 3. Intelligent Task Routing & Fallback Logic

1. **13 Mapped AXIOM Intelligence Tasks**:
   - Extraction & verification (11 tasks): `document_classification`, `technical_requirement_extraction`, `commercial_requirement_extraction`, `pump_identity_resolution`, `complex_clause_interpretation`, `corrigendum_resolution`, `residual_semantic_extraction`, `reverse_tender_reconstruction`, `competing_evidence_verification`, `clarification_generation`, and `image_and_drawing_understanding`.
   - Phase 18 Copilot (2 tasks): `copilot_reasoning` and `copilot_summarization`, configurable per workspace so Copilot can run on stronger authorized models or deterministic-only mode independently from extraction defaults (`docs/COPILOT_ARCHITECTURE.md`).
2. **Deterministic Bypass**: Simple clear obligations bypass LLM inference completely (`Tier 0`) when deterministic confidence and evidence alignment satisfy verification rules.
3. **10-Factor Candidate Selection (`hypercore/model_router.py`)**: Privacy authorization, required capabilities (`vision`, `json_schema`), context capacity, circuit availability, remaining tender budget, rate-limit cooldown, measured historical extraction reliability, historical latency, estimated cost, and user preferences/preset profile (`Local Private`, `Free Cloud`, `Balanced`, `High Accuracy`, `Custom`).
4. **Constraint-Preserving Ordered Fallback (`fallback_manager.py`)**:
   - Preserves task context, required capabilities, JSON schema, privacy restrictions, `allow_paid_fallback`, and budgets across every fallback transition.
   - Retries boundedly with jitter while honoring HTTP `Retry-After` headers.
   - Stops immediately on wrong credentials (`401/403 -> auth_failed`) or privacy denials — **never** falls back to unauthorized external providers to bypass local privacy or paid-fallback restrictions, and never rotates credentials to circumvent rate limits.
   - Circuit breakers (`circuit_breaker.py`) maintain 7 operational states (`healthy`, `degraded`, `rate_limited`, `temporarily_unavailable`, `auth_failed`, `circuit_open`, `recovering`) and isolate failures using pooled `httpx.Client` connections.

---

## 4. Privacy Controls, Caching & Honesty Boundaries

- **Explicit Cloud Consent**: Every cloud provider requires both `allow_cloud_processing=true` AND an explicit acknowledged `CloudConsentRecord` explaining provider identity, fragment-only scope (`<<<UNTRUSTED_TENDER_DOCUMENT_DATA_START/END>>>`), third-party hosting, retention settings, and cost expectations.
- **Provider-Aware HyperCore Cache (`hypercore/cache_keys.py`)**: Keys (`ai_outputs` namespace) hash `workspace_id`, `provider_id`, `model_id`, `model_revision`, `prompt_version`, `input_content_hash`, `schema_version`, `generation_params` (`temperature`, `max_tokens`, `protocol`), and `privacy_scope`. Invalid JSON/error responses are never cached or returned as success.
- **Unknown Pricing Honesty**: Any model without explicit zero prompt+completion pricing (including unpriced OpenCode Zen, Ollama Cloud, or custom endpoints) is marked `pricing_status="unknown"` (`estimated_cost=null`) and blocked under `free_only` rather than falsely treated as `$0.00`.

---

## Workspace policy and semantic scheduling

Full and incremental tender jobs read the authorized workspace's persisted routing policy when available. With no saved policy and a rules-only runtime, extraction remains deterministic. A saved policy does not grant external authorization. Workspace and provider consent, execution mode and per-job authorization still apply.

The extraction path applies the unit cap after filtering eligible context units. A schema-invalid response is recorded against its unit, and the pass can continue with remaining selected units. Model-only pump names and ungrounded claims cannot become effective supply evidence through this path. See [the extraction verification report](EXTRACTION_ACCURACY_REPORT.md).

## 5. Known Limitations

1. **In-Memory Rate & Circuit Window Scope**: Circuit breakers and provider semaphores track live health per worker process alongside `AIProviderHealthSnapshot` SQLite persistence; horizontal multi-replica cloud deployments should back shared quotas with Redis.
2. **Dynamic Discovery Dependence**: Live model catalogs (`GET /api/v1/providers/{id}/models`) require outbound access to allowlisted endpoints (`openrouter.ai`, `ollama.com`, `opencode.ai`, `generativelanguage.googleapis.com`) and valid credentials; offline air-gapped hosts discover installed local Ollama tags only and surface non-fatal diagnostics otherwise.
3. **Cloud Model Tag Detection on Local Ollama**: Detection of `:cloud` proxies inspects tag suffixes and `/api/show` `remote_host`/`remote_model`; non-standard Ollama manifests without `remote_host` metadata rely on hostname allowlists (`AXIOM_ALLOWED_OLLAMA_HOSTS`).
