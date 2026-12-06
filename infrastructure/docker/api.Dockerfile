FROM python:3.13-slim

WORKDIR /app/apps/api

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AXIOM_DEPLOYMENT_MODE=docker \
    AXIOM_BIND_HOST=0.0.0.0 \
    AXIOM_BIND_PORT=8000

RUN apt-get update && \
    apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 1000 axiom && \
    useradd --uid 1000 --gid 1000 --create-home axiom && \
    mkdir -p /var/lib/axiom/data /var/lib/axiom/storage /var/lib/axiom/cache /var/lib/axiom/exports /var/lib/axiom/_runtime && \
    chown -R axiom:axiom /var/lib/axiom

COPY apps/api/pyproject.toml /app/apps/api/pyproject.toml
COPY apps/api/alembic.ini /app/apps/api/alembic.ini
COPY apps/api/migrations /app/apps/api/migrations
COPY apps/api/axiom /app/apps/api/axiom

RUN pip install --no-cache-dir ".[vision]" && chown -R axiom:axiom /app

USER axiom

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn axiom.main:app --host 0.0.0.0 --port 8000"]
