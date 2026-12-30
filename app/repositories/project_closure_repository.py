from datetime import datetime, timezone
from typing import Any, Protocol
from uuid import UUID

from postgrest.exceptions import APIError
from supabase import Client

from app.schemas.project_closure import (
    AdaptiveDecisionType,
    ClosureRunStatus,
    ClosureSourceSystem,
    ExtractedLesson,
    PackageReviewStatus,
    ProjectClosureAuditRecord,
    ProjectKnowledgePackageRecord,
)


class ConcurrentRunModificationError(RuntimeError):
    """Raised when an optimistic-locking update on a closure run detects a version conflict."""


class ProjectClosureAuthorizationError(PermissionError):
    """Raised when repository-level RBAC denies access to a run, package, or audit log."""


def _is_unique_violation(error: APIError) -> bool:
    code = getattr(error, "code", None)
    if code == "23505":
        return True
    msg = str(error).lower()
    return "duplicate key value violates unique constraint" in msg or "23505" in msg


class ProjectClosureRepository(Protocol):
    """Persistence contract for Level 2 agentic project closure & knowledge capture."""

    def create_run_idempotent(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]: ...

    def get_run(self, run_id: UUID) -> dict[str, Any] | None: ...

    def get_run_for_user(
        self, run_id: UUID, *, user_id: UUID, product_role: str
    ) -> dict[str, Any] | None: ...

    def list_runs_for_user(
        self, *, user_id: UUID, product_role: str, limit: int = 50
    ) -> list[dict[str, Any]]: ...

    def update_run_state(
        self,
        run_id: UUID,
        *,
        expected_version: int,
        status: ClosureRunStatus,
        current_node: str,
        iteration_count: int,
        attempt_count: int,
        task_plan: list[dict[str, Any]] | None = None,
        document_ids: list[UUID] | None = None,
        adaptive_decision: AdaptiveDecisionType | None = None,
        decision_reason: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]: ...

    def save_checkpoint(
        self,
        *,
        run_id: UUID,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        checkpoint_data: dict[str, Any],
        checkpoint_metadata: dict[str, Any] | None = None,
        channel_versions: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    def get_latest_checkpoint(
        self, thread_id: str, *, checkpoint_ns: str = ""
    ) -> dict[str, Any] | None: ...

    def get_idempotency_record(self, idempotency_key: str) -> dict[str, Any] | None: ...

    def record_idempotent_operation(
        self,
        *,
        idempotency_key: str,
        operation_name: str,
        run_id: UUID | None,
        actor_user_id: UUID,
        response_snapshot: dict[str, Any],
    ) -> dict[str, Any]: ...

    def save_knowledge_package_and_lessons(
        self,
        package: ProjectKnowledgePackageRecord,
        lessons: list[ExtractedLesson],
    ) -> tuple[ProjectKnowledgePackageRecord, list[dict[str, Any]]]: ...

    def get_package_by_run(self, closure_run_id: UUID) -> ProjectKnowledgePackageRecord | None: ...

    def list_published_packages(self, *, limit: int = 50) -> list[ProjectKnowledgePackageRecord]: ...

    def transition_package_review_status(
        self,
        package_id: UUID,
        *,
        target_status: PackageReviewStatus,
        acting_user_id: UUID,
        acting_user_role: str,
        review_notes: str | None = None,
    ) -> ProjectKnowledgePackageRecord: ...

    def append_audit_log(self, entry: ProjectClosureAuditRecord) -> ProjectClosureAuditRecord: ...

    def list_audit_logs_for_user(
        self, run_id: UUID, *, user_id: UUID, product_role: str
    ) -> list[ProjectClosureAuditRecord]: ...


class SupabaseProjectClosureRepository:
    """Supabase PostgreSQL implementation of ProjectClosureRepository with RBAC guards."""

    def __init__(self, client: Client):
        self._client = client

    @staticmethod
    def can_user_access_run(
        run: dict[str, Any],
        *,
        user_id: UUID,
        product_role: str,
    ) -> bool:
        role = product_role.lower()
        status = str(run.get("status", "")).lower()
        if role == "admin":
            return True
        if status == ClosureRunStatus.PUBLISHED.value:
            return True
        if role == "viewer":
            return False
        triggered_by = str(run.get("triggered_by") or "")
        is_owner = triggered_by == str(user_id)
        if role in {"approver", "reviewer"}:
            return is_owner or status in {
                ClosureRunStatus.PENDING_APPROVAL.value,
                ClosureRunStatus.ESCALATED.value,
                ClosureRunStatus.APPROVED.value,
                ClosureRunStatus.REJECTED.value,
            }
        return is_owner

    def find_run_by_source_event(
        self, source_system: ClosureSourceSystem | str, external_event_id: str
    ) -> dict[str, Any] | None:
        src = source_system.value if isinstance(source_system, ClosureSourceSystem) else source_system
        res = (
            self._client.table("project_closure_runs")
            .select("*")
            .eq("source_system", src)
            .eq("external_event_id", external_event_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def find_run_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        res = (
            self._client.table("project_closure_runs")
            .select("*")
            .eq("idempotency_key", idempotency_key)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def create_run_idempotent(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Insert a new closure run or return the existing run if idempotency/event key matches."""
        idempotency_key = payload.get("idempotency_key")
        if idempotency_key:
            existing_idem = self.find_run_by_idempotency_key(idempotency_key)
            if existing_idem is not None:
                return existing_idem, False

        existing_evt = self.find_run_by_source_event(
            payload.get("source_system", ClosureSourceSystem.SIMULATED.value),
            payload["external_event_id"],
        )
        if existing_evt is not None:
            return existing_evt, False

        try:
            res = self._client.table("project_closure_runs").insert(payload).execute()
            return res.data[0], True
        except APIError as exc:
            if _is_unique_violation(exc):
                if idempotency_key:
                    existing_idem = self.find_run_by_idempotency_key(idempotency_key)
                    if existing_idem is not None:
                        return existing_idem, False
                existing_evt = self.find_run_by_source_event(
                    payload.get("source_system", ClosureSourceSystem.SIMULATED.value),
                    payload["external_event_id"],
                )
                if existing_evt is not None:
                    return existing_evt, False
            raise

    def get_run(self, run_id: UUID) -> dict[str, Any] | None:
        res = (
            self._client.table("project_closure_runs")
            .select("*")
            .eq("id", str(run_id))
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def get_run_for_user(
        self, run_id: UUID, *, user_id: UUID, product_role: str
    ) -> dict[str, Any] | None:
        run = self.get_run(run_id)
        if run is None:
            return None
        if not self.can_user_access_run(run, user_id=user_id, product_role=product_role):
            raise ProjectClosureAuthorizationError(
                "User is not authorized to access this project closure run"
            )
        return run

    def list_runs_for_user(
        self, *, user_id: UUID, product_role: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        query = (
            self._client.table("project_closure_runs")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
        )
        if product_role.lower() == "viewer":
            query = query.eq("status", ClosureRunStatus.PUBLISHED.value)
        res = query.execute()
        return [
            row
            for row in res.data
            if self.can_user_access_run(row, user_id=user_id, product_role=product_role)
        ]

    def update_run_state(
        self,
        run_id: UUID,
        *,
        expected_version: int,
        status: ClosureRunStatus,
        current_node: str,
        iteration_count: int,
        attempt_count: int,
        task_plan: list[dict[str, Any]] | None = None,
        document_ids: list[UUID] | None = None,
        adaptive_decision: AdaptiveDecisionType | None = None,
        decision_reason: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        update_payload: dict[str, Any] = {
            "status": status.value,
            "current_node": current_node,
            "iteration_count": iteration_count,
            "attempt_count": attempt_count,
            "version": expected_version + 1,
            "error_message": error_message,
        }
        if task_plan is not None:
            update_payload["task_plan"] = task_plan
        if document_ids is not None:
            update_payload["document_ids"] = [str(d) for d in document_ids]
        if adaptive_decision is not None:
            update_payload["adaptive_decision"] = adaptive_decision.value
        if decision_reason is not None:
            update_payload["decision_reason"] = decision_reason

        res = (
            self._client.table("project_closure_runs")
            .update(update_payload)
            .eq("id", str(run_id))
            .eq("version", expected_version)
            .execute()
        )
        if not res.data:
            raise ConcurrentRunModificationError(
                f"Closure run {run_id} was modified concurrently (expected version {expected_version})"
            )
        return res.data[0]

    def save_checkpoint(
        self,
        *,
        run_id: UUID,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        checkpoint_data: dict[str, Any],
        checkpoint_metadata: dict[str, Any] | None = None,
        channel_versions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "run_id": str(run_id),
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
            "parent_checkpoint_id": parent_checkpoint_id,
            "checkpoint_data": checkpoint_data,
            "checkpoint_metadata": checkpoint_metadata or {},
            "channel_versions": channel_versions or {},
        }
        res = (
            self._client.table("project_closure_checkpoints")
            .upsert(payload, on_conflict="thread_id,checkpoint_ns,checkpoint_id")
            .execute()
        )
        return res.data[0]

    def get_latest_checkpoint(
        self, thread_id: str, *, checkpoint_ns: str = ""
    ) -> dict[str, Any] | None:
        res = (
            self._client.table("project_closure_checkpoints")
            .select("*")
            .eq("thread_id", thread_id)
            .eq("checkpoint_ns", checkpoint_ns)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def get_idempotency_record(self, idempotency_key: str) -> dict[str, Any] | None:
        res = (
            self._client.table("project_closure_idempotency")
            .select("*")
            .eq("idempotency_key", idempotency_key)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def record_idempotent_operation(
        self,
        *,
        idempotency_key: str,
        operation_name: str,
        run_id: UUID | None,
        actor_user_id: UUID,
        response_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {
            "idempotency_key": idempotency_key,
            "operation_name": operation_name,
            "run_id": str(run_id) if run_id else None,
            "actor_user_id": str(actor_user_id),
            "response_snapshot": response_snapshot,
        }
        try:
            res = self._client.table("project_closure_idempotency").insert(payload).execute()
            return res.data[0]
        except APIError as exc:
            if _is_unique_violation(exc):
                existing = self.get_idempotency_record(idempotency_key)
                if existing is not None:
                    return existing
            raise

    def save_knowledge_package_and_lessons(
        self,
        package: ProjectKnowledgePackageRecord,
        lessons: list[ExtractedLesson],
    ) -> tuple[ProjectKnowledgePackageRecord, list[dict[str, Any]]]:
        if not lessons:
            raise ValueError("At least one evidence-backed lesson is required")

        pkg_payload = package.model_dump(mode="json")
        pkg_res = (
            self._client.table("project_knowledge_packages")
            .insert(pkg_payload)
            .execute()
        )
        saved_pkg = ProjectKnowledgePackageRecord.model_validate(pkg_res.data[0])

        lesson_rows = [
            {
                "package_id": str(saved_pkg.id),
                "lesson_title": lesson.lesson_title,
                "challenge": lesson.challenge,
                "root_cause": lesson.root_cause,
                "solution": lesson.solution,
                "outcome": lesson.outcome,
                "reusable_guidance": lesson.reusable_guidance,
                "confidence_score": lesson.confidence_score,
                "evidence_refs": [ref.model_dump(mode="json") for ref in lesson.evidence_refs],
            }
            for lesson in lessons
        ]
        lessons_res = self._client.table("project_lessons").insert(lesson_rows).execute()
        return saved_pkg, list(lessons_res.data)

    def get_package(self, package_id: UUID) -> ProjectKnowledgePackageRecord | None:
        res = (
            self._client.table("project_knowledge_packages")
            .select("*")
            .eq("id", str(package_id))
            .limit(1)
            .execute()
        )
        return ProjectKnowledgePackageRecord.model_validate(res.data[0]) if res.data else None

    def get_package_by_run(self, closure_run_id: UUID) -> ProjectKnowledgePackageRecord | None:
        res = (
            self._client.table("project_knowledge_packages")
            .select("*")
            .eq("closure_run_id", str(closure_run_id))
            .limit(1)
            .execute()
        )
        return ProjectKnowledgePackageRecord.model_validate(res.data[0]) if res.data else None

    def list_published_packages(self, *, limit: int = 50) -> list[ProjectKnowledgePackageRecord]:
        res = (
            self._client.table("project_knowledge_packages")
            .select("*")
            .eq("review_status", PackageReviewStatus.PUBLISHED.value)
            .order("published_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [ProjectKnowledgePackageRecord.model_validate(row) for row in res.data]

    def transition_package_review_status(
        self,
        package_id: UUID,
        *,
        target_status: PackageReviewStatus,
        acting_user_id: UUID,
        acting_user_role: str,
        review_notes: str | None = None,
    ) -> ProjectKnowledgePackageRecord:
        if acting_user_role.lower() not in {"approver", "reviewer", "admin"}:
            raise ProjectClosureAuthorizationError(
                "Only an authorized approver, reviewer, or admin can approve, reject, or publish packages"
            )

        pkg = self.get_package(package_id)
        if pkg is None:
            raise LookupError(f"Knowledge package {package_id} not found")

        if acting_user_id == pkg.submitted_by:
            raise ProjectClosureAuthorizationError(
                "Separation of duties violation: submitter cannot approve, reject, or publish their own package"
            )

        now = datetime.now(timezone.utc)
        update_data: dict[str, Any] = {"review_status": target_status.value}

        if target_status == PackageReviewStatus.APPROVED:
            if pkg.review_status != PackageReviewStatus.PENDING_APPROVAL:
                raise ValueError(f"Cannot approve package in status {pkg.review_status.value}")
            update_data.update(
                {
                    "reviewed_by": str(acting_user_id),
                    "reviewed_at": now.isoformat(),
                    "review_notes": review_notes,
                }
            )
        elif target_status == PackageReviewStatus.REJECTED:
            if pkg.review_status != PackageReviewStatus.PENDING_APPROVAL:
                raise ValueError(f"Cannot reject package in status {pkg.review_status.value}")
            if not (review_notes and review_notes.strip()):
                raise ValueError("Rejection requires non-empty review_notes")
            update_data.update(
                {
                    "reviewed_by": str(acting_user_id),
                    "reviewed_at": now.isoformat(),
                    "review_notes": review_notes.strip(),
                }
            )
        elif target_status == PackageReviewStatus.PUBLISHED:
            if pkg.review_status != PackageReviewStatus.APPROVED:
                raise ValueError("Package must be explicitly approved before publication")
            update_data.update(
                {
                    "published_by": str(acting_user_id),
                    "published_at": now.isoformat(),
                }
            )
        else:
            raise ValueError(f"Unsupported governance target status: {target_status.value}")

        res = (
            self._client.table("project_knowledge_packages")
            .update(update_data)
            .eq("id", str(package_id))
            .execute()
        )
        return ProjectKnowledgePackageRecord.model_validate(res.data[0])

    def append_audit_log(self, entry: ProjectClosureAuditRecord) -> ProjectClosureAuditRecord:
        res = (
            self._client.table("project_closure_audit_logs")
            .insert(entry.model_dump(mode="json"))
            .execute()
        )
        return ProjectClosureAuditRecord.model_validate(res.data[0])

    def list_audit_logs_for_user(
        self, run_id: UUID, *, user_id: UUID, product_role: str
    ) -> list[ProjectClosureAuditRecord]:
        if product_role.lower() == "viewer":
            raise ProjectClosureAuthorizationError(
                "Viewers cannot access governance audit history"
            )
        # Verify user can access the parent run first
        run = self.get_run_for_user(run_id, user_id=user_id, product_role=product_role)
        if run is None:
            return []
        res = (
            self._client.table("project_closure_audit_logs")
            .select("*")
            .eq("run_id", str(run_id))
            .order("created_at", desc=True)
            .execute()
        )
        return [ProjectClosureAuditRecord.model_validate(row) for row in res.data]
