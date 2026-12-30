from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import fitz
import pytest

from app.core.auth import AuthenticatedUser
from app.repositories.project_closure_repository import ProjectClosureAuthorizationError
from app.schemas.ai_enrichment import LLMTokenUsage
from app.schemas.persistence import (
    DocumentRecord,
    DocumentVersionRecord,
    ReviewStatus,
    SupportedFileFormat,
)
from app.schemas.project_closure import (
    ClosureRunStatus,
    ClosureSourceSystem,
    EvidenceReference,
    ExtractedLesson,
    ExtractedProjectKnowledge,
    PackageReviewStatus,
    ProjectClosureEventRequest,
    ProjectKnowledgePackageRecord,
    QualityEvaluation,
)
from app.services.agent_tools import ToolAuthorizationError
from app.services.llm.base import LLMProviderError
from app.services.llm.claude_adapter import ClaudeMetadataAdapter
from app.services.llm.gemini_adapter import GeminiMetadataAdapter
from app.services.project_closure_agent import ProjectClosureOrchestrator


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _valid_knowledge(doc_id: UUID, filename: str, *, sufficient: bool = True, contradictions: list[str] | None = None, missing_info: list[str] | None = None) -> ExtractedProjectKnowledge:
    return ExtractedProjectKnowledge(
        title="Substation Digital Twin Closure Lessons",
        executive_summary="Captured key relay protection and commissioning lessons from the substation project.",
        challenges=["GOOSE failover exceeded 3ms during FAT"],
        root_causes=["VLAN QoS priority was unset on trunk ports"],
        solutions=["Configured IEEE 802.1Q priority 4 on all bay switches"],
        outcomes=["Achieved < 2.1ms failover across all protection zones"],
        lessons=[
            ExtractedLesson(
                lesson_title="Enforce IEEE 802.1Q Priority 4 in FAT Checklist",
                challenge="GOOSE latency spikes under traffic load",
                root_cause="Missing VLAN priority tagging",
                solution="Apply QoS priority 4 template prior to FAT",
                outcome="Deterministic sub-3ms protection tripping",
                reusable_guidance="Include VLAN QoS verification in standard substation FAT templates.",
                confidence_score=0.92,
                evidence_refs=[
                    EvidenceReference(
                        document_id=doc_id,
                        filename=filename,
                        page_or_section="Page 1",
                        excerpt="IEEE 802.1Q priority 4 reduced GOOSE failover below 3ms.",
                    )
                ],
            )
        ],
        quality_evaluation=QualityEvaluation(
            duplicate_signals=[],
            missing_information=missing_info or [],
            contradictions=contradictions or [],
            weak_evidence_flags=[],
            overall_confidence=0.92 if sufficient else 0.48,
            is_sufficient_for_approval=sufficient,
        ),
    )


def _setup_repos(contributor_id: UUID, doc_id: UUID):
    doc = DocumentRecord(
        id=doc_id,
        title="IEC 61850 Commissioning Report",
        department="Grid Automation",
        uploader_id=contributor_id,
        document_owner_id=contributor_id,
        review_status=ReviewStatus.PENDING_REVIEW,
    )
    ver = DocumentVersionRecord(
        document_id=doc_id,
        version_number=1,
        original_filename="commissioning.pdf",
        stored_filename="commissioning.pdf",
        storage_path="docs/commissioning.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=1024,
        sha256_checksum="a" * 64,
    )
    doc_repo = MagicMock()
    doc_repo.list_documents.return_value = [doc]
    doc_repo.list_approved_documents.return_value = []
    doc_repo.get_document.side_effect = lambda did: doc if did == doc_id else None
    doc_repo.get_current_version.side_effect = lambda did: ver if did == doc_id else None

    storage_repo = MagicMock()
    storage_repo.download_file.return_value = _make_pdf_bytes(
        "IEEE 802.1Q priority 4 reduced GOOSE failover below 3ms during substation FAT."
    )

    enrichment_repo = MagicMock()
    enrichment_repo.get_latest_for_document.return_value = None

    closure_repo = MagicMock()
    run_id = uuid4()
    run_state = {
        "id": str(run_id),
        "status": ClosureRunStatus.EVENT_RECEIVED.value,
        "triggered_by": str(contributor_id),
        "version": 1,
    }
    closure_repo.create_run_idempotent.return_value = (dict(run_state), True)
    closure_repo.get_run_for_user.return_value = dict(run_state)
    closure_repo.list_published_packages.return_value = []

    def _update_state(rid, **kwargs):
        run_state["version"] = kwargs["expected_version"] + 1
        run_state["status"] = kwargs["status"].value
        return dict(run_state)

    closure_repo.update_run_state.side_effect = _update_state

    def _save_pkg(pkg, lessons):
        return pkg, [{"id": str(uuid4())} for _ in lessons]

    closure_repo.save_knowledge_package_and_lessons.side_effect = _save_pkg
    return closure_repo, doc_repo, storage_repo, enrichment_repo, run_id


def test_gemini_and_claude_adapters_generate_project_closure_knowledge():
    doc_id = uuid4()
    sample_json = _valid_knowledge(doc_id, "commissioning.pdf").model_dump_json()

    # Gemini adapter
    gemini = GeminiMetadataAdapter(api_key="test-gemini-key", max_retries=0)
    gemini._client = MagicMock()
    gemini._client.models.generate_content.return_value = SimpleNamespace(
        text=sample_json,
        usage_metadata=SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=80,
            total_token_count=180,
        ),
    )
    g_out, g_usage, _ = gemini.generate_project_closure_knowledge(prompt="test prompt")
    assert g_out.title == "Substation Digital Twin Closure Lessons"
    assert g_usage.total_tokens == 180

    # Claude adapter
    claude = ClaudeMetadataAdapter(api_key="test-claude-key", max_retries=0)
    claude._client = MagicMock()
    claude._client.messages.create.return_value = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=sample_json)],
        usage=SimpleNamespace(input_tokens=110, output_tokens=90),
    )
    c_out, c_usage, _ = claude.generate_project_closure_knowledge(prompt="test prompt")
    assert c_out.lessons[0].evidence_refs[0].document_id == doc_id
    assert c_usage.total_tokens == 200


def test_langgraph_happy_path_routes_to_pending_approval_and_never_auto_approves():
    contributor_id = uuid4()
    doc_id = uuid4()
    user = AuthenticatedUser(
        user_id=contributor_id,
        email="contrib@siemens.example",
        app_metadata={"role": "contributor"},
    )
    closure_repo, doc_repo, storage_repo, enrichment_repo, run_id = _setup_repos(
        contributor_id, doc_id
    )

    llm = MagicMock()
    llm.provider_name = "gemini"
    llm.model_name = "gemini-2.5-flash"
    llm.generate_project_closure_knowledge.return_value = (
        _valid_knowledge(doc_id, "commissioning.pdf"),
        LLMTokenUsage(input_tokens=120, output_tokens=90, total_tokens=210),
        45,
    )

    orchestrator = ProjectClosureOrchestrator(
        closure_repo=closure_repo,
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=llm,
    )
    evt = ProjectClosureEventRequest(
        source_system=ClosureSourceSystem.SIMULATED,
        external_event_id="sim-happy-001",
        project_code="SUB-2026",
        project_name="Substation Digital Twin",
        document_ids=[doc_id],
    )
    res = orchestrator.start_closure_workflow(evt, user=user)

    assert res["created"] is True
    assert res["status"] == ClosureRunStatus.PENDING_APPROVAL.value
    assert res["package_id"] is not None
    assert res["interrupted"] is False
    # Durable checkpoints and structured audit logs recorded
    assert closure_repo.save_checkpoint.call_count >= 1
    assert closure_repo.append_audit_log.call_count >= 4
    saved_pkg = closure_repo.save_knowledge_package_and_lessons.call_args.args[0]
    assert isinstance(saved_pkg, ProjectKnowledgePackageRecord)
    assert saved_pkg.review_status == PackageReviewStatus.PENDING_APPROVAL
    assert saved_pkg.reviewed_by is None


def test_langgraph_contradiction_and_unverified_evidence_escalate():
    contributor_id = uuid4()
    doc_id = uuid4()
    user = AuthenticatedUser(
        user_id=contributor_id,
        email="contrib@siemens.example",
        app_metadata={"role": "contributor"},
    )
    closure_repo, doc_repo, storage_repo, enrichment_repo, _ = _setup_repos(
        contributor_id, doc_id
    )

    # Case 1: Contradiction in quality evaluation -> escalated
    llm = MagicMock()
    llm.provider_name = "claude"
    llm.model_name = "claude-sonnet-5-6"
    llm.generate_project_closure_knowledge.return_value = (
        _valid_knowledge(
            doc_id,
            "commissioning.pdf",
            sufficient=False,
            contradictions=["Report A states 2ms failover while Report B states 18ms"],
        ),
        LLMTokenUsage(total_tokens=150),
        30,
    )
    orchestrator = ProjectClosureOrchestrator(
        closure_repo=closure_repo,
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=llm,
    )
    res = orchestrator.start_closure_workflow(
        ProjectClosureEventRequest(
            external_event_id="sim-contra-001",
            project_code="SUB-2026",
            project_name="Substation",
            document_ids=[doc_id],
        ),
        user=user,
    )
    assert res["status"] == ClosureRunStatus.ESCALATED.value
    closure_repo.save_knowledge_package_and_lessons.assert_not_called()

    # Case 2: Hallucinated document_id in evidence_refs -> escalated
    fake_doc_id = uuid4()
    llm.generate_project_closure_knowledge.return_value = (
        _valid_knowledge(fake_doc_id, "hallucinated.pdf", sufficient=True),
        LLMTokenUsage(total_tokens=150),
        30,
    )
    res2 = orchestrator.start_closure_workflow(
        ProjectClosureEventRequest(
            external_event_id="sim-halluc-001",
            project_code="SUB-2026",
            project_name="Substation",
            document_ids=[doc_id],
        ),
        user=user,
    )
    assert res2["status"] == ClosureRunStatus.ESCALATED.value
    assert "Evidence validation failed" in (res2["decision_reason"] or "")


def test_langgraph_retry_exhaustion_escalates_cleanly():
    contributor_id = uuid4()
    doc_id = uuid4()
    user = AuthenticatedUser(
        user_id=contributor_id,
        email="contrib@siemens.example",
        app_metadata={"role": "contributor"},
    )
    closure_repo, doc_repo, storage_repo, enrichment_repo, _ = _setup_repos(
        contributor_id, doc_id
    )

    llm = MagicMock()
    llm.provider_name = "gemini"
    llm.model_name = "gemini-2.5-flash"
    llm.generate_project_closure_knowledge.side_effect = LLMProviderError(
        "Rate limit exceeded", retryable=True
    )

    orchestrator = ProjectClosureOrchestrator(
        closure_repo=closure_repo,
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=llm,
    )
    res = orchestrator.start_closure_workflow(
        ProjectClosureEventRequest(
            external_event_id="sim-retry-001",
            project_code="SUB-2026",
            project_name="Substation",
            document_ids=[doc_id],
            max_attempts=2,
        ),
        user=user,
    )
    assert res["status"] == ClosureRunStatus.ESCALATED.value
    assert llm.generate_project_closure_knowledge.call_count == 2


def test_langgraph_missing_info_interrupt_and_checkpoint_resume():
    contributor_id = uuid4()
    doc_id = uuid4()
    user = AuthenticatedUser(
        user_id=contributor_id,
        email="contrib@siemens.example",
        app_metadata={"role": "contributor"},
    )
    closure_repo, doc_repo, storage_repo, enrichment_repo, run_id = _setup_repos(
        contributor_id, doc_id
    )
    # Initially no documents available -> triggers awaiting_input interrupt
    doc_repo.list_documents.return_value = []

    llm = MagicMock()
    llm.provider_name = "gemini"
    llm.model_name = "gemini-2.5-flash"
    llm.generate_project_closure_knowledge.return_value = (
        _valid_knowledge(doc_id, "commissioning.pdf"),
        LLMTokenUsage(total_tokens=200),
        40,
    )

    orchestrator = ProjectClosureOrchestrator(
        closure_repo=closure_repo,
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=llm,
    )
    start_res = orchestrator.start_closure_workflow(
        ProjectClosureEventRequest(
            external_event_id="sim-resume-001",
            project_code="SUB-2026",
            project_name="Substation",
        ),
        user=user,
    )
    assert start_res["interrupted"] is True
    assert start_res["status"] == ClosureRunStatus.AWAITING_INPUT.value

    # Now contributor supplies the missing document and resumes from checkpoint
    doc_repo.list_documents.return_value = [
        DocumentRecord(
            id=doc_id,
            title="IEC 61850 Commissioning Report",
            uploader_id=contributor_id,
            document_owner_id=contributor_id,
            review_status=ReviewStatus.PENDING_REVIEW,
        )
    ]
    resume_res = orchestrator.resume_with_missing_info(
        run_id,
        user=user,
        document_ids=[doc_id],
        notes="Attached missing commissioning report",
    )
    assert resume_res["interrupted"] is False
    assert resume_res["status"] == ClosureRunStatus.PENDING_APPROVAL.value
    assert resume_res["package_id"] is not None


def test_orchestrator_rbac_and_idempotent_replay():
    contributor_id = uuid4()
    other_contributor_id = uuid4()
    doc_id = uuid4()
    closure_repo, doc_repo, storage_repo, enrichment_repo, run_id = _setup_repos(
        contributor_id, doc_id
    )

    llm = MagicMock()
    orchestrator = ProjectClosureOrchestrator(
        closure_repo=closure_repo,
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=llm,
    )

    viewer = AuthenticatedUser(
        user_id=uuid4(),
        email="viewer@siemens.example",
        app_metadata={"role": "viewer"},
    )
    with pytest.raises(ToolAuthorizationError):
        orchestrator.start_closure_workflow(
            ProjectClosureEventRequest(
                external_event_id="sim-viewer-blocked",
                project_code="SUB-2026",
                project_name="Substation",
            ),
            user=viewer,
        )

    other_contributor = AuthenticatedUser(
        user_id=other_contributor_id,
        email="other@siemens.example",
        app_metadata={"role": "contributor"},
    )
    with pytest.raises(ProjectClosureAuthorizationError):
        orchestrator.resume_with_missing_info(
            run_id,
            user=other_contributor,
            document_ids=[doc_id],
        )

    # Idempotent replay does not re-execute LLM
    closure_repo.create_run_idempotent.return_value = (
        {"id": str(run_id), "status": ClosureRunStatus.PENDING_APPROVAL.value},
        False,
    )
    contributor = AuthenticatedUser(
        user_id=contributor_id,
        email="contrib@siemens.example",
        app_metadata={"role": "contributor"},
    )
    replay_res = orchestrator.start_closure_workflow(
        ProjectClosureEventRequest(
            external_event_id="sim-dup-evt",
            project_code="SUB-2026",
            project_name="Substation",
        ),
        user=contributor,
    )
    assert replay_res["idempotent_replay"] is True
    assert replay_res["created"] is False
    llm.generate_project_closure_knowledge.assert_not_called()
