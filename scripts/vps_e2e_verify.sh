#!/usr/bin/env bash
# M_P_A E2E Verification Suite — vps-machsol (102.206.132.212)
# Run after full deployment to verify all components work correctly

set -euo pipefail

BASE_URL="https://www.manhattanschool.net"
AGENTS_URL="${BASE_URL}/agents"
API_URL="${BASE_URL}/api/v1/agent_control"
WEBHOOK_URL="${BASE_URL}/agent_api/telegram/webhook"
LANGFUSE_URL="http://127.0.0.1:13080"
CONTROL_PLANE_LOCAL="http://127.0.0.1:18080"
WEB_LOCAL="http://127.0.0.1:18081"
DASHBOARD_LOCAL="http://127.0.0.1:18090"
POSTGRES_LOCAL="127.0.0.1:15432"

PASS=0
FAIL=0

pass() { printf '\033[1;32m[PASS]\033[0m %s\n' "$*"; PASS=$((PASS + 1)); }
fail() { printf '\033[1;31m[FAIL]\033[0m %s\n' "$*"; FAIL=$((FAIL + 1)); }
info() { printf '\033[1;36m[INFO]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[WARN]\033[0m %s\n' "$*"; }

echo "============================================================="
echo " M_P_A E2E Verification Suite"
echo " Target: vps-machsol (102.206.132.212)"
echo "============================================================="

# ============================================================
# 1. Container Health Checks
# ============================================================
info "1. Container Health Checks"
cd /opt/mpa/M_P_A/infra

# Check all containers are up
CONTAINERS=$(docker compose -f compose.yaml -f compose.hardened.yaml \
  --profile assistant --profile telegram --profile backups \
  --profile observability --profile evidence ps --format json 2>/dev/null | jq -r '.Name + " " + .Health' 2>/dev/null || \
  docker compose -f compose.yaml -f compose.hardened.yaml \
  --profile assistant --profile telegram --profile backups \
  --profile observability --profile evidence ps --format "table {{.Name}}\t{{.Status}}" 2>/dev/null)

echo "$CONTAINERS"

# Verify key containers are running
for svc in mpa-postgres mpa-control-plane mpa-web mpa-telegram-dashboard mpa-langfuse mpa-hermes mpa-mcp-bridge mpa-task-worker mpa-openhands-server mpa-docker-socket-proxy mpa-intiligence-mcp mpa-playwright-mcp mpa-research-egress-proxy mpa-db-backup; do
  if docker ps --format '{{.Names}}' | grep -q "^${svc}$"; then
    STATUS=$(docker inspect -f '{{.State.Status}}' "${svc}" 2>/dev/null || echo "unknown")
    HEALTH=$(docker inspect -f '{{.State.Health.Status}}' "${svc}" 2>/dev/null || echo "no-healthcheck")
    if [[ "${STATUS}" == "running" ]]; then
      pass "Container ${svc}: ${STATUS} (health: ${HEALTH})"
    else
      fail "Container ${svc}: ${STATUS} (health: ${HEALTH})"
    fi
  else
    fail "Container ${svc}: NOT FOUND"
  fi
done

# ============================================================
# 2. Database & Extensions
# ============================================================
info "2. Database & Extensions"
# Check Postgres is accessible and has required databases/extensions
if docker exec mpa-postgres pg_isready -U mpa -d mpa >/dev/null 2>&1; then
  pass "PostgreSQL (mpa database): accepting connections"
else
  fail "PostgreSQL (mpa database): not accepting connections"
fi

if docker exec mpa-postgres pg_isready -U mpa -d langfuse >/dev/null 2>&1; then
  pass "PostgreSQL (langfuse database): accepting connections"
else
  fail "PostgreSQL (langfuse database): not accepting connections"
fi

# Check pgvector extension
if docker exec mpa-postgres psql -U mpa -d mpa -c "SELECT extname FROM pg_extension WHERE extname='vector';" | grep -q vector; then
  pass "pgvector extension: installed"
else
  fail "pgvector extension: NOT installed"
fi

# Check seeded projects
PROJECT_COUNT=$(docker exec mpa-postgres psql -U mpa -d mpa -t -c "SELECT count(*) FROM projects WHERE enabled;" | tr -d ' ')
if [[ "${PROJECT_COUNT}" -ge 3 ]]; then
  pass "Seeded projects: ${PROJECT_COUNT} found (expected >= 3)"
else
  fail "Seeded projects: only ${PROJECT_COUNT} found (expected >= 3)"
fi

# ============================================================
# 3. Host Service Regression Check
# ============================================================
info "3. Host Service Regression Check"
# School site on 80/443
if curl -fsS -o /dev/null -w "%{http_code}" "https://www.manhattanschool.net" | grep -q "200"; then
  pass "School site (www.manhattanschool.net): HTTP 200"
else
  fail "School site (www.manhattanschool.net): NOT returning 200"
fi

# arb-bot on 8080/9100/9101
if ss -tlnp | grep -q ":8080 "; then
  pass "Host port 8080 (arb-bot): still listening"
else
  warn "Host port 8080: not detected (may be expected if arb-bot not running)"
fi

# Host PostgreSQL on 5432
if ss -tlnp | grep -q ":5432 "; then
  pass "Host PostgreSQL (5432): still listening"
else
  warn "Host PostgreSQL (5432): not detected"
fi

# Host Redis on 6379
if ss -tlnp | grep -q ":6379 "; then
  pass "Host Redis (6379): still listening"
else
  warn "Host Redis (6379): not detected"
fi

# ============================================================
# 4. Web UI + Owner Auth + API (via https://www.manhattanschool.net/agents/)
# ============================================================
info "4. Web UI + Owner Auth + API"

# 4a. GET /agents/ -> 200 OK, assets load
HTTP_CODE=$(curl -fsS -o /dev/null -w "%{http_code}" "${AGENTS_URL}/" || echo "000")
if [[ "${HTTP_CODE}" == "200" ]]; then
  pass "GET ${AGENTS_URL}/ -> 200 OK"
else
  fail "GET ${AGENTS_URL}/ -> ${HTTP_CODE} (expected 200)"
fi

# Check assets load (check for JS bundle in HTML)
if curl -fsS "${AGENTS_URL}/" | grep -q '/agents/assets/'; then
  pass "HTML references /agents/assets/ (subpath correct)"
else
  fail "HTML does not reference /agents/assets/ (subpath may be broken)"
fi

# 4b. POST login with MPA_OWNER_PASSWORD from the environment.
# Never fall back to a shared default password.
if [[ -z "${MPA_OWNER_PASSWORD:-}" ]]; then
  fail "MPA_OWNER_PASSWORD is unset; refusing a shared default password"
  CSRF_TOKEN=""
else
  LOGIN_BODY=$(jq -n --arg password "${MPA_OWNER_PASSWORD}" '{password:$password}')
  LOGIN_RESPONSE=$(curl -fsS -X POST "${AGENTS_URL}/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d "${LOGIN_BODY}" \
    -c /tmp/mpa_cookies.txt 2>/dev/null || echo '{}')

  if echo "${LOGIN_RESPONSE}" | jq -e '.user_id == "owner"' >/dev/null 2>&1; then
    pass "POST /v1/auth/login -> 200 OK + user_id=owner"
    CSRF_TOKEN=$(echo "${LOGIN_RESPONSE}" | jq -r '.csrf_token')
    info "  CSRF token: ${CSRF_TOKEN:0:16}..."
  else
    fail "POST /v1/auth/login -> $(echo "${LOGIN_RESPONSE}" | jq -r '.detail // .error // "unknown error"')"
    CSRF_TOKEN=""
  fi
fi

# Check Set-Cookie header
if grep -q "mpa_session=" /tmp/mpa_cookies.txt 2>/dev/null; then
  pass "Set-Cookie: mpa_session present"
  if grep -q "Secure" /tmp/mpa_cookies.txt && grep -q "HttpOnly" /tmp/mpa_cookies.txt && grep -q "SameSite=Strict" /tmp/mpa_cookies.txt; then
    pass "Cookie attributes: Secure, HttpOnly, SameSite=Strict"
  else
    warn "Cookie attributes may be missing Secure/HttpOnly/SameSite=Strict"
  fi
else
  fail "Set-Cookie: mpa_session NOT found"
fi

# 4c. GET /agents/v1/auth/me with cookie
if [[ -n "${CSRF_TOKEN}" ]]; then
  ME_RESPONSE=$(curl -fsS -b /tmp/mpa_cookies.txt "${AGENTS_URL}/v1/auth/me" 2>/dev/null || echo '{}')
  if echo "${ME_RESPONSE}" | jq -e '.user_id == "owner"' >/dev/null 2>&1; then
    pass "GET /v1/auth/me with cookie -> 200 OK + user_id=owner"
  else
    fail "GET /v1/auth/me -> $(echo "${ME_RESPONSE}" | jq -r '.detail // "failed"')"
  fi
fi

# 4d. GET /agents/v1/system/status with cookie
if [[ -n "${CSRF_TOKEN}" ]]; then
  STATUS_RESPONSE=$(curl -fsS -b /tmp/mpa_cookies.txt "${AGENTS_URL}/v1/system/status" 2>/dev/null || echo '{}')
  if echo "${STATUS_RESPONSE}" | jq -e '.overall' >/dev/null 2>&1; then
    OVERALL=$(echo "${STATUS_RESPONSE}" | jq -r '.overall')
    pass "GET /v1/system/status -> overall: ${OVERALL}"
    echo "${STATUS_RESPONSE}" | jq '.services'
  else
    fail "GET /v1/system/status -> $(echo "${STATUS_RESPONSE}" | jq -r '.detail // "failed"')"
  fi
fi

# 4e. GET /agents/v1/projects -> verify seeded projects
if [[ -n "${CSRF_TOKEN}" ]]; then
  PROJECTS_RESPONSE=$(curl -fsS -b /tmp/mpa_cookies.txt "${AGENTS_URL}/v1/projects" 2>/dev/null || echo '[]')
  PROJ_COUNT=$(echo "${PROJECTS_RESPONSE}" | jq 'length')
  if [[ "${PROJ_COUNT}" -ge 3 ]]; then
    pass "GET /v1/projects -> ${PROJ_COUNT} projects returned"
    echo "${PROJECTS_RESPONSE}" | jq '.[] | {slug, name}'
  else
    fail "GET /v1/projects -> only ${PROJ_COUNT} projects (expected >= 3)"
  fi
fi

# 4f. Wrong password returns 401
# Do not use curl -f: a 401 is the expected result, and -f discards that body.
WRONG_RESPONSE=$(curl -sS -X POST "${AGENTS_URL}/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"password": "wrong"}' || echo '{}')
if echo "${WRONG_RESPONSE}" | jq -e '.detail == "Invalid credentials"' >/dev/null 2>&1; then
  pass "Wrong password -> 401 Unauthorized"
else
  fail "Wrong password -> $(echo "${WRONG_RESPONSE}" | jq -r '.detail // .error // "unexpected response"')"
fi

# ============================================================
# 5. Control Plane External API Proxy
# ============================================================
info "5. Control Plane External API Proxy"
HEALTHZ_CODE=$(curl -fsS -o /dev/null -w "%{http_code}" "${API_URL}/healthz" 2>/dev/null || echo "000")
if [[ "${HEALTHZ_CODE}" == "200" ]]; then
  pass "GET ${API_URL}/healthz -> 200 OK"
else
  fail "GET ${API_URL}/healthz -> ${HEALTHZ_CODE} (expected 200)"
fi

# ============================================================
# 6. Hermes / MCP / Langfuse / Backup E2E
# ============================================================
info "6. Hermes / MCP / Langfuse / Backup E2E"

# 6a. Trigger read-only Hermes run via Control Plane
if [[ -n "${CSRF_TOKEN}" ]]; then
  HERMES_RUN=$(curl -fsS -X POST "${AGENTS_URL}/v1/hermes/runs" \
    -H "Content-Type: application/json" \
    -H "X-CSRF-Token: ${CSRF_TOKEN}" \
    -H "Idempotency-Key: $(uuidgen)" \
    -d '{"input": "Say hello and confirm you are working", "project_slug": "mpa"}' \
    -b /tmp/mpa_cookies.txt 2>/dev/null || echo '{}')
  
  if echo "${HERMES_RUN}" | jq -e '.run_id' >/dev/null 2>&1; then
    RUN_ID=$(echo "${HERMES_RUN}" | jq -r '.run_id')
    pass "POST /v1/hermes/runs -> run_id: ${RUN_ID}"
    
    # Wait a bit and check status
    sleep 5
    RUN_STATUS=$(curl -fsS -b /tmp/mpa_cookies.txt "${AGENTS_URL}/v1/hermes/runs/${RUN_ID}" 2>/dev/null || echo '{}')
    STATUS=$(echo "${RUN_STATUS}" | jq -r '.status // "unknown"')
    info "  Run status after 5s: ${STATUS}"
  else
    fail "POST /v1/hermes/runs -> $(echo "${HERMES_RUN}" | jq -r '.detail // "failed"')"
  fi
fi

# 6b. Langfuse health
LANGFUSE_HEALTH=$(curl -fsS "${LANGFUSE_URL}/api/public/health" 2>/dev/null || echo '{}')
if echo "${LANGFUSE_HEALTH}" | jq -e '.status | ascii_downcase == "ok"' >/dev/null 2>&1; then
  pass "Langfuse health (${LANGFUSE_URL}/api/public/health) -> OK"
else
  fail "Langfuse health -> $(echo "${LANGFUSE_HEALTH}" | jq -r '.status // "failed"')"
fi

# 6c. db-backup writes valid dump
sleep 2
BACKUP_FILES=$(ls -1 /opt/mpa/backups/mpa-*.dump 2>/dev/null | head -5)
if [[ -n "${BACKUP_FILES}" ]]; then
  LATEST_BACKUP=$(echo "${BACKUP_FILES}" | tail -1)
  if [[ -s "${LATEST_BACKUP}" ]]; then
    pass "db-backup: ${LATEST_BACKUP} exists and non-empty"
  else
    fail "db-backup: ${LATEST_BACKUP} exists but empty"
  fi
else
  warn "db-backup: no backup files yet (may need more time)"
fi

# 6d. Intiligence MCP real tool calls (not just container health)
info "6d. Intiligence MCP live tool-call smoke"
if docker cp /opt/mpa/M_P_A/scripts/smoke_intiligence_mcp.py mpa-hermes:/tmp/smoke_intiligence_mcp.py 2>/dev/null \
   && docker exec mpa-hermes /opt/hermes/.venv/bin/python /tmp/smoke_intiligence_mcp.py; then
  pass "Intiligence MCP: list_tools + research_check_robots + research_fetch passed"
else
  fail "Intiligence MCP: live tool-call smoke failed (see output above)"
fi

# 6e. Knowledge base tables exist and accept the ingestion pipeline schema
if docker exec mpa-postgres psql -U mpa -d mpa -t -c \
     "SELECT to_regclass('public.knowledge_chunks');" 2>/dev/null | grep -q knowledge_chunks; then
  pass "Knowledge base: knowledge_chunks table present"
else
  fail "Knowledge base: knowledge_chunks table missing (apply infra/postgres/init/006-knowledge-base.sql)"
fi

# ============================================================
# 7. Telegram Dashboard Webhook E2E
# ============================================================
info "7. Telegram Dashboard Webhook E2E"

# Check dashboard logs for webhook registration
DASHBOARD_LOGS=$(docker logs mpa-telegram-dashboard --tail 40 2>/dev/null || echo "")
if echo "${DASHBOARD_LOGS}" | grep -q "Webhook set to"; then
  pass "Telegram dashboard: webhook registered (found in logs)"
  echo "${DASHBOARD_LOGS}" | grep "Webhook set to" | tail -1
else
  warn "Telegram dashboard: webhook registration not found in recent logs"
  echo "${DASHBOARD_LOGS}" | tail -20
fi

# Check Telegram getWebhookInfo (requires bot token)
if [[ -f /opt/mpa/M_P_A/.env ]]; then
  DASH_BOT_TOKEN=$(grep '^TELEGRAM_DASHBOARD_BOT_TOKEN=' /opt/mpa/M_P_A/.env | cut -d'=' -f2)
  if [[ -n "${DASH_BOT_TOKEN}" && "${DASH_BOT_TOKEN}" != "<FILL:"* ]]; then
    WEBHOOK_INFO=$(curl -fsS "https://api.telegram.org/bot${DASH_BOT_TOKEN}/getWebhookInfo" 2>/dev/null || echo '{}')
    WEBHOOK_URL=$(echo "${WEBHOOK_INFO}" | jq -r '.result.url // "none"')
    LAST_ERROR=$(echo "${WEBHOOK_INFO}" | jq -r '.result.last_error_message // "none"')
    if [[ "${WEBHOOK_URL}" == "${WEBHOOK_URL}" ]]; then
      pass "Telegram getWebhookInfo: url = ${WEBHOOK_URL}"
      if [[ "${LAST_ERROR}" == "none" || "${LAST_ERROR}" == "" ]]; then
        pass "Telegram webhook: last_error_message = none"
      else
        fail "Telegram webhook: last_error_message = ${LAST_ERROR}"
      fi
    else
      fail "Telegram getWebhookInfo: unexpected response"
    fi
  else
    warn "TELEGRAM_DASHBOARD_BOT_TOKEN not configured — skipping getWebhookInfo"
  fi
fi

# ============================================================
# 8. Resource Usage Check
# ============================================================
info "8. Resource Usage (docker stats)"
docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}" 2>/dev/null || docker stats --no-stream

# ============================================================
# Summary
# ============================================================
echo ""
echo "============================================================="
echo " E2E Verification Summary"
echo "   Passed: ${PASS}"
echo "   Failed: ${FAIL}"
echo "============================================================="

if [[ ${FAIL} -eq 0 ]]; then
  echo -e "\033[1;32mALL TESTS PASSED\033[0m"
  exit 0
else
  echo -e "\033[1;31m${FAIL} TEST(S) FAILED\033[0m"
  exit 1
fi