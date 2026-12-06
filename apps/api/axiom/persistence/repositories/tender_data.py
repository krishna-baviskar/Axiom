"""Paginated query and persistence repository for tender intelligence artifacts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from axiom.core.errors import ConflictError, NotFoundError
from axiom.persistence.models import (
    BenchmarkRun,
    Document,
    DocumentFragment,
    EvidenceReference,
    HumanReviewDecision,
    LedgerEntry,
    ProcessingEvent,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)


def _paginate(query_stmt, session: Session, page: int, page_size: int):
    count_stmt = select(func.count()).select_from(query_stmt.subquery())
    total = int(session.scalar(count_stmt) or 0)
    offset = (page - 1) * page_size
    rows = list(session.scalars(query_stmt.offset(offset).limit(page_size)).all())
    return rows, total


class TenderDataRepository:
    """Repository providing workspace-bounded paginated access across all tender entities."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_tenders(
        self,
        *,
        workspace_id: str | None = None,
        workspace_ids: list[str] | None = None,
        status: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[TenderPack], int]:
        stmt = select(TenderPack)
        if workspace_id:
            stmt = stmt.where(TenderPack.workspace_id == workspace_id)
        elif workspace_ids is not None:
            if not workspace_ids:
                return ([], 0)
            stmt = stmt.where(TenderPack.workspace_id.in_(workspace_ids))
        if status:
            stmt = stmt.where(TenderPack.status == status)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    TenderPack.title.ilike(pattern),
                    TenderPack.tender_reference.ilike(pattern),
                    TenderPack.client_name.ilike(pattern),
                )
            )
        stmt = stmt.order_by(TenderPack.created_at.desc())
        return _paginate(stmt, self._session, page, page_size)

    def get_tender(self, tender_id: str) -> TenderPack:
        pack = self._session.get(TenderPack, tender_id)
        if pack is None:
            raise NotFoundError("Tender pack not found.", details={"tender_id": tender_id})
        return pack

    def count_pack_documents(self, tender_id: str) -> int:
        stmt = select(func.count()).select_from(Document).where(Document.tender_pack_id == tender_id)
        return int(self._session.scalar(stmt) or 0)

    def add_document(
        self,
        *,
        workspace_id: str,
        tender_pack_id: str,
        original_filename: str,
        sanitized_filename: str,
        storage_key: str,
        sha256: str,
        mime_type: str,
        detected_type: str,
        byte_size: int,
        document_role: str = "unknown",
        version_label: str = "base",
        metadata_json: dict[str, Any] | None = None,
    ) -> Document:
        doc = Document(
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            original_filename=original_filename,
            sanitized_filename=sanitized_filename,
            storage_key=storage_key,
            sha256=sha256,
            mime_type=mime_type,
            detected_type=detected_type,
            byte_size=byte_size,
            document_role=document_role,
            version_label=version_label,
            status="uploaded",
            metadata_json=metadata_json or {},
        )
        self._session.add(doc)
        self._session.commit()
        self._session.refresh(doc)
        return doc

    def list_documents(
        self,
        tender_id: str,
        *,
        role: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[Document], int]:
        stmt = select(Document).where(Document.tender_pack_id == tender_id)
        if role:
            stmt = stmt.where(Document.document_role == role)
        if status:
            stmt = stmt.where(Document.status == status)
        stmt = stmt.order_by(Document.authority_rank.asc(), Document.created_at.asc())
        return _paginate(stmt, self._session, page, page_size)

    def get_document(self, tender_id: str, document_id: str) -> Document:
        stmt = select(Document).where(
            Document.tender_pack_id == tender_id,
            Document.id == document_id,
        )
        doc = self._session.scalar(stmt)
        if doc is None:
            raise NotFoundError(
                "Document not found in tender pack.",
                details={"tender_id": tender_id, "document_id": document_id},
            )
        return doc

    def list_fragments(
        self,
        tender_id: str,
        document_id: str,
        *,
        page_number: int | None = None,
        disposition: str | None = None,
        fragment_type: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[DocumentFragment], int]:
        stmt = select(DocumentFragment).where(
            DocumentFragment.tender_pack_id == tender_id,
            DocumentFragment.document_id == document_id,
        )
        if page_number is not None:
            stmt = stmt.where(DocumentFragment.page_number == page_number)
        if disposition:
            stmt = stmt.where(DocumentFragment.disposition == disposition)
        if fragment_type:
            stmt = stmt.where(DocumentFragment.fragment_type == fragment_type)
        if search:
            stmt = stmt.where(DocumentFragment.raw_text.ilike(f"%{search.strip()}%"))
        stmt = stmt.order_by(DocumentFragment.page_number.asc(), DocumentFragment.created_at.asc())
        return _paginate(stmt, self._session, page, page_size)

    def create_processing_job(
        self,
        *,
        workspace_id: str,
        tender_pack_id: str,
        profile: str,
        trigger_type: str,
        doc_count: int,
    ) -> ProcessingJob:
        now = datetime.now(timezone.utc)
        job = ProcessingJob(
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            profile=profile,
            trigger_type=trigger_type,
            status="pending",
            current_stage="queued",
            progress_pct=0.0,
            started_at=now,
            telemetry_json={"document_count": doc_count, "pipeline_phase": "phase2_contracts"},
        )
        self._session.add(job)
        self._session.flush()

        event = ProcessingEvent(
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            job_id=job.id,
            stage="queued",
            event_type="job_queued",
            severity="info",
            message=(
                f"Processing job queued with '{profile}' profile for {doc_count} document(s). "
                "Automated extraction pipeline activates in Phase 3."
            ),
            payload_json={"profile": profile, "document_count": doc_count},
        )
        self._session.add(event)
        self._session.commit()
        self._session.refresh(job)
        return job

    def get_job(self, tender_id: str, job_id: str) -> ProcessingJob:
        stmt = select(ProcessingJob).where(
            ProcessingJob.tender_pack_id == tender_id,
            ProcessingJob.id == job_id,
        )
        job = self._session.scalar(stmt)
        if job is None:
            raise NotFoundError(
                "Processing job not found.",
                details={"tender_id": tender_id, "job_id": job_id},
            )
        return job

    def cancel_job(self, tender_id: str, job_id: str, reason: str | None = None) -> ProcessingJob:
        job = self.get_job(tender_id, job_id)
        if job.status in {"completed", "failed", "cancelled"}:
            raise ConflictError(
                f"Job cannot be cancelled from status '{job.status}'.",
                details={"job_id": job_id, "status": job.status},
            )
        now = datetime.now(timezone.utc)
        job.status = "cancelled"
        job.completed_at = now
        event = ProcessingEvent(
            workspace_id=job.workspace_id,
            tender_pack_id=job.tender_pack_id,
            job_id=job.id,
            stage=job.current_stage,
            event_type="job_cancelled",
            severity="warning",
            message=reason or "Processing job cancelled by user request.",
            payload_json={"reason": reason} if reason else {},
        )
        self._session.add(event)
        self._session.commit()
        self._session.refresh(job)
        return job

    def list_job_events(
        self,
        tender_id: str,
        job_id: str,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[ProcessingEvent], int]:
        self.get_job(tender_id, job_id)
        stmt = (
            select(ProcessingEvent)
            .where(
                ProcessingEvent.tender_pack_id == tender_id,
                ProcessingEvent.job_id == job_id,
            )
            .order_by(ProcessingEvent.created_at.asc())
        )
        return _paginate(stmt, self._session, page, page_size)

    def list_pumps(
        self,
        tender_id: str,
        *,
        lifecycle_class: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[PumpEntity], int]:
        stmt = select(PumpEntity).where(PumpEntity.tender_pack_id == tender_id)
        if lifecycle_class:
            stmt = stmt.where(PumpEntity.lifecycle_class == lifecycle_class)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    PumpEntity.primary_tag.ilike(pattern),
                    PumpEntity.service_name.ilike(pattern),
                    PumpEntity.pump_type.ilike(pattern),
                )
            )
        stmt = stmt.order_by(PumpEntity.primary_tag.asc())
        return _paginate(stmt, self._session, page, page_size)

    def list_requirements(
        self,
        tender_id: str,
        *,
        pump_id: str | None = None,
        domain: str | None = None,
        domains_exclude: tuple[str, ...] = (),
        effective_status: str | None = None,
        parameter_key: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Requirement], int]:
        stmt = select(Requirement).where(Requirement.tender_pack_id == tender_id)
        if pump_id:
            stmt = stmt.where(Requirement.entity_id == pump_id)
        if domain:
            stmt = stmt.where(Requirement.domain == domain)
        if domains_exclude:
            stmt = stmt.where(Requirement.domain.notin_(domains_exclude))
        if effective_status:
            stmt = stmt.where(Requirement.effective_status == effective_status)
        if parameter_key:
            stmt = stmt.where(Requirement.parameter_key == parameter_key)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Requirement.parameter_label.ilike(pattern),
                    Requirement.original_wording.ilike(pattern),
                    Requirement.original_value.ilike(pattern),
                )
            )
        stmt = stmt.order_by(Requirement.parameter_key.asc(), Requirement.created_at.asc())
        return _paginate(stmt, self._session, page, page_size)

    def list_evidence(
        self,
        tender_id: str,
        *,
        requirement_id: str | None = None,
        fragment_id: str | None = None,
        document_id: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[EvidenceReference], int]:
        stmt = select(EvidenceReference).where(EvidenceReference.tender_pack_id == tender_id)
        if requirement_id:
            stmt = stmt.where(EvidenceReference.requirement_id == requirement_id)
        if fragment_id:
            stmt = stmt.where(EvidenceReference.fragment_id == fragment_id)
        if document_id:
            stmt = stmt.where(EvidenceReference.document_id == document_id)
        stmt = stmt.order_by(EvidenceReference.authority_rank.asc(), EvidenceReference.created_at.asc())
        return _paginate(stmt, self._session, page, page_size)

    def list_revisions(self, tender_id: str, requirement_id: str) -> list[RequirementRevision]:
        req = self._session.scalar(
            select(Requirement).where(
                Requirement.tender_pack_id == tender_id,
                Requirement.id == requirement_id,
            )
        )
        if req is None:
            raise NotFoundError(
                "Requirement not found in tender pack.",
                details={"tender_id": tender_id, "requirement_id": requirement_id},
            )
        stmt = (
            select(RequirementRevision)
            .where(RequirementRevision.requirement_id == requirement_id)
            .order_by(RequirementRevision.revision_num.asc())
        )
        return list(self._session.scalars(stmt).all())

    def list_findings(
        self,
        tender_id: str,
        *,
        finding_type: str | None = None,
        severity: str | None = None,
        source_kind: str | None = None,
        resolution_status: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[ValidationFinding], int]:
        stmt = select(ValidationFinding).where(ValidationFinding.tender_pack_id == tender_id)
        if finding_type:
            stmt = stmt.where(ValidationFinding.finding_type == finding_type)
        if severity:
            stmt = stmt.where(ValidationFinding.severity == severity)
        if source_kind:
            stmt = stmt.where(ValidationFinding.source_kind == source_kind)
        if resolution_status:
            stmt = stmt.where(ValidationFinding.resolution_status == resolution_status)
        stmt = stmt.order_by(ValidationFinding.created_at.desc())
        return _paginate(stmt, self._session, page, page_size)

    def list_ledger_entries(
        self,
        tender_id: str,
        *,
        entry_type: str | None = None,
        disposition: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[LedgerEntry], int]:
        stmt = select(LedgerEntry).where(LedgerEntry.tender_pack_id == tender_id)
        if entry_type:
            stmt = stmt.where(LedgerEntry.entry_type == entry_type)
        if disposition:
            stmt = stmt.where(LedgerEntry.disposition == disposition)
        if status:
            stmt = stmt.where(LedgerEntry.status == status)
        stmt = stmt.order_by(LedgerEntry.created_at.asc())
        return _paginate(stmt, self._session, page, page_size)

    def create_review_decision(
        self,
        *,
        workspace_id: str,
        tender_pack_id: str,
        target_type: str,
        target_id: str,
        decision: str,
        rationale: str,
        override_payload: dict[str, Any],
        reviewer_user_id: str | None = None,
    ) -> HumanReviewDecision:
        row = HumanReviewDecision(
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            reviewer_user_id=reviewer_user_id,
            target_type=target_type,
            target_id=target_id,
            decision=decision,
            rationale=rationale,
            override_payload_json=override_payload,
        )
        self._session.add(row)
        self._session.commit()
        self._session.refresh(row)
        return row

    def list_review_decisions(
        self,
        tender_id: str,
        *,
        target_type: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[HumanReviewDecision], int]:
        stmt = select(HumanReviewDecision).where(HumanReviewDecision.tender_pack_id == tender_id)
        if target_type:
            stmt = stmt.where(HumanReviewDecision.target_type == target_type)
        stmt = stmt.order_by(HumanReviewDecision.created_at.desc())
        return _paginate(stmt, self._session, page, page_size)

    def get_pack_metrics(self, tender_id: str) -> tuple[list[ProcessingJob], list[BenchmarkRun]]:
        jobs = list(
            self._session.scalars(
                select(ProcessingJob)
                .where(ProcessingJob.tender_pack_id == tender_id)
                .order_by(ProcessingJob.created_at.desc())
            ).all()
        )
        benchmarks = list(
            self._session.scalars(
                select(BenchmarkRun)
                .where(BenchmarkRun.tender_pack_id == tender_id)
                .order_by(BenchmarkRun.created_at.desc())
            ).all()
        )
        return jobs, benchmarks
