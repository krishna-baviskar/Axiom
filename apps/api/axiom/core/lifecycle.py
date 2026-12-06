"""Application lifespan startup, security state initialization, and hygiene cleanup."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from axiom.core.config import Settings
from axiom.persistence.database import check_database_readiness, create_db_engine, create_session_factory
from axiom.security.maintenance import run_privacy_cleanup
from axiom.security.rate_limit import SlidingWindowRateLimiter

logger = logging.getLogger("axiom.lifecycle")


def build_lifespan(settings: Settings):
    """Return a FastAPI lifespan context manager bound to `settings`."""

    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.ensure_runtime_directories()
        engine = create_db_engine(settings)
        session_factory = create_session_factory(engine)
        app.state.settings = settings
        app.state.db_engine = engine
        app.state.session_factory = session_factory
        app.state.rate_limiter = SlidingWindowRateLimiter()
        app.state.auth_rate_limiter = SlidingWindowRateLimiter()

        # Startup cleanup: stale _tmp directories & expired sessions (when schema migrated)
        try:
            ready, _missing = check_database_readiness(
                engine, required_tables=("workspaces", "tender_packs", "documents", "user_sessions")
            )
            with session_factory() as cleanup_db:
                run_privacy_cleanup(
                    cleanup_db,
                    settings=settings,
                    workspace_ids=None,
                    purge_caches=False,
                    purge_expired_sessions=ready,
                    purge_abandoned_uploads=False,
                    enforce_retention=False,
                    purge_quarantine=False,
                    dry_run=False,
                )
        except Exception as exc:
            logger.debug("Startup cleanup skipped safely: %s", type(exc).__name__)

        logger.info(
            "AXIOM API started",
            extra={
                "context": {
                    "deployment_mode": settings.deployment_mode,
                    "auth_mode": settings.auth_mode,
                    "ai_provider": settings.ai_provider,
                    "bind_host": settings.bind_host,
                }
            },
        )
        try:
            yield
        finally:
            engine.dispose()
            logger.info("AXIOM API shutdown complete")

    return _lifespan
