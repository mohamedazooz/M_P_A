#!/usr/bin/env bash
# Populate knowledge_chunks.embedding for chunks that lack one.
# Exports pending chunks from Postgres, embeds them inside the Hermes
# container with fastembed (local, 384-dim), applies the UPDATEs, verifies.
set -eu
cd "$(dirname "$0")/.."

docker exec mpa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -A -c "SELECT json_agg(json_build_object('\''id'\'', id, '\''content'\'', content)) FROM knowledge_chunks WHERE embedding IS NULL;"' > /tmp/chunks.json
docker cp /tmp/chunks.json mpa-hermes:/tmp/chunks.json
docker cp scripts/knowledge_embed.py mpa-hermes:/tmp/knowledge_embed.py
docker exec mpa-hermes /opt/hermes/.venv/bin/python /tmp/knowledge_embed.py
docker cp mpa-hermes:/tmp/embed_updates.sql /tmp/embed_updates.sql
docker cp /tmp/embed_updates.sql mpa-postgres:/tmp/embed_updates.sql
docker exec mpa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /tmp/embed_updates.sql' | tail -3
docker exec mpa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -A -c "SELECT count(*), count(embedding) FROM knowledge_chunks;"'
