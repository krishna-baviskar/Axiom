"""FastAPI dependency providers."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.core.runtime_settings import apply_runtime_overrides
from axiom.persistence.database import iter_session


def get_app_settings(request: Request) -> Settings:
    """Return active Settings bound to FastAPI application state with runtime overrides."""
    return apply_runtime_overrides(request.app.state.settings)


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy Session from app state."""
    yield from iter_session(request.app.state.session_factory)
