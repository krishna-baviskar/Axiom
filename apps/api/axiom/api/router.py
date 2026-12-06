"""Centralized FastAPI route registration."""

from __future__ import annotations

from fastapi import APIRouter

from axiom.api.routes.ai_gateway import router as ai_gateway_router
from axiom.api.routes.auth import router as auth_router
from axiom.api.routes.benchmarks import router as benchmarks_router
from axiom.api.routes.copilot import router as copilot_router
from axiom.api.routes.dashboard import router as dashboard_router
from axiom.api.routes.health import router as health_router
from axiom.api.routes.market_exports import router as market_exports_router
from axiom.api.routes.privacy import router as privacy_router
from axiom.api.routes.settings import router as settings_router
from axiom.api.routes.tender_workspace import router as tender_workspace_router
from axiom.api.routes.tenders import router as tenders_router
from axiom.api.routes.workspaces import router as workspaces_router
from axiom.api.schemas import ErrorResponse

COMMON_ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Security or request validation error"},
    401: {"model": ErrorResponse, "description": "Authentication required or session expired"},
    403: {"model": ErrorResponse, "description": "Workspace authorization or CSRF check failed"},
    404: {"model": ErrorResponse, "description": "Resource not found"},
    409: {"model": ErrorResponse, "description": "Resource conflict"},
    413: {"model": ErrorResponse, "description": "Request payload exceeds configured limit"},
    422: {"model": ErrorResponse, "description": "Domain validation error"},
    429: {"model": ErrorResponse, "description": "Rate limit or concurrency limit exceeded"},
    500: {"model": ErrorResponse, "description": "Internal server error"},
    503: {"model": ErrorResponse, "description": "Service dependency unavailable"},
}

api_router = APIRouter(responses=COMMON_ERROR_RESPONSES)
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(privacy_router)
api_router.include_router(dashboard_router)
api_router.include_router(settings_router)
api_router.include_router(ai_gateway_router)
api_router.include_router(copilot_router)
api_router.include_router(benchmarks_router)
api_router.include_router(workspaces_router)
api_router.include_router(market_exports_router)
api_router.include_router(tender_workspace_router)
api_router.include_router(tenders_router)
