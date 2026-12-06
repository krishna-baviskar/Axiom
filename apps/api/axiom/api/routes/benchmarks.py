"""Synthetic comparative benchmark routes with workspace isolation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    BenchmarkListResponse,
    BenchmarkMetricResponse,
    BenchmarkRunRequest,
)
from axiom.benchmarks import SYNTHETIC_FIXTURES, run_synthetic_profile_benchmark
from axiom.core.config import Settings
from axiom.persistence.models import BenchmarkRun
from axiom.security.audit import record_audit_event
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    get_current_principal,
    require_workspace_access,
)

router = APIRouter(prefix="/api/v1/benchmarks", tags=["benchmarks"])


def _to_benchmark_response(row: BenchmarkRun) -> BenchmarkMetricResponse:
    return BenchmarkMetricResponse(
        id=row.id,
        benchmark_name=row.benchmark_name,
        profile=row.profile,
        metrics_json=row.metrics_json or {},
        duration_ms=row.duration_ms,
        status=row.status,
        created_at=row.created_at,
    )


@router.get("", response_model=BenchmarkListResponse, operation_id="listBenchmarks")
def list_benchmarks(
    request: Request,
    workspace_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> BenchmarkListResponse:
    """List measured benchmark runs scoped strictly to authorized workspaces."""
    stmt = select(BenchmarkRun)
    if workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
        stmt = stmt.where(BenchmarkRun.workspace_id == workspace_id)
    else:
        allowed = accessible_workspace_ids(db, principal)
        if allowed is not None:
            stmt = stmt.where(BenchmarkRun.workspace_id.in_(allowed or ["__none__"]))

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(BenchmarkRun.created_at.desc()).limit(limit)).all()
    )
    return BenchmarkListResponse(
        total=total,
        available_fixtures=[
            {
                "name": f.name,
                "description": f.description,
                "mutations": list(f.mutations),
                "is_synthetic": True,
            }
            for f in SYNTHETIC_FIXTURES.values()
        ],
        items=[_to_benchmark_response(r) for r in rows],
    )


@router.post("/run", response_model=list[BenchmarkMetricResponse], operation_id="runSyntheticBenchmarks")
def run_benchmarks(
    request: Request,
    body: BenchmarkRunRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> list[BenchmarkMetricResponse]:
    """Execute synthetic comparative profile benchmark inside an authorized workspace."""
    target_ws = body.workspace_id
    if target_ws:
        require_workspace_access(db, principal, target_ws, min_role="editor", request=request)
    else:
        allowed = accessible_workspace_ids(db, principal)
        if allowed is not None and allowed:
            target_ws = allowed[0]

    rows = run_synthetic_profile_benchmark(
        db,
        settings=settings,
        workspace_id=target_ws,
        profiles=body.profiles,
        fixture_name=body.fixture_name,
    )
    record_audit_event(
        db,
        event_type="benchmark.executed",
        outcome="success",
        workspace_id=rows[0].workspace_id if rows else target_ws,
        actor=principal,
        resource_type="benchmark_run",
        resource_id=rows[0].id if rows else None,
        request=request,
        metadata={"fixture_name": body.fixture_name, "profiles": body.profiles},
    )
    return [_to_benchmark_response(r) for r in rows]
