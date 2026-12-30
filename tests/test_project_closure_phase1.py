from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.project_closure import (
    AgentActionType,
    ClosureSourceSystem,
    EvidenceReference,
    ExecutionIdentityContext,
    ExtractedLesson,
    PackageReviewStatus,
    ProjectClosureAgentState,
    ProjectClosureAuditRecord,
    ProjectClosureEventRequest,
    ProjectKnowledgePackageRecord,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MIGRATION_0005 = (
    PROJECT_ROOT
    / "supabase"
    / "migrations"
    / "202612310005_project_closure_capture.sql"
)


def test_langgraph_is_installed_and_importable():
    import langgraph
    import langgraph.checkpoint
    from langgraph.graph import StateGraph

    assert StateGraph is not None
    assert hasattr(langgraph, "__name__")
    assert hasattr(langgraph.checkpoint, "__name__")


def test_migration_0005_is_additive_and_enforces_rls_and_governance():
    sql = MIGRATION_0005.read_text(encoding="utf-8")

    # Additive only: never drops or alters existing core tables
    for forbidden in (
        "DROP TABLE",
        "ALTER TABLE documents",
        "ALTER TABLE document_versions",
        "ALTER TABLE document_audit_logs",
        "ALTER TABLE document_enrichments",
    ):
        assert forbidden not in sql

    # Required new tables, RLS, and service_role grants
    for table_name in (
        "project_closure_runs",
        "project_closure_checkpoints",
        "project_closure_idempotency",
        "project_knowledge_packages",
        "project_lessons",
        "project_closure_audit_logs",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table_name}" in sql
        assert f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;" in sql

    assert "FROM PUBLIC, anon, authenticated;" in sql
    assert "TO service_role;" in sql
    assert "chk_pkg_separation_of_duties" in sql
    assert "chk_pkg_rejection_requires_notes" in sql
    assert "prevent_project_closure_audit_mutation" in sql


def test_agent_state_enforces_bounded_iterations_and_attempts():
    identity = ExecutionIdentityContext(
        authenticated_user_id=uuid4(),
        authenticated_user_role="contributor",
        permitted_actions=[AgentActionType.LIST_PROJECT_DOCUMENTS],
    )

    with pytest.raises(ValidationError, match="iteration_count cannot exceed max_iterations"):
        ProjectClosureAgentState(
            run_id=uuid4(),
            identity=identity,
            project_code="PRJ-101",
            project_name="Grid Upgrade",
            goal_summary="Capture project lessons",
            iteration_count=13,
            max_iterations=12,
        )

    with pytest.raises(ValidationError, match="attempt_count cannot exceed max_attempts"):
        ProjectClosureAgentState(
            run_id=uuid4(),
            identity=identity,
            project_code="PRJ-101",
            project_name="Grid Upgrade",
            goal_summary="Capture project lessons",
            attempt_count=4,
            max_attempts=3,
        )


def test_extracted_lesson_requires_non_empty_evidence_refs():
    with pytest.raises(ValidationError):
        ExtractedLesson(
            lesson_title="Relay Timing Calibration",
            challenge="Delayed GOOSE failover",
            root_cause="Misconfigured VLAN priority",
            solution="Set IEEE 802.1Q priority 4",
            outcome="Failover under 3ms",
            reusable_guidance="Validate VLAN QoS in FAT",
            confidence_score=0.91,
            evidence_refs=[],
        )

    valid = ExtractedLesson(
        lesson_title="Relay Timing Calibration",
        challenge="Delayed GOOSE failover",
        root_cause="Misconfigured VLAN priority",
        solution="Set IEEE 802.1Q priority 4",
        outcome="Failover under 3ms",
        reusable_guidance="Validate VLAN QoS in FAT",
        confidence_score=0.91,
        evidence_refs=[
            EvidenceReference(
                document_id=uuid4(),
                filename="iec61850-commissioning.pdf",
                page_or_section="Page 4",
                excerpt="VLAN priority 4 reduced GOOSE latency below 3ms.",
            )
        ],
    )
    assert len(valid.evidence_refs) == 1


def test_knowledge_package_enforces_separation_of_duties_and_rejection_notes():
    submitter_id = uuid4()
    reviewer_id = uuid4()
    run_id = uuid4()

    with pytest.raises(ValidationError, match="Separation of duties"):
        ProjectKnowledgePackageRecord(
            closure_run_id=run_id,
            title="Substation Closure Knowledge",
            executive_summary="Summary of commissioning lessons.",
            review_status=PackageReviewStatus.APPROVED,
            submitted_by=submitter_id,
            reviewed_by=submitter_id,
            reviewed_at=datetime.now(timezone.utc),
        )

    with pytest.raises(ValidationError, match="Rejection requires non-empty review_notes"):
        ProjectKnowledgePackageRecord(
            closure_run_id=run_id,
            title="Substation Closure Knowledge",
            executive_summary="Summary of commissioning lessons.",
            review_status=PackageReviewStatus.REJECTED,
            submitted_by=submitter_id,
            reviewed_by=reviewer_id,
            reviewed_at=datetime.now(timezone.utc),
            review_notes="   ",
        )


def test_audit_record_forbids_private_chain_of_thought_fields():
    with pytest.raises(ValidationError):
        ProjectClosureAuditRecord(
            run_id=uuid4(),
            action="node_executed",
            decision_summary="Selected extract_document_text tool",
            outcome="completed",
            chain_of_thought="private reasoning must never be persisted",
        )


def test_project_closure_event_request_accepts_simulated_and_external_sources():
    evt = ProjectClosureEventRequest(
        source_system=ClosureSourceSystem.SIMULATED,
        external_event_id="sim-evt-001",
        idempotency_key="idem-key-12345678",
        project_code="SUB-2026",
        project_name="Substation Digital Twin Closure",
        department="Grid Automation",
    )
    assert evt.source_system == ClosureSourceSystem.SIMULATED
    assert evt.max_iterations == 12
