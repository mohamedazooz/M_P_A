# M_P_A Agent Implementation TODO

Updated: 2026-11-29

## Completed and verified

- [x] Review current Exa, Firecrawl, Hermes MCP, and GPT-Live session/delegation documentation.
- [x] Connect Exa MCP directly to Hermes using the hosted Streamable HTTP endpoint.
- [x] Connect Firecrawl MCP directly to Hermes using the keyless hosted endpoint.
- [x] Limit the default Firecrawl tool surface to search, scrape, and parse; document that full recursive crawl/map requires credentials.
- [x] Configure Hermes and Playwright outbound traffic through the restricted Squid egress proxy.
- [x] Mark remote research/browser MCP servers as untrusted in Hermes configuration.
- [x] Make Intiligence an optional evidence profile, not a dependency of the default assistant or M_P_A MCP Bridge.
- [x] Remove the obsolete Intiligence-bound search/crawl registration from the M_P_A MCP Bridge.
- [x] Add a repeatable provider smoke script at scripts/smoke_research_mcp.py.
- [x] Execute real Exa search, Firecrawl search, and a three-page bounded same-host crawl; all passed from the host and from a container on the exact Hermes research network through the Squid proxy.
- [x] Update research, crawling, coding, and test-release Hermes skills with source verification, memory isolation, and safe execution rules.
- [x] Update the operating model, research runbook, and README.
- [x] Build the interactive HTML5/SVG 2D topology with selectable component details.
- [x] Connect the GPT-Live sideband to the existing Hermes run gateway so delegated research and implementation results return to the live voice conversation.
- [x] Use the native GPT-Live 1.2 WebRTC session endpoint, Yomna Egyptian feminine voice, client delegation, and a server-side sideband connection.
- [x] Upgrade React to 19.3.1, Vite to 8.4.0, @vitejs/plugin-react to 6.3.0, and React type packages to current versions. TypeScript 6.3.0 was advertised by registry metadata but could not be installed (ETARGET), so keep the last installable TypeScript 5.9.3.
- [x] Keep OPENAI_API_KEY server-side for GPT-Live session creation and use the selected Hermes model role for backend reasoning; never send the permanent key to the browser.
- [x] Validate Hermes MCP YAML and the exact seven tools exposed by the M_P_A MCP Bridge.
- [x] Validate Compose configuration using .env.example (without starting services or reading local secrets).
- [x] Build the task-worker, final M_P_A MCP Bridge, Control Plane, web UI, research egress proxy, and optional Intiligence images successfully.
- [x] Resolve an actual Docker subnet collision with the existing Intiligence clone: move M_P_A research_internal from 172.30.0.0/24 to 172.28.0.0/24 and keep the proxy config inside the M_P_A repository.
- [x] Run the Squid proxy through the Compose network: public HTTPS request returned 200; a request to the cloud metadata IP was blocked with 403.
- [x] Run the built HTML5 web container with a temporary upstream DNS alias; the UI returned HTTP 200 and the expected HTML root.
- [x] Import the final Control Plane, MCP Bridge, and task-worker images; verify all seven M_P_A MCP Bridge tools are registered.
- [x] Final local validation: web production build passed, npm audit reported 0 vulnerabilities, 4 MCP Bridge tests passed, 8 Control Plane tests passed, 1 Task Worker test passed, Python compileall passed, Compose config validated, and the Exa/Firecrawl smoke test passed.

- [x] Add a mandatory PR test gate: MPA_TEST_COMMAND runs in the task worktree before pull-request publication; a failing test refuses the PR and fails the task closed.
- [x] Add the full-pipeline-planner Hermes skill for one-prompt research, measurable decomposition, durable sequential execution, and claim-by-claim verification.
- [x] Add the factory-personas skill with Roo Code custom-mode definitions for five least-privilege software-factory personas.
- [x] Surface task.tests_passed / task.tests_failed in the web UI status pill, transcript notices, and event stream; production build passed.
- [x] Add a minimal ruff correctness baseline (E9/F63/F7/F82/F401) with a repo-root ruff.toml, auto-fix the two unused imports it found, and enforce it in CI as a lint job.
- [x] Add scripts/mpa_client.py: a CLI SDK for the control plane (status, projects, create-project, task with --wait, tasks, task-events SSE, cancel, memory) usable from scripts or the Telegram dashboard.
- [x] Add scripts/smoke_scraping.py: direct httpx scrape plus Firecrawl MCP scrape probe for validating the scraping runtime against a given URL.
- [x] Add infra/compose.hardened.yaml: an opt-in docker-socket-proxy overlay that removes the direct /var/run/docker.sock mount from the openhands agent server (OpenHands issue #14902) and routes it through DOCKER_HOST=tcp://docker-socket-proxy:2375.
- [x] Write docs/PROJECT_AND_TASK_MANAGEMENT.md: durable-queue management, DBOS fork_workflow recovery, Langfuse follow-up loops, TASKS.md pattern, Telegram chat discipline, and the morning review routine.
- [x] Add scripts/check_env.py: validate a local .env against the compose file per profile (required vars, quote/whitespace value sanity, argon2 hash format) without printing secrets.
- [x] Validate the owner .env against the assistant and observability profiles: corrected the quoted owner password hash and a trailing-space base URL, generated LANGFUSE_NEXTAUTH_SECRET and LANGFUSE_SALT_ENCRYPTION_KEY, and confirmed the argon2 hash parses; only the vps-profile variables (MPA_DOMAIN, MPA_BACKUPS_HOST_ROOT) remain unset until VPS deployment.
- [x] Add list_coding_tasks to the M_P_A MCP Bridge so the master agent can see existing work before spawning sub-tasks; bridge tests 4 -> 6.
- [x] Add the master-orchestrator Hermes skill: board inspection, decomposition with acceptance checks, self-contained per-persona sub-prompts, durable sub-task spawning, evidence-based monitoring, and memory-persisted plans.

## Dashboard and sessions gaps

- [x] Web UI task list panel: a Task board panel now renders the 30 most recent durable tasks with status pills, project slugs, and IDs; clicking a row loads its history and event stream, and the board auto-refreshes every 30 seconds.
- [ ] Web UI sub-task tree view: parent plan -> spawned task IDs mapping (persisted via save_project_memory tag master-plan) is visible only through the project memory panel; a dedicated orchestration tree view is still open.
- [x] Multi-session support (v1): a durable ChatSession entity in the control plane (create/list/rename/archive/delete with auth + CSRF), a sessions sidebar in the web UI, and the active session ID forwarded to Hermes runs (session_id was already accepted by HermesRunRequest).
- [x] Per-session transcript persistence across browser reloads: a durable ChatMessage entity (role/content/run_id with server-side run dedupe), GET/POST /v1/sessions/{id}/messages, the Hermes run start auto-persists the user prompt for backend sessions, the web UI creates backend-backed sessions, restores the transcript when switching sessions, and appends the assistant final answer on run completion; local-only sessions still fall back gracefully when the API is unreachable.
- [x] Single-bot Telegram notifier: Hermes is the only inbound receiver for chat/voice/files/commands; the task-worker notifier uses the same TELEGRAM_BOT_TOKEN for outbound status/incident messages only, and never polls or registers a webhook. Alert links deep-link to the matching task in the Mini App.
- [ ] Langfuse link surface: task records do not carry the Hermes trace ID, so the UI cannot deep-link a task to its Langfuse trace. (Hermes returns only run_id; an exact trace link requires exposing the trace ID from the Hermes gateway API or reading it from the task-worker's own OTel spans.)
- [x] Owner login rate limiting: an in-process sliding-window limiter (10 attempts / 5 minutes per client IP, honoring X-Forwarded-For, 429 + Retry-After) guards /v1/auth/login and /v1/auth/telegram.
- [x] Optional digest pinning: scripts/pin_image_digests.sh captures multi-arch index digests for the postgres/db-backup/caddy/docker-socket-proxy/langfuse images into infra/compose.digests.yaml; the automated deploy includes that file when present.
- [ ] Verify one real Telegram bot end to end: Hermes receives a message, the outbound notifier posts a task alert, and its Mini App link opens the matching task.
- [x] Eliminate 409 Conflict hazard: only Hermes consumes inbound Telegram updates; the M_P_A notifier is outbound-only and shares the same bot token without getUpdates/webhook calls.

## Remaining end-to-end checks

- [ ] Start the assistant stack and verify Hermes itself discovers Exa, Firecrawl, Playwright, and M_P_A Bridge tools at runtime.
- [ ] Verify owner login, project selection, project-memory isolation, and browser session restoration.
- [ ] Verify GPT-Live 1.2 end-to-end with an owner OpenAI key: Yomna audio, transcript deltas, interruption, sideband delegation, Hermes tool handoff, and session teardown.
- [ ] Verify Hermes LLM inference using the configured provider key.
- [ ] Verify one real DBOS/PostgreSQL/OpenHands coding task, isolated worktree creation, test execution, artifacts, cancellation, and restart recovery.
- [ ] Verify Telegram gateway with an actual bot token and an explicit allowlist.
- [ ] Verify Langfuse traces appear for Hermes LLM calls and MCP tool calls with the self-hosted observability profile.
- [ ] Verify the vps profile on a real host: Caddy TLS issuance, web/control-plane routing, and a first db-backup dump plus restore drill.
- [ ] Configure MPA_TEST_COMMAND per project toolchain and verify a failing test genuinely blocks pull-request publication.
- [ ] Verify the full-pipeline-planner skill end to end: one prompt to researched subtasks, persisted plan, sequential PRs, and verified reports.
- [ ] Verify the hardened overlay on a real host: confirm the openhands agent server honors DOCKER_HOST through the socket proxy and enable the narrowest extra proxy permission if an API call is blocked.
- [x] VPS plan targets the existing shared host/domain: nginx stays the edge; M_P_A UI uses loopback-only upstreams, Telegram uses Hermes long polling (no inbound webhook path), scripts/vps_bootstrap.sh prepares the host, and the backups profile remains separate.
- [ ] Verify the scraping runtime end to end with scripts/smoke_scraping.py against a live URL, and the SDK against a running control plane via scripts/mpa_client.py.
- [ ] Run browser-level end-to-end tests against the started UI and authenticated API.

## External prerequisites / blockers

- [ ] The local .env file is absent. Full-stack startup is intentionally blocked until the owner creates it from .env.example and sets distinct service secrets.
- [ ] Telegram identity-to-owner linking is not implemented; the allowlist is a channel gate only, so keep TELEGRAM_ALLOWED_USERS limited to trusted user IDs. TELEGRAM_HOME_CHANNEL selects where outbound notifier messages are delivered.
- [ ] Langfuse plugin installation inside the Hermes container requires the observability profile and project keys in the UI.
- [ ] OPENAI_API_KEY is required on the server for native GPT-Live voice. OPENAI_LIVE_MODEL defaults to gpt-live-1.2 and OPENAI_LIVE_VOICE defaults to yomna; no separate speech-provider key is needed.
- [ ] OPENHANDS_LLM_API_KEY (or a separately configured supported provider) is required for actual OpenHands coding execution.
- [ ] Telegram is optional; it requires TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_USERS. Set TELEGRAM_HOME_CHANNEL for a group or non-DM destination; a single allowed user ID can be used as the private-chat fallback.
- [ ] The OpenHands confirmation approval/resume UI remains a known limitation; the worker fails closed rather than approving automatically.
- [ ] Private GitHub repository access still requires the planned GitHub App installation-token broker.

## Release policy

Do not call the stack production-ready until all end-to-end checks above pass. Do not push, open a new PR, merge, or deploy without explicit authorization. Keep the current branch isolated and report every blocked test separately from a passed test.
