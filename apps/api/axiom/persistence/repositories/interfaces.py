"""Typed repository protocols defining persistence ownership boundaries."""

from __future__ import annotations

from typing import Protocol

from axiom.persistence.models import ProcessingJob, TenderPack, Workspace


class WorkspaceRepository(Protocol):
    def list_workspaces(self) -> list[Workspace]: ...
    def get_by_id(self, workspace_id: str) -> Workspace | None: ...
    def get_by_slug(self, slug: str) -> Workspace | None: ...
    def create(self, *, slug: str, name: str, description: str | None = None) -> Workspace: ...
    def get_or_create(self, *, slug: str, name: str, description: str | None = None) -> Workspace: ...
    def count(self) -> int: ...


class TenderPackRepository(Protocol):
    def list_for_workspace(self, workspace_id: str) -> list[TenderPack]: ...
    def get_for_workspace(self, workspace_id: str, pack_id: str) -> TenderPack | None: ...
    def create(
        self,
        *,
        workspace_id: str,
        title: str,
        tender_reference: str | None = None,
        client_name: str | None = None,
        currency: str = "USD",
        processing_profile: str = "balanced",
    ) -> TenderPack: ...


class ProcessingJobRepository(Protocol):
    def list_for_pack(self, workspace_id: str, tender_pack_id: str) -> list[ProcessingJob]: ...
