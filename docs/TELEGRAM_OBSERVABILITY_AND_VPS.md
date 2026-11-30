# Telegram, observability, and VPS deployment runbook

Updated: 2026-12-01

## 1. Telegram channel (Hermes gateway)

Hermes owns the Telegram channel. The bot connects outbound with long polling,
so no inbound port is required on the host or VPS.

1. Create a bot with @BotFather and copy the token.
2. Put the token in `.env` as `TELEGRAM_BOT_TOKEN`.
3. Put your numeric Telegram user ID in `TELEGRAM_ALLOWED_USERS`
   (comma-separated for more than one). Access is deny-by-default when the
   allowlist is empty, and `GATEWAY_ALLOW_ALL_USERS` is hard-coded to `false`.
4. Restart the stack: `docker compose --profile assistant up -d hermes`.

Security note (do not skip): the Telegram allowlist is a channel gate only.
Every allowlisted Telegram user reaches Hermes with the same M_P_A bridge
token and can use project and memory tools. Mapping Telegram identities to
the M_P_A owner account is not implemented yet; keep the allowlist to
yourself until identity linking exists.

Voice notes sent to the bot are transcribed by Hermes automatically and enter
the conversation as text.

## 2. Observability: Langfuse traces

Langfuse records every LLM call, tool call (including MCP), and agent step as
a structured trace. It runs self-hosted on the same stack.

1. Set `LANGFUSE_NEXTAUTH_SECRET` and `LANGFUSE_SALT_ENCRYPTION_KEY` in `.env`.
2. Start it: `docker compose --profile observability up -d langfuse`.
   The `langfuse` PostgreSQL database is created by
   `infra/postgres/init/005-langfuse-database.sh` on a fresh volume. On an
   existing volume run once:
   `docker exec -it mpa-postgres psql -U mpa -d mpa -c "CREATE DATABASE langfuse;"`
3. Open `http://127.0.0.1:3080`, create an account and a project, and copy the
   public/secret keys into `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`.
4. Install the plugin inside the Hermes container:
   `docker exec -it mpa-hermes hermes plugins install langfuse`
   then restart Hermes.
5. Chat from the web UI or Telegram; every run appears in the Langfuse UI with
   model calls, tool/MCP invocations, and token usage.

Keep Langfuse self-hosted. Traces can contain private project content; do not
point `LANGFUSE_HOST` at a cloud tenant for personal-agent data.

The read-only Telegram status dashboard plugin (`telegram_dashboard_probe`)
from the Hermes marketplace is a lighter alternative: one pinned Telegram
message with agent state, edited in place, no LLM calls.

## 3. VPS deployment

Requires a DNS A/AAAA record for `MPA_DOMAIN` pointing at the VPS.

1. Provision Ubuntu 24.04, install Docker + Compose plugin.
2. Harden the host: SSH key-only auth, `ufw` default deny with 22/80/443
   allowed, unattended-upgrades.
3. Clone this repository and create `.env` from `.env.example` with distinct
   random secrets. Set `MPA_DOMAIN`, `MPA_BACKUPS_HOST_ROOT` (for example
   `/opt/mpa/backups`), and `MPA_BACKUP_RETENTION_DAYS`.
   Replace the Windows `MPA_PROJECTS_HOST_ROOT` / `MPA_ARTIFACTS_HOST_ROOT`
   and `MPA_PROJECTS_ROOT` / `MPA_ARTIFACTS_ROOT` paths with Linux paths.
4. Start: `docker compose --profile assistant --profile vps up -d --build`.
   Caddy terminates TLS with an automatic Let's Encrypt certificate and
   proxies the web UI; the web container already routes `/v1/` to the
   control plane. Every other service stays on the internal Docker network.
5. Backups: the `db-backup` service runs a daily `pg_dump -Fc` of the `mpa`
   database into the host backups directory and prunes files older than
   `MPA_BACKUP_RETENTION_DAYS`. Verify the first dump file appears.
   Restore drill: `pg_restore -h 127.0.0.1 -U mpa -d mpa --clean <dump-file>`.
6. Telegram works on the VPS without any open inbound port (long polling).

## 4. Telegram operations dashboard

The `telegram` compose profile runs a dedicated operations dashboard bot
(`mpa_task_worker.telegram_dashboard`) beside the Hermes gateway:

- A single pinned message, edited in place, shows live service health and the
  recent durable task board with per-task status icons.
- Inline buttons cancel running tasks; `/tasks` lists recent tasks and
  `/cancel <id-prefix>` cancels by ID prefix.

**Use a dedicated bot for the dashboard.** Telegram allows exactly one
`getUpdates` consumer per bot token; if the Hermes gateway and the dashboard
poll with the same token, Telegram returns 409 Conflict and one of them stops
receiving updates. Create a second bot via @BotFather and set
`TELEGRAM_DASHBOARD_BOT_TOKEN`. The dashboard falls back to
`TELEGRAM_BOT_TOKEN` only when no dedicated token is configured (i.e. when the
Hermes gateway is disabled).

The dashboard is deny-by-default: only Telegram user IDs listed in
`TELEGRAM_ALLOWED_USERS` are served; anyone else gets a rejection message.

### Webhook mode (VPS with a domain)

With a public domain behind the Caddy profile, prefer webhook mode over
long-polling: faster delivery, no continuous polling loop, and no risk of
`getUpdates` conflicts.

1. Set in `.env`:
   - `MPA_TELEGRAM_WEBHOOK_BASE_URL=https://<your-domain>` (must be https)
   - `MPA_TELEGRAM_WEBHOOK_SECRET=<long random string>`
2. Start with the `telegram` + `vps` profiles; Caddy routes
   `/telegram/webhook*` to the dashboard service (port 8090).
3. On startup the dashboard registers the webhook with Telegram
   (`setWebhook` with the secret token) and validates the
   `X-Telegram-Bot-Api-Secret-Token` header on every delivery; requests
   without the correct secret are rejected with 401.
4. Switching back to polling: clear `MPA_TELEGRAM_WEBHOOK_BASE_URL`; the
   dashboard calls `deleteWebhook` on graceful shutdown, but if a previous
   container was killed hard, delete the webhook once via the BotFather or a
   `deleteWebhook` API call before `getUpdates` will work.

The Hermes gateway keeps long-polling its own bot token; because the two
bots are separate tokens, webhook and polling modes never collide.

## 5. Known limitations

- Telegram identity-to-owner linking is not implemented; see section 1.
- Docker Desktop/WSL2 remains the documented local layout; on a Linux VPS run
  Compose directly from the repository root context as shown above.
- The OpenHands container still mounts the host Docker socket by default; the
  opt-in `infra/compose.hardened.yaml` overlay routes it through a
  least-privilege socket proxy.
- Container images are still floating tags; pin digests before long-term
  production operation.
