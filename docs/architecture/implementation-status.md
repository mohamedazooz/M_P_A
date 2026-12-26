# M_P_A implementation status

Updated: 2026-11-29

## Implemented

- FastAPI Control Plane with owner authentication, CSRF protection, project registry, durable task APIs, task event streaming, and GPT-Live WebRTC session broker.
- PostgreSQL project-scoped memory and task/event persistence.
- Authenticated M_P_A MCP Bridge exposing seven project, memory, and coding-task tools.
- Hermes Agent configured as the primary personal agent with the M_P_A bridge, Exa MCP, Firecrawl MCP, Playwright MCP, and optional Intiligence evidence service.
- Exa and Firecrawl connected as independent hosted MCP providers; web research does not depend on Intiligence.
- Restricted Squid egress proxy with private/special-use destination blocking. M_P_A research network moved to 172.28.0.0/24 to avoid collision with an existing local Intiligence Docker network.
- DBOS durable workflows and queues backed by the existing PostgreSQL database; OpenHands executes coding tasks in isolated worktrees with one active worker as the default small-host limit.
- OpenRouter Particle-1 free for Hermes and OpenHands; data-collection-deny routing is configured and no alternate/paid fallback is enabled.
- GitHub App PR broker with short-lived installation tokens, repository-scoped permissions, changed-file validation, branch creation, and PR creation; no merge.
- Native GPT-Live 1.2 full-duplex voice path using the yomna feminine Egyptian Arabic voice, WebRTC media, transcript deltas, and live interruption. A trusted sideband connection delegates backend work to Hermes; the permanent OpenAI key never reaches the browser.
- The primary voice path uses the native GPT-Live session API; no separate STT/TTS service is required. The ElevenLabs token route remains a separate optional integration and is not used by the default Voice Mini App.
- HTML5 web UI with text chat, GPT-Live voice, streamed task/run events, interactive SVG 2D architecture map, and authenticated 20-second service/model/GitHub readiness probes.
- Voice transcripts use the same Hermes runtime and active M_P_A model role as text chat.
- Research, crawling, coding, and test/release Hermes skills plus operating and research runbooks.

## Local verification — 2026-11-29

- Web TypeScript check and Vite 8.4.0 production build: passed.
- npm audit: 0 vulnerabilities.
- Control Plane tests: 9 passed.
- Hermes MCP Bridge tests: 4 passed.
- Task Worker tests: 37 passed, including GitHub path/secret validation and non-secret readiness output.
- Python compileall: passed.
- Hermes MCP configuration YAML: parsed; Exa, Firecrawl, Playwright configured; Intiligence disabled by default.
- Exa MCP: tool discovery and real web search passed from the host and from a container on the exact Hermes research network.
- Firecrawl MCP: tool discovery, real web search, and a three-page bounded same-host crawl of official OpenAI documentation passed from the host and through the Hermes research proxy.
- Research egress proxy: public HTTPS returned 200; private cloud metadata destination blocked with HTTP 403.
- Web UI container: HTTP 200 and expected HTML application root.
- Control Plane, MCP Bridge, Task Worker, Web UI, egress proxy, and optional Intiligence images: built successfully.
- Control Plane, MCP Bridge, and Task Worker image import smoke tests: passed; seven MCP Bridge tools registered.
- Docker Compose configuration: passed with the local ignored .env; no secret values were printed or committed.
- Task Worker, Control Plane, and Web UI images rebuilt; updated Control Plane, Task Worker, and Web UI containers restarted successfully.
- Authenticated system-status route exercised against the running stack: PostgreSQL, Task Worker, Hermes, OpenHands, and MCP Bridge probes all returned ok; model/GitHub/Realtime readiness correctly reported missing.

## Not yet validated end-to-end

- A cold start of every service from an empty Docker state and Hermes runtime rediscovery of all remote MCP tools.
- Owner login, project selection, memory isolation, and session restoration against a running stack.
- Live GPT-Live call with an owner OpenAI key, Yomna audio, transcript deltas, Hermes delegation, and barge-in still needs an owner-credential provider smoke test.
- Actual Hermes LLM inference with the user's provider credentials.
- DBOS runtime and PostgreSQL schema are live and healthy; a full real OpenHands coding task, artifact, cancellation, and restart-recovery test remains pending.
- Telegram identity and allowlist with a real bot token.
- Browser-level end-to-end tests against the authenticated, running stack.

## Known implementation gaps

- OpenHands confirmation approval/resume API and UI; the worker fails closed rather than approving automatically.
- End-to-end OpenRouter inference and GitHub App PR publication after local credentials are configured.
- Browser-level verification of the authenticated UI polling and 2D health strip after the updated stack restart.
- GitHub App credentials and repository installation are still required to activate and live-test branch/PR publication on the host.
- Live Playwright runtime discovery and browser action tests.
- DBOS/PostgreSQL crash-recovery and backup/restore drills.
- Disk quotas, artifact janitor, and production observability/alerting.

## Safety

The local .env remains ignored and uncommitted. It was reconstructed from already-running container configuration after a local line-ending issue; secret values were not displayed or added to Git. The worker can create a branch and PR through the GitHub App broker but never merges. No merge or production deployment was performed.
