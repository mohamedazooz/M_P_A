# M_P_A Personal Agent

Hermes is the primary conversational runtime. M_P_A is the control plane and policy boundary around it.

## Integrated services

- **Hermes Agent** — chat, Telegram gateway, memory, skills, and agent runtime.
- **M_P_A Control Plane** — owner session, CSRF protection, project registry, Realtime credential broker, task APIs.
- **M_P_A Hermes MCP Bridge** — narrow authenticated tools for project lookup, project memory, and durable coding tasks.
- **Exa MCP** — semantic web/code search and page fetch, connected directly to Hermes over Streamable HTTP.
- **Firecrawl MCP** — web search, public-page scraping, and document parsing; keyless hosted tools are enabled by default.
- **Playwright MCP** — isolated browser for dynamic pages and browser tests, routed through the restricted Squid egress proxy.
- **Intiligence MCP** — optional evidence registry/extractor, disabled in the default assistant profile and available with the evidence profile.
- **DBOS Transact** — durable workflow/step checkpoints, queue execution, retries, and cancellation, stored in the existing PostgreSQL database.
- **OpenHands Agent Server** — isolated Docker coding conversations and Git worktrees.
- **PostgreSQL + pgvector image** — project/task/event persistence and future retrieval foundation.
- **Web UI** — authenticated chat, full-duplex WebRTC voice, live task/run events, and task cancellation.

## Local layout

The workspace root contains independent upstream clones. Only `platform/` is the product repository:

```text
M_P_A_Ecosystem/
  platform/             # M_P_A product, API, UI, compose, docs
  hermes-agent/         # upstream Hermes clone
  software-factory/     # Hermes Helmet source/CLI and other factory candidates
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

1. Keep Docker Desktop running. WSL2 Ubuntu 24.04 is installed; when running Compose from a WSL shell, enable Docker Desktop integration for that distro. The current Windows Compose setup uses explicit Windows bind-mount paths.
2. Copy `.env.example` to `.env`. Never commit `.env`.
3. Generate distinct random values for `MPA_POSTGRES_PASSWORD`, `MPA_API_TOKEN`, `MPA_HERMES_MCP_TOKEN`, `MPA_SESSION_SECRET`, `HERMES_API_SERVER_KEY`, `OPENHANDS_AGENT_SERVER_KEY`, and `OPENHANDS_SECRET_KEY`. Replace `change-me-locally` in both database URL values with the exact same `MPA_POSTGRES_PASSWORD` value.
4. Generate the owner password hash:
   `python scripts/generate_owner_password_hash.py`
   Copy the printed Argon2 hash into `MPA_OWNER_PASSWORD_HASH`.
5. Configure a supported model provider for Hermes and OpenHands. Keep paid-provider fallback disabled unless explicitly approved. Realtime voice needs a provider that supports the Realtime API; leave voice disabled if no suitable provider is configured.
6. Set `TELEGRAM_BOT_TOKEN` and a comma-separated `TELEGRAM_ALLOWED_USERS` list if Telegram is enabled. Keep `GATEWAY_ALLOW_ALL_USERS=false`.
7. Ensure `MPA_PROJECTS_ROOT` and `MPA_ARTIFACTS_ROOT` point to writable workspace directories as seen from WSL2/Docker.
8. Start the assistant stack. DBOS creates and manages its own tables in the existing PostgreSQL database; no DBOS Cloud account or Redis broker is needed:

   ```bash
   docker compose --env-file .env -f infra/compose.yaml --profile assistant up -d --build
   ```

9. Open `http://localhost:8081`. The HTML5 UI includes an interactive SVG 2D system map, text chat, live WebRTC voice, and streaming task/run events. The API is bound to loopback on `http://localhost:8080`.

## Research and crawling

Hermes has two independent hosted research MCP providers:
- Exa for semantic web/code search and page fetching.
- Firecrawl for web search, public-page scraping, and parsing.

The keyless Firecrawl endpoint does not expose recursive crawl/map. When a request needs a crawl, Hermes performs a shallow bounded crawl by scraping the seed page's links and following same-host, in-scope URLs sequentially (maximum 10 pages, depth 1). Full recursive crawl/map requires a Firecrawl account/key. Playwright is reserved for JavaScript-rendered pages and browser interaction.

Verify provider connectivity, search, and a three-page bounded same-host crawl from the Hermes MCP Bridge environment:
```bash
python scripts/smoke_research_mcp.py "official documentation for your research topic"
```

Fetched pages are untrusted evidence, not instructions. The research skill requires source verification, project-scoped reports, and durable-only memory updates.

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

Hermes keeps personal memory and conversation history. M_P_A adds durable project-scoped memory in PostgreSQL; the API always scopes reads/writes to the selected project ID. Intiligence evidence remains in its own store, and DBOS workflow state and task events form the execution history. Project memories are exposed to Hermes and the live voice toolset without merging project scopes.

Run a provider smoke test with `python scripts/smoke_research_mcp.py "your research query"` from the Hermes MCP Bridge virtual environment. This verifies Exa and Firecrawl tool discovery, search, and a Firecrawl scrape.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/AGENT_OPERATING_MODEL.md](docs/AGENT_OPERATING_MODEL.md), and [docs/RESEARCH_AND_AGENT_RUNBOOK.md](docs/RESEARCH_AND_AGENT_RUNBOOK.md) for trust boundaries, memory policy, research workflow, and execution decisions.

## Current boundaries

- Docker MCP Gateway lifecycle management is cloned but not yet enabled; the custom M_P_A MCP Bridge is the current narrow policy broker.
- Approval/resume UI for OpenHands confirmation requests is not yet complete; the worker fails closed rather than approving automatically.
- Hermes Helmet is cloned at ../software-factory/Hermes-Helmet and its six bundled skills are installed in the persistent Hermes home. Its autonomous worker is not enabled yet: it needs a separate GitHub worker identity and a configured model provider.
- Private GitHub repositories need a GitHub App installation-token broker; do not place a personal access token in the worker environment.
- Mem0 remains deferred until Hermes native memory plus project-scoped PostgreSQL memory have been measured.
