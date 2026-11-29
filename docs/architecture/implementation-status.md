# M_P_A implementation status

Updated: 2026-11-29

## Implemented

- FastAPI Control Plane with owner authentication, CSRF protection, project registry, durable task APIs, task event streaming, and Realtime client-secret broker.
- PostgreSQL project-scoped memory and task/event persistence.
- Authenticated M_P_A MCP Bridge exposing seven project, memory, and coding-task tools.
- Hermes Agent configured as the primary personal agent with the M_P_A bridge, Exa MCP, Firecrawl MCP, Playwright MCP, and optional Intiligence evidence service.
- Exa and Firecrawl connected as independent hosted MCP providers; web research does not depend on Intiligence.
- Restricted Squid egress proxy with private/special-use destination blocking. M_P_A research network moved to 172.28.0.0/24 to avoid collision with an existing local Intiligence Docker network.
- DBOS durable workflows and queues backed by the existing PostgreSQL database; OpenHands executes coding tasks in isolated worktrees with one active worker as the default small-host limit.
- WebRTC Realtime voice credential broker using ephemeral client secrets; permanent provider key remains server-side.
- HTML5 web UI with text chat, Realtime voice, streamed task/run events, and interactive SVG 2D architecture map.
- Hermes terminal run results are forwarded into the active Realtime conversation for spoken follow-up.
- Research, crawling, coding, and test/release Hermes skills plus operating and research runbooks.

## Local verification — 2026-11-29

- Web TypeScript check and Vite 8.4.0 production build: passed.
- npm audit: 0 vulnerabilities.
- Control Plane tests: 8 passed.
- Hermes MCP Bridge tests: 4 passed.
- Task Worker tests: 1 passed.
- Python compileall: passed.
- Hermes MCP configuration YAML: parsed; Exa, Firecrawl, Playwright configured; Intiligence disabled by default.
- Exa MCP: tool discovery and real web search passed from the host and from a container on the exact Hermes research network.
- Firecrawl MCP: tool discovery, real web search, and a three-page bounded same-host crawl of official OpenAI documentation passed from the host and through the Hermes research proxy.
- Research egress proxy: public HTTPS returned 200; private cloud metadata destination blocked with HTTP 403.
- Web UI container: HTTP 200 and expected HTML application root.
- Control Plane, MCP Bridge, Task Worker, Web UI, egress proxy, and optional Intiligence images: built successfully.
- Control Plane, MCP Bridge, and Task Worker image import smoke tests: passed; seven MCP Bridge tools registered.
- Docker Compose configuration: passed using .env.example without reading or creating local secrets.

## Not yet validated end-to-end

- Full assistant Compose startup and Hermes runtime discovery of all remote MCP tools.
- Owner login, project selection, memory isolation, and session restoration against a running stack.
- Live full-duplex Realtime call, audio interruption, tool handoff, and spoken Hermes completion.
- Actual Hermes LLM inference with the user's provider credentials.
- DBOS runtime and PostgreSQL schema are live and healthy; full OpenHands coding-task, artifact, cancellation, and restart-recovery tests remain pending.
- Telegram identity and allowlist with a real bot token.
- Browser-level end-to-end tests against the authenticated, running stack.

## Known implementation gaps

- OpenHands confirmation approval/resume API and UI; the worker fails closed rather than approving automatically.
- Private GitHub repository access via a GitHub App installation-token broker.
- GitHub branch/PR broker and separate merge approval.
- Live Playwright runtime discovery and browser action tests.
- DBOS/PostgreSQL crash-recovery and backup/restore drills.
- Disk quotas, artifact janitor, and production observability/alerting.

## Safety

No local .env file was created or inspected. No API keys, passwords, wallet keys, SSH keys, or browser profiles were read or copied. The worker does not push or merge. PR #1 remains open and unmerged; no merge or deployment has occurred.
