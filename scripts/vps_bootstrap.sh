#!/usr/bin/env bash
# M_P_A VPS bootstrap. Idempotent; safe to re-run.
# Designed for a SHARED host that already serves a website (nginx on 80/443):
# this script never binds 80/443 and never edits nginx configuration.
set -euo pipefail

if [[ "$(id -u)" -eq 0 ]]; then SUDO=""; else SUDO="sudo"; fi

log() { printf '\n[mPa-bootstrap] %s\n' "$*"; }

log "Detecting OS and existing services"
. /etc/os-release
echo "OS: ${PRETTY_NAME:-unknown}"
if command -v nginx >/dev/null 2>&1; then
  log "nginx detected: $(nginx -v 2>&1) — M_P_A will proxy behind it; its config is NOT touched"
fi
for port in 80 443; do
  if ss -tlnp 2>/dev/null | grep -q ":${port} "; then
    log "port ${port} is already in use (expected on the shared school host)"
  fi
done

log "Installing Docker Engine + Compose plugin if missing"
if ! command -v docker >/dev/null 2>&1; then
  $SUDO apt-get update
  $SUDO apt-get install -y ca-certificates curl gnupg
  $SUDO install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | $SUDO gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    | $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
  $SUDO apt-get update
  $SUDO apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
else
  log "docker already present: $(docker --version)"
fi
docker compose version

if [[ -n "${MPA_DEPLOY_USER:-}" ]] && id "$MPA_DEPLOY_USER" >/dev/null 2>&1; then
  $SUDO usermod -aG docker "$MPA_DEPLOY_USER"
  log "added $MPA_DEPLOY_USER to the docker group (re-login required)"
fi

log "Firewall (ufw): never lock out SSH; only add rules if missing"
if ! command -v ufw >/dev/null 2>&1; then
  $SUDO apt-get install -y ufw
fi
$SUDO ufw allow OpenSSH >/dev/null 2>&1 || true
$SUDO ufw allow 80/tcp >/dev/null 2>&1 || true
$SUDO ufw allow 443/tcp >/dev/null 2>&1 || true
UFW_STATUS="$($SUDO ufw status)"
if grep -q "Status: inactive" <<<"$UFW_STATUS"; then
  log "ufw is inactive; enabling with SSH/HTTP/HTTPS allowed"
  $SUDO ufw --force enable
else
  log "ufw already active; rules ensured"
fi

log "fail2ban (sshd jail) + unattended security upgrades"
if ! command -v fail2ban-server >/dev/null 2>&1; then
  $SUDO apt-get install -y fail2ban || log "fail2ban install failed (continuing)"
fi
$SUDO systemctl enable --now fail2ban 2>/dev/null || true
$SUDO apt-get install -y unattended-upgrades >/dev/null 2>&1 || true
$SUDO dpkg-reconfigure -f noninteractive unattended-upgrades >/dev/null 2>&1 || true

log "Creating M_P_A data directories"
MPA_ROOT="${MPA_ROOT:-/opt/mpa}"
$SUDO mkdir -p "$MPA_ROOT"/{projects,artifacts,backups}
$SUDO chown -R "${SUDO_USER:-$USER}":"${SUDO_USER:-$USER}" "$MPA_ROOT" 2>/dev/null || true

log "Docker maintenance cron (weekly prune)"
CRON_FILE=/etc/cron.d/mpa-docker-prune
if [[ ! -f "$CRON_FILE" ]]; then
  echo '17 4 * * 1 root docker system prune -f --filter "until=168h"' | $SUDO tee "$CRON_FILE" >/dev/null
  $SUDO chmod 644 "$CRON_FILE"
fi

log "Bootstrap complete. Next: clone the repo + openhands-sdk, create .env, set up nginx, compose up."
