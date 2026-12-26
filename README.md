# M_P_A Personal Agent

Hermes is the primary conversational runtime. M_P_A is the control plane and policy boundary around it.

## Integrated services

- **Hermes Agent** — chat, Telegram gateway, memory, skills, and agent runtime.
- **M_P_A Control Plane** — owner session, CSRF protection, project registry, GPT-Live WebRTC session broker, trusted sideband delegation, and task APIs.
- **M_P_A Hermes MCP Bridge** — narrow authenticated tools for project lookup, project memory, and durable coding tasks.
- **Exa MCP** — semantic web/code search and page fetch, connected directly to Hermes over Streamable HTTP.
- **Firecrawl MCP** — web search, public-page scraping, and document parsing; keyless hosted tools are enabled by default.
- **Playwright MCP** — isolated browser for dynamic pages and browser tests, routed through the restricted Squid egress proxy.
- **Intiligence MCP** — optional evidence registry/extractor, disabled in the default assistant profile and available with the evidence profile.
- **OpenRouter** - single inference gateway for Hermes and coding agents, with Particle-1 free as the default with data-collection-deny routing.
- **DBOS Transact** — durable workflow/step checkpoints, queue execution, retries, and cancellation, stored in the existing PostgreSQL database.
- **OpenHands Agent Server** - isolated Docker coding conversations and Git worktrees, using OpenRouter Particle-1 free.
- **GitHub App PR broker** - short-lived repository-scoped tokens, secret/path checks, branch and pull-request creation; no merge.
- **PostgreSQL + pgvector image** — project/task/event persistence and future retrieval foundation.
- **Web UI** — authenticated Hermes chat, native GPT-Live 1.2 full-duplex voice (Yomna Egyptian feminine voice), live task/run events, and task cancellation.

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
5. Set OPENAI_API_KEY on the server for native GPT-Live voice. The default model is gpt-live-1.2 and the default voice is yomna (natural feminine Egyptian Arabic); override them with OPENAI_LIVE_MODEL and OPENAI_LIVE_VOICE. Configure OPENROUTER_API_KEY or another supported provider separately for Hermes reasoning and coding. No Hakim or separate STT/TTS key is needed.
6. Configure a GitHub App installation on only the allowed repositories, with Metadata read, Contents read/write, and Pull requests read/write; set its App ID, installation ID, and private key in the local .env to enable automatic PR creation.
7. Set `TELEGRAM_BOT_TOKEN` and a comma-separated `TELEGRAM_ALLOWED_USERS` list if Telegram is enabled. Keep `GATEWAY_ALLOW_ALL_USERS=false`.
8. Ensure `MPA_PROJECTS_ROOT` and `MPA_ARTIFACTS_ROOT` point to writable workspace directories as seen from WSL2/Docker, with matching host bind-mount roots.
9. Start the assistant stack. DBOS creates and manages its own tables in the existing PostgreSQL database; no DBOS Cloud account or Redis broker is needed:

   ```bash
   docker compose --env-file .env -f infra/compose.yaml --profile assistant up -d --build
   ```

   On a development machine, also pass `-f infra/compose.local.yaml`. The production Telegram bot allows only one inbound poller; the override leaves the token unset locally so the VPS Hermes gateway is the sole `getUpdates` consumer. Without it, both gateways fight over the session and Telegram replies stop.

10. Open `http://localhost:8081`. The HTML5 UI includes an interactive SVG 2D system map, text chat, native GPT-Live full-duplex WebRTC voice, live captions, interruption, Hermes delegation, streaming task/run events, and an authenticated 20-second system-health strip. The API is bound to loopback on `http://localhost:8080`.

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
6. validates changed paths and scans for common secret patterns;
7. creates a repository-scoped branch and PR through the GitHub App when credentials are configured;
8. reports the artifact, PR URL or publishing block, and terminal status to the Control Plane.

The worker persists the coding artifact and, when a GitHub App is configured, creates a branch and pull request. It never merges. Without App credentials the coding task still completes, but PR publishing is reported as blocked.

## Live voice

The Voice Mini App creates a native GPT-Live 1.2 WebRTC session through the authenticated Control Plane. The browser receives only the SDP answer; the permanent OpenAI key stays server-side. GPT-Live uses the natural feminine Egyptian Arabic voice yomna, supports full-duplex audio and interruption, and streams captions to the UI. A trusted sideband WebSocket handles client delegations and sends research, project-memory, MCP, and coding work to the existing Hermes runtime. Hermes keeps the selected M_P_A model role, skills, project scope, DBOS/OpenHands workflows, and GitHub policy. No Hakim speech service is part of this path.

## Memory and context isolation

Hermes keeps personal memory and conversation history. M_P_A adds durable project-scoped memory in PostgreSQL; the API always scopes reads/writes to the selected project ID. Intiligence evidence remains in its own store, and DBOS workflow state and task events form the execution history. Project memories are exposed to Hermes and the live voice toolset without merging project scopes.

Run a provider smoke test with `python scripts/smoke_research_mcp.py "your research query"` from the Hermes MCP Bridge virtual environment. This verifies Exa and Firecrawl tool discovery, search, and a Firecrawl scrape.

See [voice and observability integrations](docs/VOICE_AND_OBSERVABILITY.md) for GPT-Live setup, the trusted Hermes sideband, LangSmith OTLP tracing, and the coding-task test gate.

See [OpenRouter and factory setup](docs/OPENROUTER_AND_FACTORY.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/AGENT_OPERATING_MODEL.md](docs/AGENT_OPERATING_MODEL.md), and [docs/RESEARCH_AND_AGENT_RUNBOOK.md](docs/RESEARCH_AND_AGENT_RUNBOOK.md) for trust boundaries, memory policy, research workflow, and execution decisions.

See [Kaggle + Hugging Face runtime](docs/KAGGLE_HUGGINGFACE_RUNTIME.md) for private GPU notebook management, HF Inference Providers, private Buckets, token scopes, and artifact-handling rules.

## Current boundaries

- Docker MCP Gateway lifecycle management is cloned but not yet enabled; the custom M_P_A MCP Bridge is the current narrow policy broker.
- Approval/resume UI for OpenHands confirmation requests is not yet complete; the worker fails closed rather than approving automatically.
- Hermes Helmet is cloned at ../software-factory/Hermes-Helmet and its six bundled skills are installed in the persistent Hermes home. Its autonomous worker is not enabled yet: it needs a separate GitHub worker identity and the OpenRouter key.
- The task worker's GitHub App PR broker is implemented; activation requires App ID, installation ID, private key, and installation access to the target repositories. Do not place a personal access token in the worker environment.
- Mem0 remains deferred until Hermes native memory plus project-scoped PostgreSQL memory have been measured.
