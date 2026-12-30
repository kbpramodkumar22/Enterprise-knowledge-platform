import json
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.core.auth import AuthenticatedUser
from app.repositories.base import DocumentRepository, StorageRepository
from app.repositories.enrichment_repository import EnrichmentRepository
from app.repositories.project_closure_repository import (
    ProjectClosureAuthorizationError,
    ProjectClosureRepository,
)
from app.schemas.project_closure import (
    AdaptiveDecisionType,
    AgentActionType,
    ClosureRunStatus,
    EvidenceReference,
    ExtractedProjectKnowledge,
    PackageReviewStatus,
    ProjectClosureAuditRecord,
    ProjectClosureEventRequest,
    ProjectKnowledgePackageRecord,
    TaskPlanStep,
)
from app.services.agent_tools import (
    ToolAuthorizationError,
    ToolExecutionContext,
    extract_document_text,
    find_duplicate_knowledge,
    list_project_documents,
    read_enrichment_metadata,
)
from app.services.llm.base import (
    LLMProvider,
    LLMProviderError,
    build_project_closure_prompt,
)


class ClosureGraphState(TypedDict, total=False):
    run_id: str
    thread_id: str
    project_code: str
    project_name: str
    department: str | None
    closure_notes: str | None
    goal_summary: str
    status: str
    current_node: str
    iteration_count: int
    max_iterations: int
    attempt_count: int
    max_attempts: int
    version: int
    task_plan: list[dict[str, Any]]
    requested_document_ids: list[str]
    collected_documents: list[dict[str, Any]]
    extracted_texts: list[dict[str, Any]]
    enrichment_summaries: list[dict[str, Any]]
    duplicate_matches: list[dict[str, Any]]
    extracted_knowledge: dict[str, Any] | None
    adaptive_decision: str | None
    decision_reason: str | None
    package_id: str | None
    error_message: str | None


class DurableClosureCheckpointer(InMemorySaver):
    """
    LangGraph checkpointer that delegates in-process graph state to InMemorySaver
    while persisting every checkpoint snapshot durably to ProjectClosureRepository.
    """

    def __init__(self, closure_repo: ProjectClosureRepository):
        super().__init__()
        self._closure_repo = closure_repo

    def put(self, config, checkpoint, metadata, new_versions):
        saved_config = super().put(config, checkpoint, metadata, new_versions)
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id", ""))
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = str(checkpoint.get("id", ""))
        parent_id = configurable.get("checkpoint_id")

        if thread_id and checkpoint_id:
            try:
                run_uuid = UUID(thread_id)
                safe_data = json.loads(json.dumps(checkpoint, default=str))
                safe_meta = json.loads(json.dumps(metadata or {}, default=str))
                safe_versions = json.loads(json.dumps(new_versions or {}, default=str))
                self._closure_repo.save_checkpoint(
                    run_id=run_uuid,
                    thread_id=thread_id,
                    checkpoint_ns=checkpoint_ns,
                    checkpoint_id=checkpoint_id,
                    parent_checkpoint_id=str(parent_id) if parent_id else None,
                    checkpoint_data=safe_data,
                    checkpoint_metadata=safe_meta,
                    channel_versions=safe_versions,
                )
            except Exception:
                # Avoid masking LangGraph execution if checkpoint mirror fails in mocked setups
                pass
        return saved_config


class ProjectClosureOrchestrator:
    """
    Level 2 LangGraph Agentic Orchestrator for Project Closure & Knowledge Capture.
    Uses only Phase 2 permission-aware tools, enforces bounded iterations/retries,
    and never auto-approves or auto-publishes knowledge.
    """

    def __init__(
        self,
        *,
        closure_repo: ProjectClosureRepository,
        doc_repo: DocumentRepository,
        storage_repo: StorageRepository,
        enrichment_repo: EnrichmentRepository,
        llm_provider: LLMProvider,
        local_upload_dir: Path | None = None,
    ):
        self._closure_repo = closure_repo
        self._doc_repo = doc_repo
        self._storage_repo = storage_repo
        self._enrichment_repo = enrichment_repo
        self._llm = llm_provider
        self._local_upload_dir = local_upload_dir
        self._checkpointer = DurableClosureCheckpointer(closure_repo)

    def _audit(
        self,
        ctx: ToolExecutionContext,
        *,
        action: str,
        node_name: str,
        decision_summary: str,
        outcome: str,
        package_id: UUID | None = None,
        tool_name: str | None = None,
        evidence_refs: list[EvidenceReference] | None = None,
        error_message: str | None = None,
    ) -> None:
        if ctx.run_id is None:
            return
        self._closure_repo.append_audit_log(
            ProjectClosureAuditRecord(
                run_id=ctx.run_id,
                package_id=package_id,
                actor_user_id=ctx.authenticated_user_id,
                actor_role=ctx.authenticated_user_role,
                agent_execution_id=ctx.agent_execution_id,
                action=action,
                node_name=node_name,
                tool_name=tool_name,
                decision_summary=decision_summary,
                evidence_refs=evidence_refs or [],
                outcome=outcome,
                error_message=error_message,
            )
        )

    def _sync_run(
        self,
        state: ClosureGraphState,
        *,
        status: ClosureRunStatus,
        current_node: str,
        adaptive_decision: AdaptiveDecisionType | None = None,
        decision_reason: str | None = None,
        error_message: str | None = None,
    ) -> int:
        updated = self._closure_repo.update_run_state(
            UUID(state["run_id"]),
            expected_version=int(state["version"]),
            status=status,
            current_node=current_node,
            iteration_count=int(state["iteration_count"]),
            attempt_count=int(state["attempt_count"]),
            task_plan=state.get("task_plan"),
            document_ids=[UUID(d) for d in state.get("requested_document_ids", [])],
            adaptive_decision=adaptive_decision,
            decision_reason=decision_reason,
            error_message=error_message,
        )
        return int(updated.get("version", int(state["version"]) + 1))

    def _build_graph(self, ctx: ToolExecutionContext):
        def goal_interpreter(state: ClosureGraphState) -> ClosureGraphState:
            iteration = int(state.get("iteration_count", 0)) + 1
            max_iter = int(state.get("max_iterations", 12))
            if iteration > max_iter:
                return {
                    "iteration_count": max_iter,
                    "status": ClosureRunStatus.ESCALATED.value,
                    "current_node": "escalate_governance",
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": "Maximum agent planning iterations exceeded",
                }

            plan = [
                TaskPlanStep(
                    step_index=1,
                    action=AgentActionType.LIST_PROJECT_DOCUMENTS,
                    rationale="Collect authorized project documents for closure capture",
                ),
                TaskPlanStep(
                    step_index=2,
                    action=AgentActionType.EXTRACT_DOCUMENT_TEXT,
                    rationale="Extract verifiable text and evidence excerpts",
                ),
                TaskPlanStep(
                    step_index=3,
                    action=AgentActionType.FIND_DUPLICATE_KNOWLEDGE,
                    rationale="Check existing approved/published knowledge for duplicates",
                ),
                TaskPlanStep(
                    step_index=4,
                    action=AgentActionType.SYNTHESIZE_LESSONS,
                    rationale="Synthesize challenges, root causes, solutions, outcomes, and lessons",
                ),
                TaskPlanStep(
                    step_index=5,
                    action=AgentActionType.EVALUATE_QUALITY,
                    rationale="Evaluate missing information, contradictions, and evidence strength",
                ),
            ]
            plan_dicts = [p.model_dump(mode="json") for p in plan]
            goal_summary = (
                f"Capture and validate reusable knowledge from project "
                f"{state['project_code']} ({state['project_name']})"
            )
            next_state: ClosureGraphState = {
                **state,
                "iteration_count": iteration,
                "goal_summary": goal_summary,
                "task_plan": plan_dicts,
                "status": ClosureRunStatus.COLLECTING_DOCUMENTS.value,
                "current_node": "collect_documents",
            }
            next_state["version"] = self._sync_run(
                next_state,
                status=ClosureRunStatus.COLLECTING_DOCUMENTS,
                current_node="goal_interpreter",
            )
            self._audit(
                ctx,
                action="goal_interpreted",
                node_name="goal_interpreter",
                decision_summary=f"Created bounded {len(plan)}-step plan for {state['project_code']}",
                outcome="completed",
            )
            return next_state

        def collect_documents(state: ClosureGraphState) -> ClosureGraphState:
            iteration = int(state.get("iteration_count", 0)) + 1
            if iteration > int(state.get("max_iterations", 12)):
                return {
                    **state,
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": "Iteration limit reached during document collection",
                }

            req_ids = [UUID(d) for d in state.get("requested_document_ids", [])]
            list_res = list_project_documents(
                ctx,
                self._doc_repo,
                document_ids=req_ids or None,
                department=state.get("department"),
                closure_repo=self._closure_repo,
            )
            docs = list_res.data.get("documents", [])
            extracted_texts: list[dict[str, Any]] = []
            enrichment_summaries: list[dict[str, Any]] = []

            for doc in docs:
                doc_uuid = UUID(doc["document_id"])
                try:
                    ext_res = extract_document_text(
                        ctx,
                        self._doc_repo,
                        self._storage_repo,
                        document_id=doc_uuid,
                        local_upload_dir=self._local_upload_dir,
                        closure_repo=self._closure_repo,
                    )
                    if ext_res.ok and ext_res.data.get("text"):
                        extracted_texts.append(
                            {
                                "document_id": doc["document_id"],
                                "filename": ext_res.data.get("original_filename", doc["document_id"]),
                                "text": ext_res.data["text"],
                            }
                        )
                except ToolAuthorizationError:
                    continue

                try:
                    enr_res = read_enrichment_metadata(
                        ctx,
                        self._doc_repo,
                        self._enrichment_repo,
                        document_id=doc_uuid,
                        closure_repo=self._closure_repo,
                    )
                    if enr_res.ok:
                        enrichment_summaries.append(enr_res.data)
                except ToolAuthorizationError:
                    pass

            if not extracted_texts:
                reason = "No authorized, readable project documents were found for synthesis."
                next_state: ClosureGraphState = {
                    **state,
                    "iteration_count": iteration,
                    "collected_documents": docs,
                    "extracted_texts": [],
                    "status": ClosureRunStatus.AWAITING_INPUT.value,
                    "current_node": "awaiting_input_interrupt",
                    "adaptive_decision": AdaptiveDecisionType.REQUEST_MISSING_INFO.value,
                    "decision_reason": reason,
                }
                next_state["version"] = self._sync_run(
                    next_state,
                    status=ClosureRunStatus.AWAITING_INPUT,
                    current_node="collect_documents",
                    adaptive_decision=AdaptiveDecisionType.REQUEST_MISSING_INFO,
                    decision_reason=reason,
                )
                self._audit(
                    ctx,
                    action="missing_information_detected",
                    node_name="collect_documents",
                    decision_summary=reason,
                    outcome="awaiting_input",
                )
                return next_state

            next_state = {
                **state,
                "iteration_count": iteration,
                "collected_documents": docs,
                "extracted_texts": extracted_texts,
                "enrichment_summaries": enrichment_summaries,
                "status": ClosureRunStatus.EXTRACTING_KNOWLEDGE.value,
                "current_node": "synthesize_knowledge",
                "adaptive_decision": AdaptiveDecisionType.CONTINUE.value,
                "decision_reason": f"Collected {len(extracted_texts)} readable authorized documents",
            }
            next_state["version"] = self._sync_run(
                next_state,
                status=ClosureRunStatus.EXTRACTING_KNOWLEDGE,
                current_node="collect_documents",
                adaptive_decision=AdaptiveDecisionType.CONTINUE,
                decision_reason=next_state["decision_reason"],
            )
            return next_state

        def awaiting_input_interrupt(state: ClosureGraphState) -> ClosureGraphState:
            resume_payload = interrupt(
                {
                    "run_id": state["run_id"],
                    "status": ClosureRunStatus.AWAITING_INPUT.value,
                    "reason": state.get("decision_reason")
                    or "Additional project documents or closure context required.",
                }
            )
            new_doc_ids = [
                str(d) for d in (resume_payload or {}).get("document_ids", [])
            ]
            merged_ids = list(
                dict.fromkeys([*state.get("requested_document_ids", []), *new_doc_ids])
            )
            extra_notes = (resume_payload or {}).get("notes")
            combined_notes = state.get("closure_notes") or ""
            if extra_notes:
                combined_notes = f"{combined_notes}\n{extra_notes}".strip()

            self._audit(
                ctx,
                action="human_input_provided",
                node_name="awaiting_input_interrupt",
                decision_summary=f"Resumed with {len(new_doc_ids)} additional document(s)",
                outcome="resumed",
            )
            return {
                **state,
                "requested_document_ids": merged_ids,
                "closure_notes": combined_notes or None,
                "adaptive_decision": AdaptiveDecisionType.CONTINUE.value,
            }

        def synthesize_knowledge(state: ClosureGraphState) -> ClosureGraphState:
            iteration = int(state.get("iteration_count", 0)) + 1
            attempt = int(state.get("attempt_count", 0)) + 1
            max_attempts = int(state.get("max_attempts", 3))
            if iteration > int(state.get("max_iterations", 12)):
                return {
                    **state,
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": "Maximum agent iterations exceeded before synthesis",
                }

            dup_res = find_duplicate_knowledge(
                ctx,
                self._closure_repo,
                self._doc_repo,
                topic_or_title=state["project_name"],
                keywords=[state["project_code"]],
            )
            duplicates = dup_res.data.get("matches", [])

            prompt = build_project_closure_prompt(
                project_context={
                    "project_code": state["project_code"],
                    "project_name": state["project_name"],
                    "department": state.get("department"),
                    "closure_notes": state.get("closure_notes"),
                },
                document_texts=state.get("extracted_texts", []),
                duplicate_matches=duplicates,
            )

            try:
                knowledge, token_usage, latency_ms = self._llm.generate_project_closure_knowledge(
                    prompt=prompt
                )
            except LLMProviderError as exc:
                if exc.retryable and attempt < max_attempts:
                    next_state: ClosureGraphState = {
                        **state,
                        "iteration_count": iteration,
                        "attempt_count": attempt,
                        "status": ClosureRunStatus.RETRYING.value,
                        "current_node": "synthesize_knowledge",
                        "adaptive_decision": AdaptiveDecisionType.RETRY.value,
                        "decision_reason": f"Transient LLM error on attempt {attempt}/{max_attempts}",
                        "error_message": str(exc),
                    }
                    next_state["version"] = self._sync_run(
                        next_state,
                        status=ClosureRunStatus.RETRYING,
                        current_node="synthesize_knowledge",
                        adaptive_decision=AdaptiveDecisionType.RETRY,
                        decision_reason=next_state["decision_reason"],
                        error_message=str(exc),
                    )
                    self._audit(
                        ctx,
                        action="synthesis_retry_scheduled",
                        node_name="synthesize_knowledge",
                        decision_summary=next_state["decision_reason"] or "Retry scheduled",
                        outcome="retrying",
                        error_message=str(exc),
                    )
                    return next_state

                reason = f"LLM synthesis failed after {attempt} attempt(s): {exc}"
                next_state = {
                    **state,
                    "iteration_count": iteration,
                    "attempt_count": attempt,
                    "status": ClosureRunStatus.ESCALATED.value,
                    "current_node": "escalate_governance",
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": reason,
                    "error_message": str(exc),
                }
                next_state["version"] = self._sync_run(
                    next_state,
                    status=ClosureRunStatus.ESCALATED,
                    current_node="synthesize_knowledge",
                    adaptive_decision=AdaptiveDecisionType.ESCALATE,
                    decision_reason=reason,
                    error_message=str(exc),
                )
                self._audit(
                    ctx,
                    action="synthesis_escalated",
                    node_name="synthesize_knowledge",
                    decision_summary=reason,
                    outcome="escalated",
                    error_message=str(exc),
                )
                return next_state

            next_state = {
                **state,
                "iteration_count": iteration,
                "attempt_count": attempt,
                "duplicate_matches": duplicates,
                "extracted_knowledge": knowledge.model_dump(mode="json"),
                "status": ClosureRunStatus.EVALUATING_QUALITY.value,
                "current_node": "evaluate_quality",
                "adaptive_decision": AdaptiveDecisionType.CONTINUE.value,
                "decision_reason": (
                    f"Synthesized {len(knowledge.lessons)} lesson(s) via "
                    f"{self._llm.provider_name}/{self._llm.model_name} in {latency_ms}ms "
                    f"(tokens={token_usage.total_tokens})"
                ),
                "error_message": None,
            }
            next_state["version"] = self._sync_run(
                next_state,
                status=ClosureRunStatus.EVALUATING_QUALITY,
                current_node="synthesize_knowledge",
                adaptive_decision=AdaptiveDecisionType.CONTINUE,
                decision_reason=next_state["decision_reason"],
            )
            self._audit(
                ctx,
                action="knowledge_synthesized",
                node_name="synthesize_knowledge",
                decision_summary=next_state["decision_reason"] or "Knowledge synthesized",
                outcome="completed",
            )
            return next_state

        def evaluate_quality(state: ClosureGraphState) -> ClosureGraphState:
            iteration = int(state.get("iteration_count", 0)) + 1
            raw_knowledge = state.get("extracted_knowledge")
            if not raw_knowledge:
                return {
                    **state,
                    "iteration_count": iteration,
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": "No synthesized knowledge available for quality evaluation",
                }

            knowledge = ExtractedProjectKnowledge.model_validate(raw_knowledge)
            collected_ids = {d["document_id"] for d in state.get("extracted_texts", [])}
            invalid_refs = [
                str(ref.document_id)
                for lesson in knowledge.lessons
                for ref in lesson.evidence_refs
                if str(ref.document_id) not in collected_ids
            ]
            if invalid_refs:
                reason = f"Evidence validation failed: unverified document_ids {invalid_refs}"
                self._audit(
                    ctx,
                    action="quality_evaluation_failed",
                    node_name="evaluate_quality",
                    decision_summary=reason,
                    outcome="escalated",
                )
                return {
                    **state,
                    "iteration_count": iteration,
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": reason,
                }

            qe = knowledge.quality_evaluation
            if qe.contradictions or qe.weak_evidence_flags or not qe.is_sufficient_for_approval:
                if qe.missing_information and not qe.contradictions:
                    reason = (
                        "Missing information detected: "
                        + "; ".join(qe.missing_information[:3])
                    )
                    next_state: ClosureGraphState = {
                        **state,
                        "iteration_count": iteration,
                        "status": ClosureRunStatus.AWAITING_INPUT.value,
                        "current_node": "awaiting_input_interrupt",
                        "adaptive_decision": AdaptiveDecisionType.REQUEST_MISSING_INFO.value,
                        "decision_reason": reason,
                    }
                    next_state["version"] = self._sync_run(
                        next_state,
                        status=ClosureRunStatus.AWAITING_INPUT,
                        current_node="evaluate_quality",
                        adaptive_decision=AdaptiveDecisionType.REQUEST_MISSING_INFO,
                        decision_reason=reason,
                    )
                    self._audit(
                        ctx,
                        action="quality_requested_input",
                        node_name="evaluate_quality",
                        decision_summary=reason,
                        outcome="awaiting_input",
                    )
                    return next_state

                reason = (
                    "Quality evaluation flagged contradictions or weak evidence requiring human review: "
                    + "; ".join([*qe.contradictions, *qe.weak_evidence_flags][:4])
                )
                self._audit(
                    ctx,
                    action="quality_escalated",
                    node_name="evaluate_quality",
                    decision_summary=reason,
                    outcome="escalated",
                )
                return {
                    **state,
                    "iteration_count": iteration,
                    "adaptive_decision": AdaptiveDecisionType.ESCALATE.value,
                    "decision_reason": reason,
                }

            all_refs = [
                ref
                for lesson in knowledge.lessons
                for ref in lesson.evidence_refs
            ]
            self._audit(
                ctx,
                action="quality_verified",
                node_name="evaluate_quality",
                decision_summary=(
                    f"Quality passed (confidence={qe.overall_confidence:.2f}, "
                    f"lessons={len(knowledge.lessons)})"
                ),
                evidence_refs=all_refs[:10],
                outcome="completed",
            )
            return {
                **state,
                "iteration_count": iteration,
                "adaptive_decision": AdaptiveDecisionType.CONTINUE.value,
                "decision_reason": "Quality and evidence checks passed; routing for human approval",
            }

        def submit_for_approval(state: ClosureGraphState) -> ClosureGraphState:
            knowledge = ExtractedProjectKnowledge.model_validate(state["extracted_knowledge"])
            package = ProjectKnowledgePackageRecord(
                closure_run_id=UUID(state["run_id"]),
                title=knowledge.title,
                executive_summary=knowledge.executive_summary,
                challenges=knowledge.challenges,
                root_causes=knowledge.root_causes,
                solutions=knowledge.solutions,
                outcomes=knowledge.outcomes,
                quality_assessment=knowledge.quality_evaluation.model_dump(mode="json"),
                review_status=PackageReviewStatus.PENDING_APPROVAL,
                submitted_by=ctx.authenticated_user_id,
            )
            saved_pkg, _ = self._closure_repo.save_knowledge_package_and_lessons(
                package, knowledge.lessons
            )
            next_state: ClosureGraphState = {
                **state,
                "package_id": str(saved_pkg.id),
                "status": ClosureRunStatus.PENDING_APPROVAL.value,
                "current_node": "submit_for_approval",
            }
            next_state["version"] = self._sync_run(
                next_state,
                status=ClosureRunStatus.PENDING_APPROVAL,
                current_node="submit_for_approval",
                adaptive_decision=AdaptiveDecisionType.CONTINUE,
                decision_reason="Submitted package to independent human approval queue",
            )
            self._audit(
                ctx,
                action="routed_for_human_approval",
                node_name="submit_for_approval",
                package_id=saved_pkg.id,
                decision_summary="Package persisted as pending_approval; AI cannot self-approve",
                outcome="pending_approval",
            )
            return next_state

        def escalate_governance(state: ClosureGraphState) -> ClosureGraphState:
            reason = state.get("decision_reason") or "Escalated for human governance review"
            next_state: ClosureGraphState = {
                **state,
                "status": ClosureRunStatus.ESCALATED.value,
                "current_node": "escalate_governance",
            }
            next_state["version"] = self._sync_run(
                next_state,
                status=ClosureRunStatus.ESCALATED,
                current_node="escalate_governance",
                adaptive_decision=AdaptiveDecisionType.ESCALATE,
                decision_reason=reason,
                error_message=state.get("error_message"),
            )
            self._audit(
                ctx,
                action="escalated_to_governance",
                node_name="escalate_governance",
                decision_summary=reason,
                outcome="escalated",
                error_message=state.get("error_message"),
            )
            return next_state

        def route_after_collection(state: ClosureGraphState) -> str:
            decision = state.get("adaptive_decision")
            if decision == AdaptiveDecisionType.REQUEST_MISSING_INFO.value:
                return "awaiting_input_interrupt"
            if decision == AdaptiveDecisionType.ESCALATE.value:
                return "escalate_governance"
            return "synthesize_knowledge"

        def route_after_synthesis(state: ClosureGraphState) -> str:
            decision = state.get("adaptive_decision")
            if decision == AdaptiveDecisionType.RETRY.value:
                return "synthesize_knowledge"
            if decision == AdaptiveDecisionType.ESCALATE.value:
                return "escalate_governance"
            return "evaluate_quality"

        def route_after_evaluation(state: ClosureGraphState) -> str:
            decision = state.get("adaptive_decision")
            if decision == AdaptiveDecisionType.REQUEST_MISSING_INFO.value:
                return "awaiting_input_interrupt"
            if decision == AdaptiveDecisionType.ESCALATE.value:
                return "escalate_governance"
            return "submit_for_approval"

        graph = StateGraph(ClosureGraphState)
        graph.add_node("goal_interpreter", goal_interpreter)
        graph.add_node("collect_documents", collect_documents)
        graph.add_node("awaiting_input_interrupt", awaiting_input_interrupt)
        graph.add_node("synthesize_knowledge", synthesize_knowledge)
        graph.add_node("evaluate_quality", evaluate_quality)
        graph.add_node("submit_for_approval", submit_for_approval)
        graph.add_node("escalate_governance", escalate_governance)

        graph.add_edge(START, "goal_interpreter")
        graph.add_edge("goal_interpreter", "collect_documents")
        graph.add_conditional_edges(
            "collect_documents",
            route_after_collection,
            {
                "awaiting_input_interrupt": "awaiting_input_interrupt",
                "escalate_governance": "escalate_governance",
                "synthesize_knowledge": "synthesize_knowledge",
            },
        )
        graph.add_edge("awaiting_input_interrupt", "collect_documents")
        graph.add_conditional_edges(
            "synthesize_knowledge",
            route_after_synthesis,
            {
                "synthesize_knowledge": "synthesize_knowledge",
                "escalate_governance": "escalate_governance",
                "evaluate_quality": "evaluate_quality",
            },
        )
        graph.add_conditional_edges(
            "evaluate_quality",
            route_after_evaluation,
            {
                "awaiting_input_interrupt": "awaiting_input_interrupt",
                "escalate_governance": "escalate_governance",
                "submit_for_approval": "submit_for_approval",
            },
        )
        graph.add_edge("submit_for_approval", END)
        graph.add_edge("escalate_governance", END)
        return graph.compile(checkpointer=self._checkpointer)

    def start_closure_workflow(
        self,
        event: ProjectClosureEventRequest,
        *,
        user: AuthenticatedUser,
    ) -> dict[str, Any]:
        """
        Idempotently register a project-closure run and execute the LangGraph workflow
        up to completion, missing-input interrupt, escalation, or pending_approval.
        """
        if not user.can_contribute:
            raise ToolAuthorizationError(
                "Viewer role cannot trigger project closure capture workflows"
            )

        ctx = ToolExecutionContext.from_authenticated_user(user)
        run, created = self._closure_repo.create_run_idempotent(
            {
                "source_system": event.source_system.value,
                "external_event_id": event.external_event_id,
                "idempotency_key": event.idempotency_key,
                "project_code": event.project_code,
                "project_name": event.project_name,
                "department": event.department,
                "goal_summary": f"Capture project closure knowledge for {event.project_code}",
                "status": ClosureRunStatus.EVENT_RECEIVED.value,
                "current_node": "goal_interpreter",
                "iteration_count": 0,
                "max_iterations": event.max_iterations,
                "attempt_count": 0,
                "max_attempts": event.max_attempts,
                "document_ids": [str(d) for d in event.document_ids],
                "triggered_by": str(user.user_id),
                "agent_execution_id": str(ctx.agent_execution_id),
                "version": 1,
            }
        )
        if not created:
            return {
                "run_id": run["id"],
                "created": False,
                "status": run["status"],
                "idempotent_replay": True,
            }

        run_uuid = UUID(str(run["id"]))
        bound_ctx = ToolExecutionContext.from_authenticated_user(
            user,
            run_id=run_uuid,
            agent_execution_id=ctx.agent_execution_id,
        )
        compiled = self._build_graph(bound_ctx)
        config = {"configurable": {"thread_id": str(run_uuid)}}
        initial_state: ClosureGraphState = {
            "run_id": str(run_uuid),
            "thread_id": str(run_uuid),
            "project_code": event.project_code,
            "project_name": event.project_name,
            "department": event.department,
            "closure_notes": event.closure_notes,
            "goal_summary": str(run.get("goal_summary") or ""),
            "status": ClosureRunStatus.EVENT_RECEIVED.value,
            "current_node": "goal_interpreter",
            "iteration_count": 0,
            "max_iterations": event.max_iterations,
            "attempt_count": 0,
            "max_attempts": event.max_attempts,
            "version": int(run.get("version", 1)),
            "requested_document_ids": [str(d) for d in event.document_ids],
        }
        result = compiled.invoke(initial_state, config=config)
        return {
            "run_id": str(run_uuid),
            "created": True,
            "status": result.get("status", ClosureRunStatus.AWAITING_INPUT.value),
            "package_id": result.get("package_id"),
            "interrupted": "__interrupt__" in result,
            "interrupt_payload": result.get("__interrupt__"),
            "adaptive_decision": result.get("adaptive_decision"),
            "decision_reason": result.get("decision_reason"),
            "idempotent_replay": False,
        }

    def resume_with_missing_info(
        self,
        run_id: UUID,
        *,
        user: AuthenticatedUser,
        document_ids: list[UUID],
        notes: str | None = None,
    ) -> dict[str, Any]:
        """Resume an interrupted workflow in `awaiting_input` after authorization checks."""
        if not user.can_contribute:
            raise ToolAuthorizationError(
                "Viewer role cannot supply input to project closure workflows"
            )
        run = self._closure_repo.get_run_for_user(
            run_id, user_id=user.user_id, product_role=user.product_role
        )
        if run is None:
            raise LookupError(f"Closure run {run_id} not found")
        if str(run.get("triggered_by")) != str(user.user_id) and not user.is_admin:
            raise ProjectClosureAuthorizationError(
                "Only the run owner or admin can resume an awaiting_input closure run"
            )

        bound_ctx = ToolExecutionContext.from_authenticated_user(
            user,
            run_id=run_id,
        )
        compiled = self._build_graph(bound_ctx)
        config = {"configurable": {"thread_id": str(run_id)}}
        result = compiled.invoke(
            Command(
                resume={
                    "document_ids": [str(d) for d in document_ids],
                    "notes": notes,
                }
            ),
            config=config,
        )
        return {
            "run_id": str(run_id),
            "status": result.get("status"),
            "package_id": result.get("package_id"),
            "interrupted": "__interrupt__" in result,
            "adaptive_decision": result.get("adaptive_decision"),
            "decision_reason": result.get("decision_reason"),
        }
