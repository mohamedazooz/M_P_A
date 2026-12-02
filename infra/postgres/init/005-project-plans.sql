CREATE TABLE IF NOT EXISTS project_plans (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    research_summary TEXT NOT NULL DEFAULT '',
    "references" JSONB NOT NULL DEFAULT '[]'::jsonb,
    plan_items JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'draft',
    execution_task_id VARCHAR(36),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_project_plans_project_id
    ON project_plans(project_id);
CREATE INDEX IF NOT EXISTS ix_project_plans_status
    ON project_plans(status);
CREATE INDEX IF NOT EXISTS ix_project_plans_updated_at
    ON project_plans(updated_at DESC);
