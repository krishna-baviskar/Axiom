# Configuration

[Documentation](README.md) · [Startup](../QUICKSTART.md) · [AI Gateway](AI_GATEWAY.md)

Copy [.env.example](../.env.example) for local development. [Settings](../apps/api/axiom/core/config.py) loads the repository and API dotenv files. Process environment variables take precedence. Compose supplies container storage paths explicitly. Keep real credentials in server-side runtime configuration.

| Area | Key settings |
| --- | --- |
| Binding and access | `AXIOM_DEPLOYMENT_MODE`, `AXIOM_BIND_HOST`, `AXIOM_BIND_PORT`, `AXIOM_ALLOWED_ORIGINS` |
| Storage | `AXIOM_DATABASE_URL`, `AXIOM_STORAGE_LOCATION`, `AXIOM_CACHE_LOCATION`, `AXIOM_EXPORT_LOCATION` |
| Session and credentials | `AXIOM_AUTH_MODE`, `AXIOM_AUTH_TOKEN_SECRET`, `AXIOM_CREDENTIAL_ENCRYPTION_KEY`, secure-cookie settings |
| OCR and processing | `AXIOM_OCR_ENABLED`, DPI settings, maximum PDF pages, XLSX cell and image pixel budgets, job limits and `AXIOM_DEFAULT_PROFILE` |
| AI | `AXIOM_AI_PROVIDER=rules_only`, `AXIOM_AI_MODE=local_only` defaults; approved settings and consent required for cloud use |
| Frontend | `NEXT_PUBLIC_API_BASE_URL` is browser-visible and included at build time in production |

To launch the stock Windows script, use its documented ports. Changing backend bind variables alone does not change the explicit Uvicorn arguments in that launcher.
