#!/usr/bin/env bash
# M_P_A Full VPS Deployment — 102.206.132.212 (vps-machsol)
# Deploys the complete M_P_A Ecosystem with subpath routing under https://www.manhattanschool.net/agents/
# Owner password: MPA_OWNER_PASSWORD if set, otherwise a generated secret
# written to /opt/mpa/secrets/owner-password (mode 600). Never printed.
# Runs all 5 profiles: assistant, telegram, backups, observability, evidence
# Uses docker-socket-proxy for hardened OpenHands socket access
# Safe for shared host: binds only 127.0.0.1 ports, reuses existing nginx + SSL cert

set -euo pipefail
# DISABLED: this legacy experimental script hard-codes credentials and performs
# broad changes to the existing server/nginx setup. Do not run on the shared host.
echo "[mpa-deploy] DISABLED: use the reviewed existing-server runbook; this script is unsafe." >&2
exit 2

MPA_DOMAIN="www.manhattanschool.net"
REPO_DIR="/opt/mpa/M_P_A"
SDK_DIR="/opt/mpa/openhands-sdk"
INTELIGENCE_DIR="/opt/mpa/intiligence-mcp"

log() { printf '\n\033[1;36m[mpa-deploy]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[mpa-deploy]\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m[mpa-deploy] FAILED:\033[0m %s\n' "$*" >&2; exit 1; }

[[ "$(id -u)" -eq 0 ]] || fail "Run with sudo: sudo bash scripts/vps_deploy_full.sh"

echo "============================================================="
echo " M_P_A Full Deployment to vps-machsol (102.206.132.212)"
echo " Domain:      ${MPA_DOMAIN}"
echo " Web UI:      https://${MPA_DOMAIN}/agents/"
echo " Repo:        ${REPO_DIR}"
echo " Profiles:    assistant, telegram, backups, observability, evidence"
echo " Hardening:   docker-socket-proxy for OpenHands"
echo " Owner pass:  MPA_OWNER_PASSWORD or /opt/mpa/secrets/owner-password (not printed)"
echo "============================================================="
read -r -p "Continue? [y/N] " CONFIRM
[[ "${CONFIRM}" == "y" || "${CONFIRM}" == "Y" ]] || fail "Aborted by user"

# ============================================================
# Step 1/9 — Server bootstrap (Docker, UFW, dirs, swap)
# ============================================================
log "Step 1/9 — Server bootstrap (docker, ufw, fail2ban, dirs, swap)"
export MPA_DEPLOY_USER="${MPA_DEPLOY_USER:-machsol}"
bash "$(dirname "$0")/vps_bootstrap.sh"

# Ensure 4G swap (protects host if MPA spikes)
if ! swapon --show | grep -q .; then
  log "Creating 4G swap file..."
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
  log "4G swap created"
else
  log "Swap already active"
fi

# ============================================================
# Step 2/9 — Sync source code to /opt/mpa
# ============================================================
log "Step 2/9 — Syncing source code to /opt/mpa"
mkdir -p "$(dirname "${REPO_DIR}")"

# Platform repo
if [[ ! -d "${REPO_DIR}/.git" ]]; then
  git clone https://github.com/mohamedazooz/M_P_A.git "${REPO_DIR}" || \
    fail "Clone failed — if private: git clone https://<token>@github.com/mohamedazooz/M_P_A.git ${REPO_DIR}"
fi
cd "${REPO_DIR}"
git pull --ff-only 2>/dev/null || true

# OpenHands SDK (build context for openhands service)
if [[ ! -d "${SDK_DIR}/.git" ]]; then
  git clone https://github.com/openhands/openhands-sdk.git "${SDK_DIR}" || \
    fail "openhands-sdk clone failed"
fi
cd "${SDK_DIR}"
git pull --ff-only 2>/dev/null || true

# intiligence-mcp (for evidence profile)
if [[ ! -d "${INTELIGENCE_DIR}/.git" ]]; then
  git clone https://github.com/mohamedazooz/intiligence-mcp.git "${INTELIGENCE_DIR}" || \
    fail "intiligence-mcp clone failed; Hermes depends on this service"
fi
cd "${INTELIGENCE_DIR}"
git pull --ff-only 2>/dev/null || true

cd "${REPO_DIR}"

# ============================================================
# Step 3/9 — Generate hardened .env
# Owner password is MPA_OWNER_PASSWORD or a new openssl secret.
# The plaintext is never printed and is never a shared default.
# ============================================================
log "Step 3/9 — Generating hardened .env (owner password from env or generated secret)"
ENV_FILE="${REPO_DIR}/.env"

# Generate fresh secrets
gen_secret() { openssl rand -base64 48 | tr -d '\n' | tr '/+' '_-'; }
gen_hex32() { openssl rand -hex 32; }

if [[ -n "${MPA_OWNER_PASSWORD:-}" ]]; then
  OWNER_PW="${MPA_OWNER_PASSWORD}"
else
  OWNER_PW="$(gen_secret)"
  install -d -m 700 /opt/mpa/secrets
  (
    umask 077
    printf '%s\n' "${OWNER_PW}" > /opt/mpa/secrets/owner-password
  )
  chmod 600 /opt/mpa/secrets/owner-password
  log "Owner password written to /opt/mpa/secrets/owner-password (not printed)"
fi

# Argon2id hash. The password is passed only through the child environment.
OWNER_HASH=$(MPA_OWNER_PASSWORD_FOR_HASH="${OWNER_PW}" python3 - <<'PYEOF'
import os
from argon2 import PasswordHasher
print(PasswordHasher().hash(os.environ["MPA_OWNER_PASSWORD_FOR_HASH"]))
PYEOF
)
unset OWNER_PW

PG_PW=$(gen_secret)
API_TOKEN=$(gen_secret)
HERMES_MCP_TOKEN=$(gen_secret)
SESSION_SECRET=$(gen_secret)
OPENHANDS_SERVER_KEY=$(gen_secret)
OPENHANDS_SECRET_KEY=$(gen_secret)
HERMES_API_KEY=$(gen_secret)
LANGFUSE_NEXTAUTH_SECRET=$(gen_secret)
LANGFUSE_SALT_KEY=$(gen_hex32)

cat > "${ENV_FILE}" <<EOF
# M_P_A VPS .env — Generated $(date -u +"%Y-%m-%dT%H:%M:%SZ")
# DO NOT EDIT MANUALLY — Re-run deployment script to regenerate

# --- Core secrets (freshly generated on VPS) ---
MPA_POSTGRES_PASSWORD=${PG_PW}
MPA_API_TOKEN=${API_TOKEN}
MPA_HERMES_MCP_TOKEN=${HERMES_MCP_TOKEN}
MPA_SESSION_SECRET=${SESSION_SECRET}
MPA_OWNER_PASSWORD_HASH='${OWNER_HASH}'

# --- Databases (loopback on host; service name inside compose) ---
MPA_DATABASE_URL=postgresql+asyncpg://mpa:${PG_PW}@localhost:15432/mpa
MPA_DATABASE_URL_DOCKER=postgresql+asyncpg://mpa:${PG_PW}@postgres:5432/mpa
MPA_DBOS_SYSTEM_DATABASE_URL=postgresql://mpa:${PG_PW}@postgres:5432/mpa
MPA_DBOS_SYSTEM_SCHEMA=dbos
MPA_DBOS_APPLICATION_VERSION=0.3.0

# --- Storage (Linux host paths) ---
MPA_PROJECTS_ROOT=/workspace/projects
MPA_ARTIFACTS_ROOT=/workspace/artifacts
MPA_PROJECTS_HOST_ROOT=/opt/mpa/projects
MPA_ARTIFACTS_HOST_ROOT=/opt/mpa/artifacts
MPA_BACKUPS_HOST_ROOT=/opt/mpa/backups
MPA_BACKUP_RETENTION_DAYS=14

# --- Control plane ---
MPA_ENVIRONMENT=production
MPA_REALTIME_CLIENT_SECRET_TTL_SECONDS=600
MPA_WORKER_CONCURRENCY=1

# --- Distinctive non-colliding loopback ports ---
MPA_POSTGRES_HOST_PORT=15432
MPA_CONTROL_PLANE_HOST_PORT=18080
MPA_WEB_HOST_PORT=18081
MPA_LANGFUSE_HOST_PORT=13080

# --- Subpath routing for Web UI ---
MPA_WEB_BASE_PATH=/agents/
MPA_WEB_UI_URL=https://www.manhattanschool.net/agents/

# --- Telegram webhook via school nginx ---

# --- LLM providers (FILL THESE FROM YOUR KEYS) ---
OPENROUTER_API_KEY=<FILL: your OpenRouter key>
OPENROUTER_API_KEY_FREE=<FILL: free tier key or same as above>
OPENROUTER_API_KEY_PAID=<FILL: paid tier key or same as above>
GEMINI_API_KEY_1=
GEMINI_API_KEY_2=
GROQ_API_KEY=
MISTRAL_API_KEY=
NVIDIA_API_KEY=
HF_TOKEN=
EXA_API_KEY=<FILL: for Exa search MCP>
FIRECRAWL_API_KEY=<FILL: for Firecrawl MCP>
N8N_MCP_URL=
N8N_MCP_API_KEY=
VERCEL_API_TOKEN=
GITHUB_APP_ID=
GITHUB_APP_CLIENT_ID=
GITHUB_APP_INSTALLATION_ID=
GITHUB_APP_PRIVATE_KEY=
MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH=/opt/mpa/secrets/github-app-private-key.pem

# --- OpenHands ---
OPENHANDS_AGENT_SERVER_KEY=${OPENHANDS_SERVER_KEY}
OPENHANDS_SECRET_KEY=${OPENHANDS_SECRET_KEY}
OPENHANDS_LLM_MODEL=openrouter/particle-ai/particle-1:free
OPENHANDS_LLM_API_KEY=
OPENHANDS_LLM_BASE_URL=
OPENHANDS_CONTAINER_MEMORY=768m
OPENHANDS_CONTAINER_CPUS=0.5
OPENHANDS_CONTAINER_PIDS_LIMIT=256

# --- Hermes ---
HERMES_API_SERVER_KEY=${HERMES_API_KEY}

# --- Langfuse (local instance) ---
LANGFUSE_NEXTAUTH_SECRET=${LANGFUSE_NEXTAUTH_SECRET}
LANGFUSE_SALT_ENCRYPTION_KEY=${LANGFUSE_SALT_KEY}
LANGFUSE_HOST=http://langfuse:3000
LANGFUSE_BASE_URL=http://langfuse:3000
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
HERMES_LANGFUSE_CAPTURE=metadata

# --- Telegram: one bot token; Hermes is the only inbound receiver ---
TELEGRAM_BOT_TOKEN=<FILL: existing Telegram bot token>
TELEGRAM_ALLOWED_USERS=<FILL: your numeric Telegram user ID>
TELEGRAM_HOME_CHANNEL=<FILL: numeric DM/group ID; private DM may use your user ID>
MPA_TELEGRAM_DASHBOARD_REFRESH_SECONDS=30
# --- Test gate ---
MPA_TEST_COMMAND=
MPA_TEST_TIMEOUT_SECONDS=900

# --- Optional evidence profile ---
INTILIGENCE_MCP_URL=http://intiligence-mcp:8000/mcp
DOCKER_MCP_GATEWAY_URL=
EOF

chmod 600 "${ENV_FILE}"
log ".env generated with fresh secrets and an Argon2id owner password hash"

# ============================================================
# Step 4/9 — Validate .env
# ============================================================
log "Step 4/9 — Validating .env against compose requirements"
cd "${REPO_DIR}/infra"
python3 ../scripts/check_env.py --profiles assistant,telegram,observability,evidence,backups || \
  fail ".env validation failed — check output above"

# ============================================================
# Step 5/9 — nginx: remove old mpa.conf, add /agents/ + /agent_api/ locations
# ============================================================
log "Step 5/9 — Configuring nginx for subpath routing"

# Remove old mpa.conf if exists (broken subdomain block without DNS)
if [[ -f /etc/nginx/sites-enabled/mpa.conf ]]; then
  rm -f /etc/nginx/sites-enabled/mpa.conf
  log "Removed /etc/nginx/sites-enabled/mpa.conf"
fi
if [[ -f /etc/nginx/sites-available/mpa.conf ]]; then
  rm -f /etc/nginx/sites-available/mpa.conf
  log "Removed /etc/nginx/sites-available/mpa.conf"
fi

# Backup current default
cp /etc/nginx/sites-enabled/default /etc/nginx/sites-enabled/default.bak.$(date +%s)

# Add location blocks to www.manhattanschool.net server block
# Using ^~ prefix match so it takes precedence over regex static-file rules
NGINX_SNIPPET='
    # M_P_A subpath routing — added by deployment script
    location = /agents {
        return 301 /agents/;
    }
    location ^~ /agents/ {
        proxy_pass http://127.0.0.1:18081/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
        proxy_buffering off;
    }

    location ^~ /api/v1/agent_control/ {
        proxy_pass http://127.0.0.1:18080/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
        proxy_buffering off;
    }
'

# Insert before the closing brace of the server block for www.manhattanschool.net
# Find the line with 'server_name www.manhattanschool.net' and insert before its closing '}'
if grep -q "server_name.*www.manhattanschool.net" /etc/nginx/sites-enabled/default; then
  # Use awk to insert the snippet before the closing brace of that server block
  awk -v snippet="${NGINX_SNIPPET}" '
    /server_name.*www\.manhattanschool\.net/ { in_block=1 }
    in_block && /^    }$/ { print snippet; in_block=0 }
    { print }
  ' /etc/nginx/sites-enabled/default > /etc/nginx/sites-enabled/default.new && \
  mv /etc/nginx/sites-enabled/default.new /etc/nginx/sites-enabled/default
  log "Injected M_P_A location blocks into www.manhattanschool.net server block"
else
  warn "Could not find www.manhattanschool.net server block — manual nginx edit required"
fi

# Test and reload nginx
nginx -t || fail "nginx config test failed — check /etc/nginx/sites-enabled/default"
systemctl reload nginx
log "nginx reloaded with /agents/ and /agent_api/ routing"

# ============================================================
# Step 6/9 — Create data directories
# ============================================================
log "Step 6/9 — Creating data directories"
mkdir -p /opt/mpa/{projects,artifacts,backups,secrets}
chown -R "${MPA_DEPLOY_USER}:${MPA_DEPLOY_USER}" /opt/mpa 2>/dev/null || true

# ============================================================
# Step 7/9 — Build and start the full stack (all 5 profiles + hardening)
# ============================================================
log "Step 7/9 — Building and starting Docker stack (all profiles + hardened)"
cd "${REPO_DIR}/infra"

# Build with all profiles including evidence, using hardened overlay
docker compose -f compose.yaml -f compose.hardened.yaml \
  --profile assistant --profile telegram --profile backups \
  --profile observability --profile evidence \
  up -d --build

# Wait for services to stabilize
log "Waiting for services to start..."
sleep 15

# ============================================================
# Step 8/9 — Initialize local Langfuse (create org/project/keys)
# ============================================================
log "Step 8/9 — Initializing local Langfuse (first boot)"
# Langfuse needs initial setup; we'll trigger it via the API
# Wait for langfuse to be healthy
for i in {1..30}; do
  if curl -fsS http://127.0.0.1:13080/api/public/health >/dev/null 2>&1; then
    log "Langfuse is healthy"
    break
  fi
  sleep 2
done

# Create initial org/project via Langfuse API (if not already done)
# Note: Langfuse auto-creates on first login; we just ensure it's reachable
curl -fsS http://127.0.0.1:13080/api/public/health && log "Langfuse API responding" || warn "Langfuse not yet ready"

# ============================================================
# Step 9/9 — Run E2E verification suite
# ============================================================
log "Step 9/9 — Running E2E verification suite"
bash "$(dirname "$0")/vps_e2e_verify.sh"

echo ""
echo "============================================================="
echo " M_P_A Full Deployment COMPLETE"
echo "============================================================="
echo " Web UI:         https://www.manhattanschool.net/agents/"
echo " Owner login:    MPA_OWNER_PASSWORD or /opt/mpa/secrets/owner-password"
echo " Control Plane:  https://www.manhattanschool.net/api/v1/agent_control/healthz"
echo " Langfuse:       ssh -L 13080:127.0.0.1:13080 machsol@102.206.132.212"
echo "                 then open http://localhost:13080"
echo " Logs:           docker compose -f compose.yaml -f compose.hardened.yaml logs -f"
echo "============================================================="