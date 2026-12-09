#!/usr/bin/env bash
# Knowledge ingestion wrapper (run on the VPS host).
# Fetches pages through Intiligence MCP inside the Hermes container, chunks
# them, and loads knowledge_sources/knowledge_chunks into Postgres.
#
# Usage: bash scripts/knowledge_ingest.sh https://example.com https://docs.python.org/3/
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <url> [url...]" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SQL_TMP="$(mktemp /tmp/knowledge_ingest.XXXXXX.sql)"
trap 'rm -f "$SQL_TMP"' EXIT

docker cp "${SCRIPT_DIR}/knowledge_ingest.py" mpa-hermes:/tmp/knowledge_ingest.py
docker exec mpa-hermes /opt/hermes/.venv/bin/python /tmp/knowledge_ingest.py \
  --out /tmp/knowledge_ingest.sql "$@"
docker cp mpa-hermes:/tmp/knowledge_ingest.sql "$SQL_TMP"

# Schema is normally created by infra/postgres/init/006-knowledge-base.sql at
# first boot; apply idempotently here too for existing volumes.
docker exec -i mpa-postgres psql -U mpa -d mpa -v ON_ERROR_STOP=1 \
  < "${SCRIPT_DIR}/../infra/postgres/init/006-knowledge-base.sql"
docker exec -i mpa-postgres psql -U mpa -d mpa -v ON_ERROR_STOP=1 < "$SQL_TMP"

docker exec mpa-postgres psql -U mpa -d mpa -c \
  "SELECT count(*) AS sources FROM knowledge_sources; SELECT count(*) AS chunks FROM knowledge_chunks;"
echo "[ingest] done"
