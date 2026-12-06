"""Workspace-authorized Market Intelligence and published Export Schema endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from axiom.api.deps import get_db
from axiom.api.schemas import ExportSchemaManifestResponse, MarketIntelligenceResponse
from axiom.exports import build_market_intelligence_report, get_export_schema_manifest
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    get_current_principal,
    require_workspace_access,
)

router = APIRouter(prefix="/api/v1", tags=["exports-and-market"])


@router.get(
    "/exports/schema",
    response_model=ExportSchemaManifestResponse,
    operation_id="getExportSchemaManifest",
)
def get_published_export_schema(
    principal: AuthPrincipal = Depends(get_current_principal),
) -> ExportSchemaManifestResponse:
    """Return the published Phase 13 JSON Schema and 13-table relational catalog."""
    _ = principal
    manifest = get_export_schema_manifest()
    return ExportSchemaManifestResponse.model_validate(manifest)


@router.get(
    "/market-intelligence",
    response_model=MarketIntelligenceResponse,
    operation_id="getMarketIntelligence",
)
def get_market_intelligence(
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MarketIntelligenceResponse:
    """Aggregate market-ready demand/ranges strictly from authorized real tender packs."""
    if workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
        scoped_workspaces: list[str] | None = [workspace_id]
    else:
        scoped_workspaces = accessible_workspace_ids(db, principal)

    return build_market_intelligence_report(db, workspace_ids=scoped_workspaces)
