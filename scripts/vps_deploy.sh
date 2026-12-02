#!/usr/bin/env bash
# M_P_A one-shot VPS deployment. Run ONCE on the VPS as a sudo-capable user:
#   cd /opt/mpa/M_P_A && sudo MPA_DEPLOY_USER=machsol bash scripts/vps_deploy.sh
#
# Safe for the shared school host: binds only 127.0.0.1 ports, never edits the
# existing school nginx server block, and gates every nginx change with nginx -t.
set -euo pipefail
# DISABLED for the existing shared host/domain. This legacy script creates a new
# mpa.* subdomain, adds firewall rules, changes nginx, and requests a certificate.
# Use the reviewed existing-domain /agents/ runbook instead.
echo "[mpa-deploy] DISABLED: this script is for a new subdomain and must not run on the existing host." >&2
exit 2

MPA_DOMAIN="${MPA_DOMAIN:-mpa.manhattanschool.net}"
REPO_DIR="${REPO_DIR:-/opt/mpa/M_P_A}"
SDK_DIR="${SDK_DIR:-/opt/mpa/openhands-sdk}"

log() { printf '\n\033[1;36m[mpa-deploy]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[mpa-deploy]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[mpa-deploy] FAILED:\033[0m %s\n' "$*" >&2; exit 1; }

[[ "$(id -u)" -eq 0 ]] || fail "run with sudo: sudo bash scripts/vps_deploy.sh"
echo "============================================================="
echo " M_P_A deployment to this server"
echo " Domain:      ${MPA_DOMAIN}"
echo " Repo:        ${REPO_DIR}"
echo " This will:   install docker, add ufw rules (22/80/443),"
echo "              add ONE nginx server block for ${MPA_DOMAIN},"
echo "              run certbot for that subdomain only, and start"
echo "              the M_P_A compose stack on loopback ports."
echo " The school site on 80/443 is never modified or stopped."
echo "============================================================="
read -r -p "Continue? [y/N] " CONFIRM
[[ "${CONFIRM}" == "y" || "${CONFIRM}" == "Y" ]] || fail "aborted by user"

log "Step 1/7 — server bootstrap (docker, ufw, fail2ban, dirs)"
export MPA_DEPLOY_USER="${MPA_DEPLOY_USER:-$(logname 2>/dev/null || echo '')}"
bash "$(dirname "$0")/vps_bootstrap.sh"

log "Step 2/7 — swap file (protects the host if MPA spikes)"
if ! swapon --show | grep -q .; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  log "4G swap created"
else
  log "swap already active"
fi

log "Step 3/7 — source code"
if [[ ! -d "${REPO_DIR}/.git" ]]; then
  mkdir -p "$(dirname "${REPO_DIR}")"
  git clone https://github.com/mohamedazooz/M_P_A.git "${REPO_DIR}" || \
    fail "clone failed — if the repo is private, run: git clone https://<your-github-token>@github.com/mohamedazooz/M_P_A.git ${REPO_DIR}"
fi
if [[ ! -d "${SDK_DIR}/.git" ]]; then
  git clone https://github.com/openhands/openhands-sdk.git "${SDK_DIR}" || \
    fail "openhands-sdk clone failed"
fi
cd "${REPO_DIR}"
git pull --ff-only 2>/dev/null || true

log "Step 4/7 — .env generation"
if [[ ! -f .env ]]; then
  cp infra/vps.env.template .env
  read -r -p "OPENROUTER_API_KEY (required, drives the LLM): " OR_KEY
  [[ -n "${OR_KEY}" ]] || fail "OPENROUTER_API_KEY is required"
  read -r -p "TELEGRAM_BOT_TOKEN (main agent bot; Enter to skip telegram): " TG_MAIN
  read -r -p "TELEGRAM_ALLOWED_USERS (your numeric id; Enter to skip): " TG_USERS
  read -r -p "TELEGRAM_HOME_CHANNEL (DM/group ID; blank uses your single user ID): " TG_HOME
  read -r -s -p "Owner password for the web UI (min 8 chars): " OWNER_PW; echo
  [[ ${#OWNER_PW} -ge 8 ]] || fail "owner password too short"

  gen_secret() { openssl rand -base64 48 | tr -d '\n' | tr '/+' '_-'; }
  PG_PW="$(gen_secret)"
  OWNER_HASH="$(python3 -m venv /tmp/mpa-env-gen && /tmp/mpa-env-gen/bin/pip -q install argon2-cffi && /tmp/mpa-env-gen/bin/python - <<PYEOF
from argon2 import PasswordHasher
print(PasswordHasher().hash("""${OWNER_PW}"""))
PYEOF
)"

  sed -i \
    -e "s|^MPA_POSTGRES_PASSWORD=.*|MPA_POSTGRES_PASSWORD=${PG_PW}|" \
    -e "s|^MPA_API_TOKEN=.*|MPA_API_TOKEN=$(gen_secret)|" \
    -e "s|^MPA_HERMES_MCP_TOKEN=.*|MPA_HERMES_MCP_TOKEN=$(gen_secret)|" \
    -e "s|^MPA_SESSION_SECRET=.*|MPA_SESSION_SECRET=$(gen_secret)|" \
    -e "s|^MPA_OWNER_PASSWORD_HASH=.*|MPA_OWNER_PASSWORD_HASH=${OWNER_HASH}|" \
    -e "s|^MPA_DATABASE_URL=.*|MPA_DATABASE_URL=postgresql+asyncpg://mpa:${PG_PW}@localhost:15432/mpa|" \
    -e "s|^MPA_DATABASE_URL_DOCKER=.*|MPA_DATABASE_URL_DOCKER=postgresql+asyncpg://mpa:${PG_PW}@postgres:5432/mpa|" \
    -e "s|^MPA_DBOS_SYSTEM_DATABASE_URL=.*|MPA_DBOS_SYSTEM_DATABASE_URL=postgresql://mpa:${PG_PW}@postgres:5432/mpa|" \
    -e "s|^OPENROUTER_API_KEY=.*|OPENROUTER_API_KEY=${OR_KEY}|" \
    -e "s|^OPENHANDS_AGENT_SERVER_KEY=.*|OPENHANDS_AGENT_SERVER_KEY=$(gen_secret)|" \
    -e "s|^OPENHANDS_SECRET_KEY=.*|OPENHANDS_SECRET_KEY=$(gen_secret)|" \
    -e "s|^HERMES_API_SERVER_KEY=.*|HERMES_API_SERVER_KEY=$(gen_secret)|" \
    -e "s|^TELEGRAM_BOT_TOKEN=.*|TELEGRAM_BOT_TOKEN=${TG_MAIN}|" \
    -e "s|^TELEGRAM_ALLOWED_USERS=.*|TELEGRAM_ALLOWED_USERS=${TG_USERS}|" \
    -e "s|^TELEGRAM_HOME_CHANNEL=.*|TELEGRAM_HOME_CHANNEL=${TG_HOME}|" \
    -e "s|^LANGFUSE_NEXTAUTH_SECRET=.*|LANGFUSE_NEXTAUTH_SECRET=$(gen_secret)|" \
    -e "s|^LANGFUSE_SALT_ENCRYPTION_KEY=.*|LANGFUSE_SALT_ENCRYPTION_KEY=$(openssl rand -hex 32)|" \
    -e "s|<MPA_POSTGRES_PASSWORD>|${PG_PW}|g" \
    .env
  chmod 600 .env
  log ".env generated with fresh secrets (owner hash verified via argon2)"
else
  log ".env already exists — keeping it"
fi

log "Step 5/7 — nginx server block for ${MPA_DOMAIN} + TLS"
if command -v nginx >/dev/null 2>&1; then
  if [[ -f /etc/nginx/sites-enabled/default ]] && ! grep -rq "mpa.manhattanschool" /etc/nginx/sites-enabled/ 2>/dev/null; then
    cp infra/nginx/mpa.manhattanschool.conf /etc/nginx/sites-available/mpa.conf
    ln -sf /etc/nginx/sites-available/mpa.conf /etc/nginx/sites-enabled/mpa.conf
  fi
  nginx -t || fail "nginx config test failed — fix manually, nothing was reloaded"
  systemctl reload nginx
  log "nginx reloaded for ${MPA_DOMAIN}"
  if dig +short "${MPA_DOMAIN}" @1.1.1.1 | grep -qE '^[0-9.]+$'; then
    command -v certbot >/dev/null 2>&1 || apt-get install -y certbot python3-certbot-nginx
    certbot --nginx -d "${MPA_DOMAIN}" --non-interactive --agree-tos -m "admin@manhattanschool.net" || \
      warn "certbot failed — check DNS propagation for ${MPA_DOMAIN}, rerun later: certbot --nginx -d ${MPA_DOMAIN}"
  else
    warn "DNS for ${MPA_DOMAIN} not resolving yet — add the A record, then run: certbot --nginx -d ${MPA_DOMAIN}"
  fi
else
  warn "nginx not found — install it or adjust the reverse proxy setup"
fi

log "Step 6/7 — start the stack (assistant + telegram + backups + observability; NO caddy)"
cd infra
PROFILES="--profile assistant --profile telegram --profile backups --profile observability"
if [[ -n "${TG_MAIN:-}" ]]; then
  docker compose -f compose.yaml ${PROFILES} up -d --build
else
  docker compose -f compose.yaml --profile assistant --profile backups --profile observability up -d --build
fi

log "Step 7/7 — verification"
sleep 8
docker compose -f compose.yaml ps
if curl -fsS http://127.0.0.1:18080/healthz >/dev/null 2>&1; then
  log "control plane: OK"
else
  warn "control plane not responding yet — check: docker logs mpa-control-plane --tail 50"
fi
if curl -fsSk "https://${MPA_DOMAIN}" -o /dev/null 2>&1; then
  log "web UI + TLS: OK"
elif curl -fsS http://127.0.0.1:18081 -o /dev/null 2>&1; then
  log "web UI (loopback): OK — TLS needs certbot to succeed after DNS"
fi

echo ""
echo "============================================================="
echo " M_P_A deployment finished"
echo " Web UI:   https://${MPA_DOMAIN}"
echo " Owner login password: the one you typed in step 4"
echo " Logs:     docker compose -f compose.yaml logs -f <service>"
echo " Telegram: one bot handles chat and receives outbound task notifications"
echo "============================================================="
