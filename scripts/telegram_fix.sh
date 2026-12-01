#!/usr/bin/env bash
# Telegram Bot Diagnostic & Fix Script
# Run on VPS: sudo bash scripts/telegram_fix.sh

set -euo pipefail

REPO_DIR="/opt/mpa/M_P_A"
ENV_FILE="${REPO_DIR}/.env"

log() { printf '\n\033[1;36m[telegram-fix]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[FAIL]\033[0m %s\n' "$*" >&2; }

echo "============================================================="
echo " Telegram Bot Diagnostic"
echo "============================================================="

# 1. Check .env exists
if [[ ! -f "${ENV_FILE}" ]]; then
    fail "No .env file at ${ENV_FILE}"
    exit 1
fi
log "Found .env"

# 2. Check required Telegram variables
source "${ENV_FILE}"

echo ""
echo "--- Telegram Configuration ---"
echo "TELEGRAM_BOT_TOKEN:              ${TELEGRAM_BOT_TOKEN:-(NOT SET)}"
echo "TELEGRAM_DASHBOARD_BOT_TOKEN:    ${TELEGRAM_DASHBOARD_BOT_TOKEN:-(NOT SET)}"
echo "TELEGRAM_ALLOWED_USERS:          ${TELEGRAM_ALLOWED_USERS:-(NOT SET)}"
echo "MPA_TELEGRAM_WEBHOOK_BASE_URL:   ${MPA_TELEGRAM_WEBHOOK_BASE_URL:-(NOT SET)}"
echo "MPA_TELEGRAM_WEBHOOK_SECRET:     ${MPA_TELEGRAM_WEBHOOK_SECRET:-(NOT SET)}"
echo "MPA_WEB_UI_URL:                  ${MPA_WEB_UI_URL:-(NOT SET)}"

# 3. Validate critical vars
ERRORS=0
if [[ -z "${TELEGRAM_DASHBOARD_BOT_TOKEN}" || "${TELEGRAM_DASHBOARD_BOT_TOKEN}" == "<FILL:"* ]]; then
    fail "TELEGRAM_DASHBOARD_BOT_TOKEN is not set (required for dashboard bot)"
    ERRORS=$((ERRORS+1))
fi

if [[ -z "${TELEGRAM_ALLOWED_USERS}" || "${TELEGRAM_ALLOWED_USERS}" == "<FILL:"* ]]; then
    fail "TELEGRAM_ALLOWED_USERS is not set (deny-by-default blocks everyone)"
    ERRORS=$((ERRORS+1))
fi

if [[ -z "${MPA_TELEGRAM_WEBHOOK_BASE_URL}" ]]; then
    fail "MPA_TELEGRAM_WEBHOOK_BASE_URL is not set"
    ERRORS=$((ERRORS+1))
fi

if [[ -z "${MPA_TELEGRAM_WEBHOOK_SECRET}" || "${MPA_TELEGRAM_WEBHOOK_SECRET}" == "<FILL:"* ]]; then
    fail "MPA_TELEGRAM_WEBHOOK_SECRET is not set"
    ERRORS=$((ERRORS+1))
fi

if [[ ${ERRORS} -gt 0 ]]; then
    echo ""
    echo "============================================================="
    echo " CONFIGURATION ERRORS FOUND - Fix .env first"
    echo "============================================================="
    echo ""
    echo "Edit ${ENV_FILE} and set:"
    echo "  TELEGRAM_DASHBOARD_BOT_TOKEN=<your dashboard bot token from @BotFather>"
    echo "  TELEGRAM_ALLOWED_USERS=<your numeric Telegram user ID>"
    echo "  MPA_TELEGRAM_WEBHOOK_SECRET=<run: openssl rand -hex 32>"
    echo ""
    echo "Then restart:"
    echo "  cd /opt/mpa/M_P_A/infra"
    echo "  docker compose -f compose.yaml -f compose.hardened.yaml \\"
    echo "    --profile telegram up -d --build"
    exit 1
fi

log "All required variables are set ✓"

# 4. Check container status
echo ""
echo "--- Container Status ---"
docker ps --filter "name=mpa-telegram-dashboard" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

# 5. Check recent logs
echo ""
echo "--- Recent Dashboard Logs ---"
docker logs mpa-telegram-dashboard --tail 50 2>/dev/null || echo "Container not found"

# 6. Test webhook registration with Telegram API
echo ""
echo "--- Telegram Webhook Info ---"
WEBHOOK_INFO=$(curl -fsS "https://api.telegram.org/bot${TELEGRAM_DASHBOARD_BOT_TOKEN}/getWebhookInfo" 2>/dev/null || echo '{}')
echo "${WEBHOOK_INFO}" | jq . 2>/dev/null || echo "${WEBHOOK_INFO}"

WEBHOOK_URL=$(echo "${WEBHOOK_INFO}" | jq -r '.result.url // "none"')
LAST_ERROR=$(echo "${WEBHOOK_INFO}" | jq -r '.result.last_error_message // "none"')
PENDING_COUNT=$(echo "${WEBHOOK_INFO}" | jq -r '.result.pending_update_count // 0')

echo ""
echo "Webhook URL: ${WEBHOOK_URL}"
echo "Last Error:  ${LAST_ERROR}"
echo "Pending:     ${PENDING_COUNT}"

EXPECTED_WEBHOOK="${MPA_TELEGRAM_WEBHOOK_BASE_URL}/telegram/webhook"
if [[ "${WEBHOOK_URL}" != "${EXPECTED_WEBHOOK}" ]]; then
    fail "Webhook URL mismatch!"
    echo "  Expected: ${EXPECTED_WEBHOOK}"
    echo "  Actual:   ${WEBHOOK_URL}"
    echo ""
    echo "Re-registering webhook..."
    curl -fsS -X POST "https://api.telegram.org/bot${TELEGRAM_DASHBOARD_BOT_TOKEN}/setWebhook" \
      -d "url=${EXPECTED_WEBHOOK}" \
      -d "secret_token=${MPA_TELEGRAM_WEBHOOK_SECRET}" \
      -d 'allowed_updates=["message","callback_query"]' | jq .
else
    log "Webhook URL matches expected ✓"
fi

if [[ "${LAST_ERROR}" != "none" && "${LAST_ERROR}" != "" ]]; then
    fail "Telegram reports webhook error: ${LAST_ERROR}"
    echo ""
    echo "Common causes:"
    echo "  - nginx not proxying /agent_api/telegram/webhook correctly"
    echo "  - SSL certificate issue (must be valid HTTPS)"
    echo "  - MPA_TELEGRAM_WEBHOOK_SECRET mismatch"
    echo "  - Container not healthy"
fi

# 7. Test nginx proxy
echo ""
echo "--- Testing nginx proxy to dashboard ---"
curl -fsS -o /dev/null -w "HTTP %{http_code}\n" \
  -H "X-Telegram-Bot-Api-Secret-Token: ${MPA_TELEGRAM_WEBHOOK_SECRET}" \
  -X POST "https://www.manhattanschool.net/agent_api/telegram/webhook" \
  -d '{"update_id":999999,"message":{"message_id":1,"from":{"id":123,"is_bot":false,"first_name":"Test"},"chat":{"id":123,"type":"private"},"date":1234567890,"text":"/status"}}' \
  2>/dev/null || echo "curl failed (may be expected if not your IP)"

# 8. Test local dashboard endpoint
echo ""
echo "--- Testing local dashboard (127.0.0.1:18090) ---"
curl -fsS -o /dev/null -w "HTTP %{http_code}\n" \
  -H "X-Telegram-Bot-Api-Secret-Token: ${MPA_TELEGRAM_WEBHOOK_SECRET}" \
  -X POST "http://127.0.0.1:18090/telegram/webhook" \
  -d '{"update_id":999999,"message":{"message_id":1,"from":{"id":123,"is_bot":false,"first_name":"Test"},"chat":{"id":123,"type":"private"},"date":1234567890,"text":"/status"}}' \
  2>/dev/null || echo "Local test failed"

echo ""
echo "============================================================="
echo " Diagnostic complete"
echo "============================================================="