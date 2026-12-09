-- Comprehensive knowledge base fed by the scraping pipeline
-- (scripts/knowledge_ingest.sh -> Intiligence MCP evidence -> chunks here).
-- Full-text search is available immediately via search_tsv; the embedding
-- column (384 dims, e.g. all-MiniLM-L6-v2) is populated by a later embedding
-- pass and stays nullable until then.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS knowledge_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    url TEXT NOT NULL UNIQUE,
    title TEXT,
    provider TEXT NOT NULL DEFAULT 'intiligence_evidence',
    evidence_id TEXT,
    content_sha256 TEXT,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id UUID NOT NULL REFERENCES knowledge_sources(id) ON DELETE CASCADE,
    chunk_index INT NOT NULL,
    content TEXT NOT NULL,
    char_count INT NOT NULL DEFAULT 0,
    search_tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED,
    embedding VECTOR(384),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS knowledge_chunks_search_idx
    ON knowledge_chunks USING GIN (search_tsv);
CREATE INDEX IF NOT EXISTS knowledge_chunks_content_trgm_idx
    ON knowledge_chunks USING GIN (content gin_trgm_ops);
CREATE INDEX IF NOT EXISTS knowledge_sources_url_idx
    ON knowledge_sources (url);
