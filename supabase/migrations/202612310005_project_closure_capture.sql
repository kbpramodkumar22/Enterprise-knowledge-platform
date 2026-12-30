-- Enterprise AI Knowledge Platform
-- Level 2: Agentic Project Closure & Knowledge Capture (Additive Migration 0005)
-- Preserves all existing tables, migrations (0001-0004), and records.
-- Do not apply automatically without explicit authorization.

-- 1. Project Closure Workflow Runs (bounded execution, optimistic locking, idempotency)
CREATE TABLE IF NOT EXISTS project_closure_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_system TEXT NOT NULL DEFAULT 'simulated'
        CHECK (source_system IN ('simulated', 'jira', 'azure_devops', 'sap', 'custom')),
    external_event_id TEXT NOT NULL,
    idempotency_key TEXT NULL,
    project_code TEXT NOT NULL,
    project_name TEXT NOT NULL,
    department TEXT NULL,
    goal_summary TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'event_received'
        CHECK (status IN (
            'event_received',
            'collecting_documents',
            'extracting_knowledge',
            'evaluating_quality',
            'awaiting_input',
            'retrying',
            'escalated',
            'pending_approval',
            'approved',
            'rejected',
            'published',
            'failed'
        )),
    current_node TEXT NOT NULL DEFAULT 'goal_interpreter',
    iteration_count INTEGER NOT NULL DEFAULT 0 CHECK (iteration_count >= 0),
    max_iterations INTEGER NOT NULL DEFAULT 12 CHECK (max_iterations BETWEEN 1 AND 25),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
    CONSTRAINT chk_closure_iteration_bound CHECK (iteration_count <= max_iterations),
    CONSTRAINT chk_closure_attempt_bound CHECK (attempt_count <= max_attempts),

    adaptive_decision TEXT NULL
        CHECK (adaptive_decision IS NULL OR adaptive_decision IN (
            'continue',
            'request_missing_info',
            'flag_issue',
            'retry',
            'escalate'
        )),
    decision_reason TEXT NULL,
    task_plan JSONB NOT NULL DEFAULT '[]'::jsonb,
    document_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],

    -- Identity separation: authenticated human trigger vs. agent execution run
    triggered_by UUID NOT NULL,
    agent_execution_id UUID NOT NULL DEFAULT gen_random_uuid(),
    assigned_approver_id UUID NULL,

    -- Concurrency & lease control
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    lock_owner TEXT NULL,
    locked_until TIMESTAMPTZ NULL,

    error_message TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_closure_runs_source_event
    ON project_closure_runs (source_system, external_event_id);

CREATE UNIQUE INDEX IF NOT EXISTS uq_closure_runs_idempotency_key
    ON project_closure_runs (idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_closure_runs_status
    ON project_closure_runs (status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_closure_runs_triggered_by
    ON project_closure_runs (triggered_by, created_at DESC);

DROP TRIGGER IF EXISTS trg_project_closure_runs_updated_at ON project_closure_runs;
CREATE TRIGGER trg_project_closure_runs_updated_at
    BEFORE UPDATE ON project_closure_runs
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- 2. LangGraph Persistent Checkpoints (pause, resume, restart, concurrent execution)
CREATE TABLE IF NOT EXISTS project_closure_checkpoints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES project_closure_runs(id) ON DELETE CASCADE,
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT NULL,
    checkpoint_data JSONB NOT NULL,
    checkpoint_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    channel_versions JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_closure_checkpoint_thread_ns_id
        UNIQUE (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE INDEX IF NOT EXISTS idx_closure_checkpoints_run_id
    ON project_closure_checkpoints (run_id, created_at DESC);

-- 3. Operation-level Idempotency Registry
CREATE TABLE IF NOT EXISTS project_closure_idempotency (
    idempotency_key TEXT PRIMARY KEY,
    operation_name TEXT NOT NULL,
    run_id UUID NULL REFERENCES project_closure_runs(id) ON DELETE CASCADE,
    actor_user_id UUID NOT NULL,
    response_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Authoritative Governance & Publication Packages
-- Supabase database records are the sole authority for approval, rejection, and publication.
CREATE TABLE IF NOT EXISTS project_knowledge_packages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    closure_run_id UUID NOT NULL REFERENCES project_closure_runs(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    executive_summary TEXT NOT NULL,
    challenges JSONB NOT NULL DEFAULT '[]'::jsonb,
    root_causes JSONB NOT NULL DEFAULT '[]'::jsonb,
    solutions JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcomes JSONB NOT NULL DEFAULT '[]'::jsonb,
    quality_assessment JSONB NOT NULL DEFAULT '{}'::jsonb,

    review_status TEXT NOT NULL DEFAULT 'pending_approval'
        CHECK (review_status IN ('pending_approval', 'approved', 'rejected', 'published')),
    submitted_by UUID NOT NULL,
    reviewed_by UUID NULL,
    reviewed_at TIMESTAMPTZ NULL,
    review_notes TEXT NULL,
    published_by UUID NULL,
    published_at TIMESTAMPTZ NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_knowledge_package_per_run UNIQUE (closure_run_id),
    CONSTRAINT chk_pkg_separation_of_duties
        CHECK (reviewed_by IS NULL OR reviewed_by <> submitted_by),
    CONSTRAINT chk_pkg_rejection_requires_notes
        CHECK (
            review_status <> 'rejected'
            OR (review_notes IS NOT NULL AND length(btrim(review_notes)) > 0)
        ),
    CONSTRAINT chk_pkg_approval_requires_reviewer
        CHECK (
            review_status NOT IN ('approved', 'published')
            OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
        ),
    CONSTRAINT chk_pkg_publish_requires_publisher
        CHECK (
            review_status <> 'published'
            OR (published_by IS NOT NULL AND published_at IS NOT NULL)
        )
);

CREATE INDEX IF NOT EXISTS idx_knowledge_packages_review_status
    ON project_knowledge_packages (review_status, created_at DESC);

DROP TRIGGER IF EXISTS trg_project_knowledge_packages_updated_at ON project_knowledge_packages;
CREATE TRIGGER trg_project_knowledge_packages_updated_at
    BEFORE UPDATE ON project_knowledge_packages
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- 5. Extracted Project Lessons (mandatory non-empty source evidence references)
CREATE TABLE IF NOT EXISTS project_lessons (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    package_id UUID NOT NULL REFERENCES project_knowledge_packages(id) ON DELETE CASCADE,
    lesson_title TEXT NOT NULL,
    challenge TEXT NOT NULL,
    root_cause TEXT NOT NULL,
    solution TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reusable_guidance TEXT NOT NULL,
    confidence_score NUMERIC(4, 3) NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 1),
    evidence_refs JSONB NOT NULL
        CHECK (jsonb_typeof(evidence_refs) = 'array' AND jsonb_array_length(evidence_refs) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_project_lessons_package_id
    ON project_lessons (package_id);

-- 6. Append-Only Audit Logs (structured decisions, tool calls, evidence refs, outcomes; NO private CoT)
CREATE TABLE IF NOT EXISTS project_closure_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES project_closure_runs(id) ON DELETE CASCADE,
    package_id UUID NULL REFERENCES project_knowledge_packages(id) ON DELETE SET NULL,
    actor_user_id UUID NULL,
    actor_role TEXT NULL,
    agent_execution_id UUID NULL,
    action TEXT NOT NULL,
    node_name TEXT NULL,
    tool_name TEXT NULL,
    tool_arguments_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    decision_summary TEXT NOT NULL,
    evidence_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcome TEXT NOT NULL,
    error_message TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_closure_audit_logs_run_id
    ON project_closure_audit_logs (run_id, created_at DESC);

CREATE OR REPLACE FUNCTION prevent_project_closure_audit_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'project_closure_audit_logs is append-only; % is not permitted', TG_OP;
END;
$$;

DROP TRIGGER IF EXISTS trg_prevent_closure_audit_update ON project_closure_audit_logs;
CREATE TRIGGER trg_prevent_closure_audit_update
    BEFORE UPDATE OR DELETE ON project_closure_audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION prevent_project_closure_audit_mutation();

-- 7. Row Level Security (Default-Deny for anon/authenticated; explicit server-side service_role access)
-- All FastAPI routes verify Supabase Auth JWTs and enforce RBAC in repositories and services.
ALTER TABLE project_closure_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_closure_checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_closure_idempotency ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_knowledge_packages ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_lessons ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_closure_audit_logs ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
    project_closure_runs,
    project_closure_checkpoints,
    project_closure_idempotency,
    project_knowledge_packages,
    project_lessons,
    project_closure_audit_logs
FROM PUBLIC, anon, authenticated;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
            project_closure_runs,
            project_closure_checkpoints,
            project_closure_idempotency,
            project_knowledge_packages,
            project_lessons
        TO service_role;

        -- Service role may read and append audit logs, never mutate or delete them
        GRANT SELECT, INSERT ON TABLE project_closure_audit_logs TO service_role;
    END IF;
END;
$$;
