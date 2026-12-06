# Deployment

[Documentation](README.md) · [Quickstart](../QUICKSTART.md) · [Security](SECURITY.md)

[Compose](../compose.yaml) publishes the API and web service on loopback and mounts the named `axiom_runtime` volume for API data. [The API Dockerfile](../infrastructure/docker/api.Dockerfile) applies migrations before starting Uvicorn. It installs the `vision` extra, so the default image should be treated as degraded for RapidOCR. The native OCR-equipped run used the `intelligence` extra.

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f api web
docker compose restart api web
docker compose down
```

After updating an authorized checkout, review dependency and migration changes, back up required data, then run `docker compose up --build -d`. Normal `down` preserves the named volume. If an operator intends to erase runtime data, confirm a backup and the Compose project identity before using volume removal. Do not pass credentials as frontend build arguments.

For an exposed deployment, review [compose.hosted.yaml](../compose.hosted.yaml), set provisioned secrets and allowed origins, use TLS at the deployment boundary, verify sign-in and authorization, and review backup/retention policy. The override has deployment-specific assumptions and is not a complete hosted operational runbook. Container execution was unavailable on the documentation workstation.
