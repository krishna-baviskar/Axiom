"""Health, readiness, and non-secret runtime capability routes."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    HealthResponse,
    ReadinessCheckItem,
    ReadinessResponse,
    SystemInfoResponse,
)
from axiom.core.config import Settings
from axiom.core.logging import request_id_ctx
from axiom.persistence.database import check_database_readiness, check_storage_writable
from axiom.persistence.repositories import SqlAlchemyWorkspaceRepository
from axiom.security.auth import AuthPrincipal, accessible_workspace_ids, get_current_principal

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, operation_id="getHealth")
def get_health(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Process liveness endpoint."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.api_version,
        request_id=request_id_ctx.get(),
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/ready", response_model=ReadinessResponse, operation_id="getReadiness")
def get_readiness(
    request: Request,
    settings: Settings = Depends(get_app_settings),
):
    """Verify database migrations and controlled file storage readiness."""
    checks: list[ReadinessCheckItem] = []

    db_ready = False
    try:
        db_ready, missing_tables = check_database_readiness(request.app.state.db_engine)
        if db_ready:
            checks.append(
                ReadinessCheckItem(
                    name="database",
                    healthy=True,
                    detail="Database connection healthy and core schema tables verified.",
                )
            )
        else:
            checks.append(
                ReadinessCheckItem(
                    name="database",
                    healthy=False,
                    detail=f"Missing migrated tables: {', '.join(missing_tables)}",
                )
            )
    except Exception as exc:
        checks.append(
            ReadinessCheckItem(
                name="database",
                healthy=False,
                detail=f"Database probe failed ({type(exc).__name__}).",
            )
        )

    storage_ready = False
    try:
        storage_ready = check_storage_writable(settings.storage_location)
        checks.append(
            ReadinessCheckItem(
                name="storage",
                healthy=True,
                detail="Controlled file storage location is writable.",
            )
        )
    except Exception as exc:
        checks.append(
            ReadinessCheckItem(
                name="storage",
                healthy=False,
                detail=f"Storage probe failed ({type(exc).__name__}).",
            )
        )

    overall_ready = db_ready and storage_ready
    payload = ReadinessResponse(
        status="ready" if overall_ready else "not_ready",
        database_ready=db_ready,
        storage_ready=storage_ready,
        checks=checks,
        request_id=request_id_ctx.get(),
        timestamp=datetime.now(timezone.utc),
    )
    if not overall_ready:
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))
    return payload


@router.get("/api/v1/system/info", response_model=SystemInfoResponse, operation_id="getSystemInfo")
def get_system_info(
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> SystemInfoResponse:
    """Return non-secret system capabilities and active degraded modes."""
    degraded: list[str] = []
    if settings.ai_provider == "rules_only":
        degraded.append("AI extraction configured in deterministic rules_only mode.")
    if settings.ocr_enabled and any(importlib.util.find_spec(pkg) is None for pkg in ("rapidocr", "onnxruntime")):
        degraded.append("OCR requires RapidOCR and ONNX Runtime.")
    if importlib.util.find_spec("pymupdf") is None:
        degraded.append("PyMuPDF is not installed; PDF processing uses fallback adapters.")
    if importlib.util.find_spec("pint") is None:
        degraded.append("Pint unit library is not installed yet.")
    if importlib.util.find_spec("z3") is None:
        degraded.append("Z3 solver is not installed yet.")

    workspace_repo = SqlAlchemyWorkspaceRepository(db)
    allowed = accessible_workspace_ids(db, principal)
    ws_count = workspace_repo.count() if allowed is None else len(allowed)
    summary = settings.safe_summary()
    return SystemInfoResponse(
        **summary,
        workspace_count=ws_count,
        degraded_modes=degraded,
    )
