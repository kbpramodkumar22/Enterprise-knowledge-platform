from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ClosureSourceSystem(StrEnum):
    SIMULATED = "simulated"
    JIRA = "jira"
    AZURE_DEVOPS = "azure_devops"
    SAP = "sap"
    CUSTOM = "custom"


class ClosureRunStatus(StrEnum):
    EVENT_RECEIVED = "event_received"
    COLLECTING_DOCUMENTS = "collecting_documents"
    EXTRACTING_KNOWLEDGE = "extracting_knowledge"
    EVALUATING_QUALITY = "evaluating_quality"
    AWAITING_INPUT = "awaiting_input"
    RETRYING = "retrying"
    ESCALATED = "escalated"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    PUBLISHED = "published"
    FAILED = "failed"


class AdaptiveDecisionType(StrEnum):
    CONTINUE = "continue"
    REQUEST_MISSING_INFO = "request_missing_info"
    FLAG_ISSUE = "flag_issue"
    RETRY = "retry"
    ESCALATE = "escalate"


class AgentActionType(StrEnum):
    """Explicit bounded allowlist of actions the Level 2 agent may plan or invoke."""

    LIST_PROJECT_DOCUMENTS = "list_project_documents"
    EXTRACT_DOCUMENT_TEXT = "extract_document_text"
    READ_ENRICHMENT_METADATA = "read_enrichment_metadata"
    FIND_DUPLICATE_KNOWLEDGE = "find_duplicate_knowledge"
    SYNTHESIZE_LESSONS = "synthesize_lessons"
    EVALUATE_QUALITY = "evaluate_quality"
    REQUEST_MISSING_INFO = "request_missing_info"
    ROUTE_FOR_APPROVAL = "route_for_approval"
    ESCALATE_TO_GOVERNANCE = "escalate_to_governance"


class PackageReviewStatus(StrEnum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    PUBLISHED = "published"


class ExecutionIdentityContext(BaseModel):
    """Separates authenticated human identity, agent execution identity, and permitted tools."""

    model_config = ConfigDict(extra="forbid")

    authenticated_user_id: UUID
    authenticated_user_role: str = Field(min_length=1, max_length=64)
    agent_execution_id: UUID = Field(default_factory=uuid4)
    agent_name: str = Field(default="project_closure_capture_agent", max_length=100)
    permitted_actions: list[AgentActionType] = Field(default_factory=list)


class EvidenceReference(BaseModel):
    """Traceable source-document citation backing extracted knowledge."""

    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    filename: str = Field(min_length=1, max_length=255)
    page_or_section: str = Field(min_length=1, max_length=120)
    excerpt: str = Field(min_length=1, max_length=1000)


class TaskPlanStep(BaseModel):
    """Single bounded step in the agent's dynamic execution plan."""

    model_config = ConfigDict(extra="forbid")

    step_index: int = Field(ge=1, le=25)
    action: AgentActionType
    rationale: str = Field(min_length=1, max_length=500)
    status: str = Field(
        default="pending",
        pattern=r"^(pending|in_progress|completed|skipped|failed)$",
    )


class ExtractedLesson(BaseModel):
    """Structured lesson learned with mandatory source-document evidence."""

    model_config = ConfigDict(extra="forbid")

    lesson_title: str = Field(min_length=3, max_length=200)
    challenge: str = Field(min_length=3, max_length=2000)
    root_cause: str = Field(min_length=3, max_length=2000)
    solution: str = Field(min_length=3, max_length=2000)
    outcome: str = Field(min_length=3, max_length=2000)
    reusable_guidance: str = Field(min_length=3, max_length=2000)
    confidence_score: float = Field(ge=0.0, le=1.0)
    evidence_refs: list[EvidenceReference] = Field(min_length=1)


class QualityEvaluation(BaseModel):
    """Quality, uncertainty, duplicate, and contradiction assessment."""

    model_config = ConfigDict(extra="forbid")

    duplicate_signals: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    weak_evidence_flags: list[str] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    is_sufficient_for_approval: bool


class ExtractedProjectKnowledge(BaseModel):
    """Validated LLM synthesis output for a project closure package."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=240)
    executive_summary: str = Field(min_length=10, max_length=4000)
    challenges: list[str] = Field(default_factory=list)
    root_causes: list[str] = Field(default_factory=list)
    solutions: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    lessons: list[ExtractedLesson] = Field(min_length=1)
    quality_evaluation: QualityEvaluation


class ProjectClosureEventRequest(BaseModel):
    """Extensible event contract for simulated or external PM project-closure triggers."""

    model_config = ConfigDict(extra="forbid")

    source_system: ClosureSourceSystem = ClosureSourceSystem.SIMULATED
    external_event_id: str = Field(min_length=1, max_length=160)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=160)
    project_code: str = Field(min_length=2, max_length=64)
    project_name: str = Field(min_length=2, max_length=200)
    department: str | None = Field(default=None, max_length=120)
    document_ids: list[UUID] = Field(default_factory=list, max_length=50)
    closure_notes: str | None = Field(default=None, max_length=3000)
    max_iterations: int = Field(default=12, ge=1, le=25)
    max_attempts: int = Field(default=3, ge=1, le=10)


class ProjectClosureAgentState(BaseModel):
    """
    Bounded LangGraph agent state persisted across checkpoints.
    Never stores or overrides authoritative human governance/approval state.
    """

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    identity: ExecutionIdentityContext
    project_code: str
    project_name: str
    goal_summary: str
    status: ClosureRunStatus = ClosureRunStatus.EVENT_RECEIVED
    current_node: str = "goal_interpreter"
    iteration_count: int = Field(default=0, ge=0)
    max_iterations: int = Field(default=12, ge=1, le=25)
    attempt_count: int = Field(default=0, ge=0)
    max_attempts: int = Field(default=3, ge=1, le=10)
    task_plan: list[TaskPlanStep] = Field(default_factory=list)
    collected_document_ids: list[UUID] = Field(default_factory=list)
    extracted_knowledge: ExtractedProjectKnowledge | None = None
    adaptive_decision: AdaptiveDecisionType | None = None
    decision_reason: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def _validate_bounds(self) -> "ProjectClosureAgentState":
        if self.iteration_count > self.max_iterations:
            raise ValueError("iteration_count cannot exceed max_iterations")
        if self.attempt_count > self.max_attempts:
            raise ValueError("attempt_count cannot exceed max_attempts")
        return self


class ProjectKnowledgePackageRecord(BaseModel):
    """Authoritative governance record persisted in `project_knowledge_packages`."""

    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    closure_run_id: UUID
    title: str
    executive_summary: str
    challenges: list[str] = Field(default_factory=list)
    root_causes: list[str] = Field(default_factory=list)
    solutions: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    quality_assessment: dict[str, Any] = Field(default_factory=dict)
    review_status: PackageReviewStatus = PackageReviewStatus.PENDING_APPROVAL
    submitted_by: UUID
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    published_by: UUID | None = None
    published_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def _validate_governance_rules(self) -> "ProjectKnowledgePackageRecord":
        if self.reviewed_by is not None and self.reviewed_by == self.submitted_by:
            raise ValueError("Separation of duties violation: reviewer cannot be submitter")
        if self.review_status == PackageReviewStatus.REJECTED and not (
            self.review_notes and self.review_notes.strip()
        ):
            raise ValueError("Rejection requires non-empty review_notes")
        if self.review_status in {
            PackageReviewStatus.APPROVED,
            PackageReviewStatus.PUBLISHED,
        } and (self.reviewed_by is None or self.reviewed_at is None):
            raise ValueError("Approved or published package requires reviewed_by and reviewed_at")
        if self.review_status == PackageReviewStatus.PUBLISHED and (
            self.published_by is None or self.published_at is None
        ):
            raise ValueError("Published package requires published_by and published_at")
        return self


class ProjectClosureAuditRecord(BaseModel):
    """
    Append-only structured audit record.
    Forbids raw chain-of-thought fields; records only decision summaries, tool calls,
    evidence references, and outcomes.
    """

    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    package_id: UUID | None = None
    actor_user_id: UUID | None = None
    actor_role: str | None = None
    agent_execution_id: UUID | None = None
    action: str = Field(min_length=1, max_length=120)
    node_name: str | None = Field(default=None, max_length=120)
    tool_name: str | None = Field(default=None, max_length=120)
    tool_arguments_summary: dict[str, Any] = Field(default_factory=dict)
    decision_summary: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    outcome: str = Field(min_length=1, max_length=200)
    error_message: str | None = Field(default=None, max_length=2000)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
