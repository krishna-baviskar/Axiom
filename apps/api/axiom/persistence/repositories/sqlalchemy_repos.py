"""SQLAlchemy implementations of persistence repositories with workspace scoping."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from axiom.core.errors import ConflictError
from axiom.persistence.models import ProcessingJob, TenderPack, Workspace


class SqlAlchemyWorkspaceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_workspaces(self) -> list[Workspace]:
        stmt = select(Workspace).order_by(Workspace.created_at.asc())
        return list(self._session.scalars(stmt).all())

    def get_by_id(self, workspace_id: str) -> Workspace | None:
        return self._session.get(Workspace, workspace_id)

    def get_by_slug(self, slug: str) -> Workspace | None:
        stmt = select(Workspace).where(Workspace.slug == slug)
        return self._session.scalar(stmt)

    def create(self, *, slug: str, name: str, description: str | None = None) -> Workspace:
        if self.get_by_slug(slug) is not None:
            raise ConflictError(
                f"Workspace slug '{slug}' already exists.",
                details={"slug": slug},
            )
        workspace = Workspace(slug=slug, name=name, description=description)
        self._session.add(workspace)
        self._session.commit()
        self._session.refresh(workspace)
        return workspace

    def get_or_create(self, *, slug: str, name: str, description: str | None = None) -> Workspace:
        """Idempotently resolve or create a default workspace under concurrent startup requests."""
        existing = self.get_by_slug(slug)
        if existing is not None:
            return existing
        workspace = Workspace(slug=slug, name=name, description=description)
        self._session.add(workspace)
        try:
            self._session.commit()
            self._session.refresh(workspace)
            return workspace
        except IntegrityError:
            self._session.rollback()
            existing_after = self.get_by_slug(slug)
            if existing_after is not None:
                return existing_after
            existing_all = self.list_workspaces()
            if existing_all:
                return existing_all[0]
            raise

    def count(self) -> int:
        stmt = select(func.count()).select_from(Workspace)
        return int(self._session.scalar(stmt) or 0)


class SqlAlchemyTenderPackRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_workspace(self, workspace_id: str) -> list[TenderPack]:
        stmt = (
            select(TenderPack)
            .where(TenderPack.workspace_id == workspace_id)
            .order_by(TenderPack.created_at.desc())
        )
        return list(self._session.scalars(stmt).all())

    def get_for_workspace(self, workspace_id: str, pack_id: str) -> TenderPack | None:
        stmt = select(TenderPack).where(
            TenderPack.workspace_id == workspace_id,
            TenderPack.id == pack_id,
        )
        return self._session.scalar(stmt)

    def create(
        self,
        *,
        workspace_id: str,
        title: str,
        tender_reference: str | None = None,
        client_name: str | None = None,
        currency: str = "USD",
        processing_profile: str = "balanced",
    ) -> TenderPack:
        pack = TenderPack(
            workspace_id=workspace_id,
            title=title,
            tender_reference=tender_reference,
            client_name=client_name,
            currency=currency,
            processing_profile=processing_profile,
        )
        self._session.add(pack)
        self._session.commit()
        self._session.refresh(pack)
        return pack


class SqlAlchemyProcessingJobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_pack(self, workspace_id: str, tender_pack_id: str) -> list[ProcessingJob]:
        stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.workspace_id == workspace_id,
                ProcessingJob.tender_pack_id == tender_pack_id,
            )
            .order_by(ProcessingJob.created_at.desc())
        )
        return list(self._session.scalars(stmt).all())
