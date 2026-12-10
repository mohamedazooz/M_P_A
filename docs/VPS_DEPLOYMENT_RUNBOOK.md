# M_P_A deployment runbook — existing server and existing domain

## Target

- Existing server and existing HTTPS hostname: https://www.manhattanschool.net/agents/
- Preserve the current DNS, TLS certificate, nginx virtual host, website, .env, PostgreSQL volume, projects and artifacts.
- Existing nginx remains the only public reverse proxy. Do not start the Caddy profile.
- M_P_A web container: 127.0.0.1:18081; Control Plane: 127.0.0.1:18080; PostgreSQL: 127.0.0.1:15432; Langfuse: 127.0.0.1:13080.
- Hermes is the sole inbound Telegram update consumer. The notifier shares the same bot token for outbound messages only.
- Autonomy is continuous for routine work scoped to registered projects. Merge, production deployment, destructive data operations, credential rotation, billing and infrastructure/network exposure require an explicit owner decision.

**Do not run scripts/vps_deploy.sh or scripts/vps_deploy_full.sh.** The legacy one-shot scripts assume provisioning a new subdomain and can alter firewall, nginx, certificates or secrets. They are disabled in this working tree.

## 1. Inspect the existing host

Run on the current server:

```bash
hostname
whoami
free -h
df -h
docker compose version
sudo nginx -T > /root/nginx-before-mpa.txt
sudo nginx -t
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
sudo ss -ltnp
```

The live UI is already served at https://www.manhattanschool.net/agents/. Preserve the existing www HTTPS virtual host and its current /agents/ proxy route. Verify ports 18080, 18081, 15432 and 13080 are owned by the current M_P_A stack. Do not add a subdomain, DNS record, certificate or public listener.

Before changing a running deployment:
1. Record current Compose project names and container states.
2. Make a PostgreSQL backup and verify it is readable.
3. Back up the existing .env with restrictive permissions.
4. Preserve PostgreSQL volumes, project worktrees and artifacts.
5. Back up the exact active nginx server block.

## 2. Update the existing checkout

Use the repository path already deployed; verify it before running commands:

```bash
cd /opt/mpa/M_P_A
git status --short --branch
git remote -v
git fetch origin
```

Only use git pull --ff-only after confirming the checkout is clean and the intended branch/revision is selected. If there are local changes, stop and reconcile them. Never reset, stash, overwrite or discard server-local work.

## 3. Preserve production environment

Do not copy the Windows .env to the server. Preserve existing production credentials and database URLs. The Deploy to VPS workflow runs `scripts/normalize_vps_host_paths.py` before `docker compose up`. That script rewrites only these keys when their values use a Windows drive prefix, and it refuses to continue if the GitHub App private-key path is not an existing file:

```env
MPA_PROJECTS_HOST_ROOT=/opt/mpa/projects
MPA_ARTIFACTS_HOST_ROOT=/opt/mpa/artifacts
MPA_BACKUPS_HOST_ROOT=/opt/mpa/backups
MPA_GITHUB_APP_PRIVATE_KEY_HOST_PATH=/opt/mpa/secrets/github-app-private-key.pem
```

The first rewrite keeps a mode-600 copy at `.env.before-hostpath-normalize`. Linux values and every other variable stay as they are. Back up .env, then update only these non-secret settings where required:

```env
MPA_ENVIRONMENT=production
MPA_AUTONOMY_MODE=continuous
MPA_DOMAIN=www.manhattanschool.net
MPA_WEB_BASE_PATH=/agents/
MPA_WEB_UI_URL=https://www.manhattanschool.net/agents/
```

Telegram:
- TELEGRAM_BOT_TOKEN: the existing Hermes bot token (one token only).
- TELEGRAM_ALLOWED_USERS: the owner's numeric Telegram user ID.
- TELEGRAM_HOME_CHANNEL: optional private chat/group ID for outbound notifications; if blank and exactly one user is allowed, the notifier falls back to that ID.

The same server-side OPENROUTER_API_KEY is passed only to Control Plane and task worker. Never expose it through Vite variables or browser code. Do not print secrets to logs or command output.

Owner authentication must use a unique strong password stored as an Argon2id hash. Do not use a default or shared password. `scripts/vps_e2e_verify.sh` reads `MPA_OWNER_PASSWORD` from the environment and stops the login check when that variable is unset. The disabled `scripts/vps_deploy_full.sh` hashes `MPA_OWNER_PASSWORD` when it is set; otherwise it generates a secret with openssl, stores that secret only in `/opt/mpa/secrets/owner-password` (mode 600), and writes the Argon2id hash into `.env`. It does not print the password. An `intiligence-mcp` clone failure is fatal because Hermes depends on that service.

## 4. Validate Compose

From the infra directory:

```bash
docker compose -f compose.yaml --env-file ../.env config --quiet
docker compose -f compose.yaml --env-file ../.env \
  --profile assistant --profile telegram --profile backups --profile observability config --services
```

Review services/profiles without printing resolved secrets. Do not include vps/Caddy. Confirm the notifier has no inbound published port and Hermes is the only process receiving updates.

## 5. Preserve the existing nginx virtual host

The file infra/nginx/mpa.manhattanschool.conf is a **location snippet**, not a standalone server block. The active public path is under the existing www.manhattanschool.net HTTPS host. Preserve the working /agents/ route; include the snippet only if inspection proves the location is missing, and only after backing up and validating the exact Nginx diff.

Because MPA_WEB_BASE_PATH=/, proxy_pass without a trailing URI slash preserves /v1/* and /assets/* paths while forwarding to the web container.

Do not add a server block, listen socket, DNS record, subdomain, TLS certificate or webhook route. Do not change the website root or unrelated locations on www. Back up the active Nginx file, inspect the exact diff, run sudo nginx -t, and reload only after a successful test.

## 6. Build and start services

After reviewing the environment, existing nginx route, backup and port availability:

```bash
cd /opt/mpa/M_P_A/infra
docker compose -f compose.yaml --env-file ../.env \
  --profile assistant --profile telegram --profile backups --profile observability \
  up -d --build
docker compose -f compose.yaml --env-file ../.env ps
```

Hermes, Control Plane, DBOS/task worker, PostgreSQL, MCP bridge, OpenHands, Playwright MCP, Langfuse, web UI and outbound notifier should remain running with restart policies and health checks. The Mini App is served at the existing /agents/ route; its Telegram menu button must be set to that exact HTTPS URL after health checks pass.

The `intiligence-mcp` service builds from a sibling checkout (`/opt/mpa/intiligence-mcp`) that the release archive does not contain, using that repository's own Dockerfile. It is in both the `assistant` and `evidence` profiles because Hermes registers it unconditionally, so a plain `--profile assistant` deploy starts it. The Deploy to VPS workflow clones or fast-forward-updates both sibling checkouts (`openhands-sdk` and `intiligence-mcp`) before building; a legacy partial intiligence copy (no `.git`) is moved to `/opt/mpa/backups/intiligence-partial-<timestamp>` and replaced with a fresh clone. Manual equivalent:

```bash
git clone https://github.com/mohamedazooz/intiligence-mcp.git /opt/mpa/intiligence-mcp
git clone https://github.com/OpenHands/software-agent-sdk.git /opt/mpa/openhands-sdk
cd /opt/mpa/M_P_A/infra
docker compose -f compose.yaml --env-file ../.env --profile evidence up -d --build intiligence-mcp
```

### Optional: pin infra images to registry digests

The database, backup, proxy, Caddy, and Langfuse images float on tags. To freeze them at their current upstream content, generate a digest-pinned override on the server; the automated deploy picks it up automatically:

```bash
cd /opt/mpa/M_P_A
bash scripts/pin_image_digests.sh
git -C /opt/mpa/M_P_A status --short infra/compose.digests.yaml
```

Regenerate deliberately after reviewing an upstream release; delete `infra/compose.digests.yaml` to return to floating tags.

## 7. Verify end to end

```bash
curl -fsS http://127.0.0.1:18080/healthz
curl -fsSI http://127.0.0.1:18081/
curl -fsSI https://www.manhattanschool.net/agents/
docker compose -f compose.yaml --env-file ../.env logs --tail 80 control-plane task-worker hermes telegram-notifier
```

Then verify:
1. Open https://www.manhattanschool.net/agents/ and log in.
2. Open Models and verify all five roles load from PostgreSQL.
3. Test each configured OpenRouter model; confirm Coding is used by new OpenHands tasks and Review by the independent review run.
4. Ensure any legacy telegram-dashboard container is stopped after the new Hermes/notifier pair is healthy; do not leave a second bot receiver running. Message the one Telegram bot. Hermes must reply; the notifier should post the task board and incident alerts to TELEGRAM_HOME_CHANNEL.
5. Open a failure-alert link; it must land on the matching task.
6. Run a small project-scoped plan. Continuous mode should dispatch without a milestone approval and show test/review events.
7. Verify merge, production deploy and destructive operations still require explicit owner approval.
8. In BotFather, configure the bot's Main Mini App/Menu Button to the exact HTTPS MPA_WEB_UI_URL. Start the bot in a private chat before expecting it to DM you.

## 8. Recovery and acceptance

- Verify scheduled PostgreSQL backups and retention; perform a scratch restore.
- Keep off-server backup copies.
- Test restart/health recovery only in a maintenance window.
- Record CPU, RAM, disk, DBOS backlog, container restarts and failures.

Do not consider the product rollout complete until the Telegram Menu Button and chat → plan → task → review → test flow have been exercised on the real server. The host hardening in section 9 was checked on 2026-12-09. That check did not cover the Telegram or task-flow checklist.

## 9. Host state checked on 2026-12-09

The existing Azure Ubuntu 24.04 host stayed in place. These are the checks that ran:

- `ufw` is active. Incoming allow is TCP 22, 80, and 443 on IPv4 and IPv6. A previously inactive allow for `8080/tcp` was removed because nothing was listening on 8080.
- `manhattan-backend` listens on `127.0.0.1:5000`. Nginx `/api/` still proxies there. On the server, `src/main.ts` and `dist/main.js` call `app.listen(port, process.env.HOST ?? '127.0.0.1')`. That school-repo edit is uncommitted.
- `/etc/nginx/sites-available/mpa.conf` no longer contains a server block. The previous file is `/opt/mpa/backups/nginx-20261209/mpa.conf`. Live M_P_A remains `https://www.manhattanschool.net/agents/` through the default site to `127.0.0.1:18081`.
- `db-backup` deletes the dump file when `pg_dump` fails. The empty `mpa-20261208-154716.dump` was removed. `mpa-20261209-144142.dump` (104K, 168 restore-list entries) restored into temporary database `mpa_backup_probe` (12 public tables), and that database was dropped. Control-plane `http://127.0.0.1:18080/healthz` returned 200 after the restore drill.
- From outside the server, the school homepage and `/agents/` returned 200, `/api/` returned 404, and TCP port 5000 timed out.
- RAM was not changed. The VM is still 3.8 GiB. A new SSH session succeeded after the firewall was enabled.
