# Troubleshooting

[Start AXIOM first](../QUICKSTART.md) · [Configuration](CONFIGURATION.md) · [Known limitations](KNOWN_LIMITATIONS.md)

| Symptom | Diagnose | Correct and verify |
| --- | --- | --- |
| Backend fails to start | Check venv Python, terminal trace and `/ready` | Install documented extras and use the API working directory. Confirm readiness. |
| Frontend fails or npm script is blocked | Check Node, lockfile installation and execution policy | On Windows use `npm.cmd --prefix apps/web ci` and `npm.cmd --prefix apps/web run dev`. Check the dashboard. |
| Migration or data path fails | Check effective database URL, directory permissions and Alembic revision | Confirm backup and target, then run the migration command in Quickstart. Verify database readiness. |
| Port occupied | Try `/ready` and `/dashboard`, or inspect `Get-NetTCPConnection -LocalPort 3000,8000` | Reuse healthy AXIOM services. Configure separate connections for concurrent runs. |
| CORS request fails | Compare browser origin with API allowlist, including host and port | Align `AXIOM_ALLOWED_ORIGINS` and browser-visible API origin. Restart after changing config. |
| Docker startup fails | Use `docker compose ps` and `docker compose logs api web` | Confirm build, resource limits, port availability and readiness. See [deployment](DEPLOYMENT.md). |
| OCR unavailable or legacy Paddle error | Check installed interpreter and recorded parser version | Use the native `intelligence` extra and a new analysis when testing obsolete artifacts. Confirm an actual OCR result, not basic readiness alone. |
| Provider key or endpoint fails | Open provider settings and test the selected model | Validate the matching backend credential and endpoint. Distinguish local Ollama from Ollama Cloud, and review OpenCode Zen's model-specific endpoint handling. |
| Model unavailable, rate limited or invalid JSON | Inspect gateway status, circuit breaker, budget and response trace | Choose an authorized compatible model or rules-only mode. Verify provider status without disclosing secrets. |
| Incorrect quantity, missed deadline or empty commercial wording | Compare source and effective revision, then check detailed findings | Reprocess under the currently documented pipeline and inspect evidence. Keep unresolved conditions visible. |
| Spreadsheet formula unresolved | Confirm formula inputs and saved workbook values | Supply valid input only through the authorized workflow. Preserve uncertainty when inputs are absent. |
| Export fails or Copilot appears stale | Inspect job status, selected tender and revision, export format and API response | Retry against the completed current revision. Compare with evidence directly. Record reproducible gaps using synthetic data. |
