#!/usr/bin/env bash
# Telegram Bot Diagnostic — current architecture (long polling, no webhook).
# Run on the VPS: bash scripts/telegram_fix.sh
#
# Hermes is the ONLY inbound consumer (long polling) for TELEGRAM_BOT_TOKEN.
# mpa-telegram-notifier shares the token for OUTBOUND messages only and must
# never call getUpdates/setWebhook. NEVER call setWebhook on this bot: it
# disables long polling. See docs/TELEGRAM-SETUP.md (polling conflict runbook).
# This script is read-only and never prints token values.
set -u

REPO_DIR="/opt/mpa/M_P_A"
ENV_FILE="${REPO_DIR}/.env"
FAIL=0

log() { printf '\n[telegram-fix] %s\n' "$*"; }
fail() { printf '[FAIL] %s\n' "$*" >&2; FAIL=1; }
pass() { printf '[PASS] %s\n' "$*"; }

echo "============================================================="
echo " Telegram Bot Diagnostic (long polling, single consumer)"
echo "============================================================="

# 1. Required keys present in .env (values never printed)
if [[ ! -f "${ENV_FILE}" ]]; then
  fail "No .env file at ${ENV_FILE}"
  exit 1
fi
for k in TELEGRAM_BOT_TOKEN TELEGRAM_ALLOWED_USERS TELEGRAM_HOME_CHANNEL; do
  if grep -qE "^${k}=.+" "${ENV_FILE}"; then
    pass "${k} is set"
  else
    fail "${k} is missing or empty in ${ENV_FILE}"
  fi
done

# 2. Single-poller guard (container state, gateway count, fingerprints, 409s)
log "Single-poller guard"
if [[ -f "${REPO_DIR}/scripts/telegram_poll_guard.sh" ]]; then
  bash "${REPO_DIR}/scripts/telegram_poll_guard.sh" || FAIL=1
else
  fail "telegram_poll_guard.sh not found next to this script"
fi

# 3. Container status + recent logs
log "Container status"
docker ps --filter "name=mpa-hermes" --filter "name=mpa-telegram-notifier" \
  --format 'table {{.Names}}\t{{.Status}}'
echo "--- mpa-telegram-notifier logs (tail) ---"
docker logs mpa-telegram-notifier --tail 15 2>/dev/null || echo "container not found"

# 4. Telegram API checks via the hermes container env (token never printed).
# getWebhookInfo must return an EMPTY url for long polling; a set webhook
# means something registered one and polling will conflict — clear it only
# with owner approval (deleteWebhook), never blindly.
log "Telegram API (getMe / getWebhookInfo)"
docker exec mpa-hermes python3 -c '
import os, sys, json, urllib.request
t = os.environ.get("TELEGRAM_BOT_TOKEN", "")
fails = 0
def api(m):
    with urllib.request.urlopen("https://api.telegram.org/bot" + t + "/" + m, timeout=20) as r:
        return json.load(r)
try:
    me = (api("getMe").get("result") or {})
    print("[PASS] getMe username=" + str(me.get("username")) + " id=" + str(me.get("id")))
except Exception as e:
    fails += 1
    print("[FAIL] getMe: " + str(e) + " (token rejected or revoked? rotate via @BotFather, update VPS .env only)")
try:
    wh = (api("getWebhookInfo").get("result") or {})
    url = wh.get("url") or ""
    if url:
        fails += 1
        print("[FAIL] webhook IS SET (" + url + ") - long polling conflicts with webhooks; remove it (deleteWebhook) only with owner approval")
    else:
        print("[PASS] getWebhookInfo url is empty (long polling mode, as designed)")
    print("       pending_update_count=" + str(wh.get("pending_update_count")))
except Exception as e:
    fails += 1
    print("[FAIL] getWebhookInfo: " + str(e))
sys.exit(1 if fails else 0)
' || FAIL=1

echo ""
if [[ ${FAIL} -eq 0 ]]; then
  echo "DIAGNOSTIC PASS — see docs/TELEGRAM-SETUP.md if the bot still does not reply."
else
  echo "DIAGNOSTIC FAIL — follow the polling conflict runbook in docs/TELEGRAM-SETUP.md"
  exit 1
fi
