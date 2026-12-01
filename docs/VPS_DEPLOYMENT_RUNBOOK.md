# M_P_A VPS Deployment Runbook — 102.206.132.212 (shared school host)

Target: the existing Ubuntu server that already serves
`www.manhattanschool.net` through **nginx on ports 80/443**.

**Hard rule: never start the Caddy profile on this server.** Ports 80/443
belong to the school website. M_P_A runs behind the existing nginx.

## 0. School-site impact assessment and resource budget

Measured from `infra/compose.yaml` (every service carries `mem_limit` + `cpus`):

| Set | RAM ceiling | CPUs |
|---|---|---|
| assistant + telegram + backups + observability | ~3.5 GB | ~1.9 |
| + one OpenHands coding container (768 MB cap each) | +0.75–1.5 GB | +0.5 |
| worst case (all profiles) | 3.66 GB | 2.15 |

- **Minimum host: 2 vCPU / 4 GB RAM + 4 GB swap. Comfortable: 8 GB.**
- Enable swap before first start (protects the school site if MPA spikes):
  `sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile && echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab`
- **Disk: keep 20 GB free.** Images ~2–3 GB; Postgres data, project worktrees,
  and 14-day backups grow slowly; the weekly prune cron + backup retention cap it.
- Check at any time: `free -h`, `df -h /opt`, `docker stats --no-stream`.

Why the school site is safe:

1. Every M_P_A port binds to `127.0.0.1` only (8080/8081/8090/3080/5432) —
   zero conflict with nginx's 80/443; nothing M_P_A runs is reachable directly
   from the internet.
2. nginx is only ever **added to**, never restarted blindly: every change goes
   through `nginx -t` (syntax gate) before `systemctl reload`, and `certbot
   --nginx -d mpa.manhattanschool.net` issues a separate certificate without
   touching the school site's existing one.
3. Docker cgroup caps mean an M_P_A memory spike kills the M_P_A container,
   not host processes; swap absorbs bursts.
4. If M_P_A crashes entirely, nginx returns 502 on `mpa.manhattanschool.net`
   and `/agent_api/*` only — the school site has its own server block.
5. The compose internal network is `172.28.0.0/24`; if the host already runs
   other Docker stacks, check for subnet collisions with
   `docker network ls && docker network inspect bridge`.

Impact matrix (what each guarantee actually covers):

| Failure scenario | Effect on the school site |
|---|---|
| M_P_A container crash / OOM | None — its cgroup cap absorbs it; nginx untouched |
| M_P_A CPU spike | Bounded by `cpus` caps; school latency unaffected |
| Bad M_P_A nginx block | Caught by `nginx -t`; reload never happens |
| Subdomain TLS failure | Only `mpa.*` affected; school cert is separate |
| M_P_A Postgres disk growth | Prune cron + 14-day retention cap it |
| Whole M_P_A stack down | 502 on `mpa.*` and `/agent_api/*` only |
| Docker daemon restart | M_P_A containers restart (`unless-stopped`); nginx is a host service, unaffected |

## 1. Architecture on this host

```
Internet
  │
  ├─ nginx (existing, ports 80/443)
  │    ├─ www.manhattanschool.net        → school site (untouched)
  │    ├─ mpa.manhattanschool.net        → 127.0.0.1:8081 (M_P_A web UI)
  │    └─ /agent_api/telegram/webhook    → 127.0.0.1:8090 (dashboard webhook)
  │
  └─ docker compose (M_P_A, loopback ports only)
       control-plane 8080 · web 8081 · dashboard 8090 · postgres (internal)
```

## 2. DNS (do first — takes minutes to propagate)

At the school domain's DNS panel add:

```
A     mpa     102.206.132.212     TTL 300
```

Verify from any machine: `dig +short mpa.manhattanschool.net`

## 3. Deploy — fast path (one command)

After logging in as in section 2 (same-machine session, from the server shell):

```bash
sudo apt-get update && sudo apt-get install -y git curl
git clone https://github.com/mohamedazooz/M_P_A.git /opt/mpa/M_P_A
git clone https://github.com/openhands/openhands-sdk.git /opt/mpa/openhands-sdk
cd /opt/mpa/M_P_A
sudo MPA_DEPLOY_USER=machsol bash scripts/vps_deploy.sh
```

The script asks for your keys (OpenRouter, the two Telegram bot tokens, your
Telegram user id, the owner UI password), generates every other secret on the
server, creates the swap file, registers the webhook, and prints the final URLs.

Manual step-by-step (equivalent):

```bash
ssh machsol@102.206.132.212

sudo bash -c 'apt-get update && apt-get install -y git curl'
git clone https://github.com/mohamedazooz/M_P_A.git /opt/mpa/M_P_A
git clone https://github.com/openhands/openhands-sdk.git /opt/mpa/openhands-sdk

cd /opt/mpa/M_P_A
sudo MPA_DEPLOY_USER=machsol bash scripts/vps_bootstrap.sh
```

The bootstrap is idempotent and safe: installs Docker + compose plugin, adds
`machsol` to the docker group, ensures ufw rules (22/80/443), installs
fail2ban + unattended-upgrades, creates `/opt/mpa/{projects,artifacts,backups}`,
and adds a weekly Docker prune cron. It does not touch nginx.

Log out and back in for the docker group to apply.

## 4. Create the VPS `.env` (do NOT copy the Windows one)

```bash
cd /opt/mpa/M_P_A
cp .env.example .env
nano .env
```

Linux-specific values that MUST differ from the local Windows file:

```env
MPA_PROJECTS_ROOT=/workspace/projects
MPA_ARTIFACTS_ROOT=/workspace/artifacts
MPA_PROJECTS_HOST_ROOT=/opt/mpa/projects
MPA_ARTIFACTS_HOST_ROOT=/opt/mpa/artifacts
MPA_BACKUPS_HOST_ROOT=/opt/mpa/backups
MPA_ENVIRONMENT=production
TELEGRAM_BOT_TOKEN=<main agent bot token>
TELEGRAM_DASHBOARD_BOT_TOKEN=<dashboard bot token>
TELEGRAM_ALLOWED_USERS=<your telegram numeric id>
MPA_TELEGRAM_WEBHOOK_BASE_URL=https://www.manhattanschool.net/agent_api
MPA_TELEGRAM_WEBHOOK_SECRET=<openssl rand -hex 32>
```

Generate fresh strong secrets on the VPS (do not reuse the leaked local ones):

```bash
for v in MPA_POSTGRES_PASSWORD MPA_API_TOKEN MPA_HERMES_MCP_TOKEN \
         MPA_SESSION_SECRET OPENHANDS_AGENT_SERVER_KEY OPENHANDS_SECRET_KEY \
         HERMES_API_SERVER_KEY MPA_TELEGRAM_WEBHOOK_SECRET; do
  echo "$v=$(openssl rand -base64 48 | tr -d '\n')"
done
```

Owner password hash: `python3 -c "import argon2; ..." ` or locally run
`python scripts/check_env.py` after editing. Validate:

```bash
python3 scripts/check_env.py --profiles assistant,telegram,observability
```

## 5. nginx: subdomain (UI) + path (webhook)

Subdomain `mpa.manhattanschool.net` (recommended for the web UI):

```bash
sudo cp /opt/mpa/M_P_A/infra/nginx/mpa.manhattanschool.conf /etc/nginx/sites-available/mpa.conf
sudo ln -sf /etc/nginx/sites-available/mpa.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d mpa.manhattanschool.net   # free TLS, auto-renew
```

Webhook path option — add to the EXISTING `www.manhattanschool.net` server
block (see the Option B snippet inside `infra/nginx/mpa.manhattanschool.conf`),
then `nginx -t && systemctl reload nginx`. The dashboard automatically
registers `https://www.manhattanschool.net/agent_api/telegram/webhook` with
Telegram on startup.

## 6. Start the stack (NO caddy profile on this host)

```bash
cd /opt/mpa/M_P_A/infra
docker compose -f compose.yaml --profile assistant --profile telegram \
  --profile backups --profile observability up -d --build

# Optional security hardening for the docker socket (separate command):
docker compose -f compose.yaml -f compose.hardened.yaml \
  --profile assistant --profile telegram --profile backups up -d
```

## 7. Verification checklist

```bash
curl -s http://127.0.0.1:8080/healthz                      # control plane
curl -sk https://mpa.manhattanschool.net -o /dev/null -w '%{http_code}\n'  # UI + TLS
docker compose -f compose.yaml ps                          # all healthy
docker logs mpa-telegram-dashboard --tail 20               # webhook registered
```

- Open `https://mpa.manhattanschool.net`, log in with the owner password.
- Telegram: message the main bot → Hermes replies; check the dashboard bot's
  pinned board updates; press an inline cancel button once.
- Run one real coding task against a small registered project and confirm:
  research events → build → `task.tests_passed` → PR opened (never merged).
- Restore drill: `docker run --rm -v /opt/mpa/backups:/backups -v mpa_postgres_data:/target alpine ls /backups`
  then restore into a scratch database and compare counts.

## 8. Post-deployment hardening (strongly recommended)

1. **SSH keys**: `ssh-keygen -t ed25519` locally, copy the public key to
   `~machsol/.ssh/authorized_keys`, then disable password auth:
   `PasswordAuthentication no` in `/etc/ssh/sshd_config.d/` + reload sshd.
2. Keep `unattended-upgrades` (installed by bootstrap) active.
3. Langfuse stays internal on this host; view traces via an SSH tunnel
   (`ssh -L 3080:127.0.0.1:3080 machsol@102.206.132.212`) after publishing the
   port to loopback, or query the Langfuse API.
4. Review `sudo fail2ban-client status sshd` weekly.
5. Backups: `/opt/mpa/backups` holds daily `pg_dump -Fc` files with retention;
   copy them off-server (rsync to another machine or object storage).

## 9. Known limitations on this host

- The Caddy `vps` profile is for dedicated servers only; on this shared host
  nginx is the edge.
- The OpenHands build needs `/opt/mpa/openhands-sdk` cloned next to the repo
  (build context `../../openhands-sdk`).
- Digest-pin container images before long-term production operation.
- The web bundle uses absolute paths; do not proxy the SPA under a subpath —
  use the subdomain for the UI and reserve `/agent_api` for machine endpoints.
