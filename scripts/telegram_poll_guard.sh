#!/usr/bin/env bash
# Single-poller guard for the M_P_A Telegram bot. Run on the VPS:
#   bash scripts/telegram_poll_guard.sh
# Read-only. Telegram long polling allows ONE getUpdates consumer per bot
# token; a second gateway/host/local run causes HTTP 409 polling conflicts.
# Exit 1 when a duplicate poller or an active conflict is detected.
set -u

HERMES="${HERMES_CONTAINER:-mpa-hermes}"
FAIL=0
pass() { printf '[PASS] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; }
fail() { printf '[FAIL] %s\n' "$*"; FAIL=1; }

echo "== 1. container state ($HERMES) =="
if ! docker inspect "$HERMES" >/dev/null 2>&1; then
  fail "$HERMES container not found"
  exit 1
fi
STATUS=$(docker inspect "$HERMES" --format '{{.State.Status}}')
STARTED=$(docker inspect "$HERMES" --format '{{.State.StartedAt}}')
echo "   status=$STATUS started=$STARTED"
[ "$STATUS" = "running" ] || fail "$HERMES is not running (state=$STATUS)"

echo "== 2. gateway processes inside $HERMES (must be exactly 1) =="
GWCOUNT=$(docker exec "$HERMES" sh -c 'ps aux 2>/dev/null || ps -ef' 2>/dev/null | grep -c '[g]ateway run' || true)
GWCOUNT=${GWCOUNT:-0}
if [ "$GWCOUNT" -eq 1 ]; then
  pass "exactly 1 gateway process inside $HERMES"
else
  fail "found $GWCOUNT gateway process(es) inside $HERMES (expected 1)"
fi

echo "== 3. host-mode gateway processes (must be 0) =="
HOSTGW=0
if command -v pgrep >/dev/null 2>&1; then
  for p in $(pgrep -f 'gateway run' || true); do
    [ "$p" = "$$" ] && continue
    # Skip processes that belong to a container (seen in host ps via cgroup).
    if grep -qE 'docker|kubepods|containerd' "/proc/$p/cgroup" 2>/dev/null; then
      continue
    fi
    HOSTGW=$((HOSTGW + 1))
    echo "   host pid=$p: $(tr '\0' ' ' <"/proc/$p/cmdline" 2>/dev/null)"
  done
fi
if [ "$HOSTGW" -eq 0 ]; then
  pass "no host-mode gateway process"
else
  fail "$HOSTGW host-mode gateway process(es): a host hermes run polls the same token and causes 409 conflicts"
fi

echo "== 4. TELEGRAM_BOT_TOKEN fingerprints (sha256[:12], token itself never printed) =="
for c in $(docker ps --format '{{.Names}}'); do
  r=$(docker exec "$c" sh -c 'if [ -n "$TELEGRAM_BOT_TOKEN" ]; then printf %s "$TELEGRAM_BOT_TOKEN" | sha256sum | cut -c1-12; else echo none; fi' 2>/dev/null || echo exec-failed)
  case "$r" in
    none|exec-failed) ;;
    *) echo "   $c -> $r" ;;
  esac
done
echo "   Expected: mpa-hermes + mpa-telegram-notifier + mpa-control-plane share the"
echo "   production fingerprint (only mpa-hermes polls; the others are send-only)."
echo "   Any gateway running ANYWHERE ELSE with the mpa-hermes fingerprint is the"
echo "   competing poller behind a 409 conflict - stop it."

echo "== 5. polling conflicts since container start =="
LOGS=$(docker logs "$HERMES" --since "$STARTED" 2>&1 || true)
LAST_CONN=$(printf '%s\n' "$LOGS" | grep -n 'Connected to Telegram' | tail -1 | cut -d: -f1)
LAST_CONF=$(printf '%s\n' "$LOGS" | grep -nE 'polling conflict|terminated by other getUpdates|in use elsewhere' | tail -1 | cut -d: -f1)
if [ -z "${LAST_CONN:-}" ]; then
  if [ -n "${LAST_CONF:-}" ]; then
    fail "never connected since start and conflicts present - competing poller likely active"
  else
    warn "no 'Connected to Telegram' since start yet (gateway boot can take several minutes)"
  fi
elif [ -n "${LAST_CONF:-}" ] && [ "$LAST_CONF" -gt "$LAST_CONN" ]; then
  fail "polling conflict AFTER last successful connect - another poller is active now"
  printf '%s\n' "$LOGS" | grep -E 'polling conflict|terminated by other|in use elsewhere' | tail -3
else
  pass "connected with no polling conflict after the last connect"
fi

echo "== summary =="
if [ "$FAIL" -eq 0 ]; then
  echo "GUARD PASS: single Telegram poller, no active conflict."
else
  echo "GUARD FAIL: duplicate poller or active conflict - follow the polling conflict runbook in docs/TELEGRAM-SETUP.md."
fi
exit "$FAIL"
