# M_P_A Personal Agent

Hermes is the primary conversational runtime. M_P_A is the control plane and policy boundary around it.

## Integrated services

- **Hermes Agent** — chat, Telegram gateway, memory, skills, and agent runtime.
- **M_P_A Control Plane** — owner session, CSRF protection, project registry, Realtime credential broker, task APIs.
- **M_P_A Hermes MCP Bridge** — narrow authenticated tools for project lookup and durable coding tasks.
- **Intiligence MCP** — evidence-backed research tools, reached through an internal Streamable HTTP MCP endpoint. Outbound acquisition is routed through its restricted Squid egress proxy.
- **Temporal** — durable workflow history, retries, heartbeats, cancellation, and recovery.
- **OpenHands Agent Server** — isolated Docker coding conversations and Git worktrees.
- **PostgreSQL + pgvector image** — project/task/event persistence and future retrieval foundation.
- **Web UI** — authenticated chat, full-duplex WebRTC voice, live task/run events, and task cancellation.

## Local layout

The workspace root contains independent upstream clones. Only `platform/` is the product repository:

```text
M_P_A_Ecosystem/
  platform/             # M_P_A product, API, UI, compose, docs
  hermes-agent/         # upstream Hermes clone
  temporal/             # Temporal source/reference
  temporal-python-sdk/  # Temporal Python SDK source/reference
  openhands-sdk/        # OpenHands SDK and Agent Server
  intiligence-mcp/      # research/evidence MCP
  docker-mcp-gateway/   # source/reference for later tool lifecycle work
  playwright-mcp/       # source/reference for later browser worker
  goose/                # source/reference only
  langgraph/            # optional graph subflows only
  mem0/                 # deferred pending memory evaluation
```

Do not add upstream clones as nested Git repositories or submodules. Do not copy their working trees into the M_P_A product repository.

## First-time setup

1. Run from WSL2 with Docker Desktop integration enabled. The compose file expects the shared workspace paths to be visible to the Docker daemon.
2. Copy `.env.example` to `.env`. Never commit `.env`.
3. Generate random values for `MPA_POSTGRES_PASSWORD`, `MPA_API_TOKEN`, `MPA_HERMES_MCP_TOKEN`, `MPA_SESSION_SECRET`, and `HERMES_API_SERVER_KEY`. Use distinct values.
4. Generate the owner password hash:
   `python scripts/generate_owner_password_hash.py`
   Copy the printed Argon2 hash into `MPA_OWNER_PASSWORD_HASH`.
5. Set `OPENAI_API_KEY` for Realtime voice and `OPENHANDS_LLM_API_KEY` for coding tasks. They may use the same provider key only if your provider/model access supports both.
6. Set `TELEGRAM_BOT_TOKEN` and a comma-separated `TELEGRAM_ALLOWED_USERS` list if Telegram is enabled. Keep `GATEWAY_ALLOW_ALL_USERS=false`.
7. Ensure `MPA_PROJECTS_ROOT` and `MPA_ARTIFACTS_ROOT` point to writable workspace directories as seen from WSL2/Docker.
8. Start the local Temporal development server and the assistant stack:

   ```bash
   docker compose --env-file .env -f infra/compose.yaml --profile temporal-dev up -d
   docker compose --env-file .env -f infra/compose.yaml --profile assistant up -d --build
   ```

9. Open `http://localhost:8081`. The API is bound to loopback on `http://localhost:8080`.

## Resource policy

The compose file places explicit CPU and memory limits on services. The coding worker is intentionally single-concurrency. OpenHands conversation containers have their own memory/CPU/PID limits. Heavy parallel work is not enabled on the 2 vCPU / 4 GB target.

## Project registry

The initial Postgres scripts register the M_P_A, Solana HFT, and Intiligence repositories. These SQL init scripts run only when the Postgres data volume is first created. If the volume already exists, apply `infra/postgres/init/003-seed-projects.sql` manually once.

Each coding task:
1. resolves a registered project and base commit;
2. fetches/clones into the dedicated projects root;
3. creates an OpenHands Docker conversation/worktree;
4. runs tests and captures the diff and changed-file metadata;
5. writes an artifact under the artifacts root;
6. reports progress and terminal status to the Control Plane.

The worker does not push, create a PR, or merge. Review and approval remain explicit gates.

## Live voice

The browser asks the Control Plane for a short-lived Realtime client secret. The permanent provider key never reaches the browser. The browser then establishes a WebRTC session directly with Realtime. Tool calls are executed through authenticated M_P_A endpoints and/or delegated to Hermes.

## Memory and context isolation

Hermes keeps personal memory and conversation history. M_P_A adds durable project-scoped memory in PostgreSQL; the API always scopes reads/writes to the selected project ID. Intiligence evidence remains in its own store, and Temporal/task events form the execution history. Project memories are exposed to Hermes and the live voice toolset without merging project scopes.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for trust boundaries, data flow, and integration decisions.

## Current boundaries

- Docker MCP Gateway lifecycle management is cloned but not yet enabled; the custom M_P_A MCP Bridge is the current narrow policy broker.
- Approval/resume UI for OpenHands confirmation requests is not yet complete; the worker fails closed rather than approving automatically.
- Private GitHub repositories need a GitHub App installation-token broker; do not place a personal access token in the worker environment.
- Mem0 remains deferred until Hermes native memory plus project-scoped PostgreSQL memory have been measured.
