CREATE TABLE IF NOT EXISTS project_memories (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    memory_type VARCHAR(32) NOT NULL DEFAULT 'note',
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    source VARCHAR(200),
    confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_project_memories_project_updated
    ON project_memories (project_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_project_memories_search
    ON project_memories USING GIN (
        to_tsvector('simple', coalesce(title, '') || ' ' || coalesce(content, ''))
    );
