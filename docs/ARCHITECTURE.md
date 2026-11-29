# Architecture and trust boundaries

## Runtime roles

| Component | Responsibility | Trust boundary |
|---|---|---|
| Hermes | Primary conversation, messaging, native personal memory, skills | Trusted agent runtime; no host project mount |
| Realtime browser client | Full-duplex voice and live text | Receives only a short-lived Realtime client secret |
| Control Plane | Owner session, CSRF, project registry, project memory, task APIs | Owns identity and authorization |
| Hermes MCP Bridge | Narrow project/memory/task tools | Dedicated bearer token; no arbitrary shell or GitHub-write tools |
| Intiligence MCP | Research acquisition, evidence and claims | Private network; outbound HTTP only through restricted Squid proxy |
| Playwright MCP | Browser automation | Headless container, internal network, public-web egress through Squid |
| Temporal | Durable workflow history, retries, heartbeats, cancellation | Workflow service; no model or GitHub credentials |
| Task Worker | Coordinates repository preparation and OpenHands | Service token + OpenHands session key |
| OpenHands | Coding agent in isolated Docker worktrees | Agent conversations run in Docker; no host credentials or push permission |

## Memory scopes

- **Personal memory:** Hermes native memory, not copied into project stores.
- **Project memory:** Postgres rows keyed by project ID; APIs resolve the project first and filter by its ID. Search is project-local. PostgreSQL uses a GIN full-text index; SQLite tests use a bounded title/content fallback.
- **Conversation/session:** Hermes conversation history and Realtime session state.
- **Research evidence:** Intiligence source/evidence/claim stores, kept separate from project notes.
- **Execution history:** Temporal workflow history plus M_P_A task and task-event rows.
- **Skills:** Hermes skills and skill metadata.

Project memory is not automatically shared across projects. The agent must name the project scope when searching or saving.

## Coding task lifecycle

1. Validate project slug and user/session authorization.
2. Resolve the registered GitHub URL and requested/default base commit.
3. Create or refresh a clone under the projects root; reject path escapes and origin mismatches.
4. Start an OpenHands conversation using a separate Docker runtime and Git worktree.
5. Temporal heartbeats preserve the activity phase, base commit, and OpenHands conversation ID for recovery.
6. Capture final response, diff, changed-file metadata, and artifact JSON.
7. Append progress/terminal events to Postgres and stream them to the UI.
8. Do not push, create PRs, or merge from the worker. Those remain explicit review/approval steps.

The worker currently runs one coding activity concurrently on the 2 vCPU / 4 GB target. This is intentionally conservative.

## Live voice and messaging

The browser authenticates with an owner session and CSRF token. The Control Plane creates a short-lived Realtime client secret and returns it to the browser; the permanent provider key never leaves the server. WebRTC connects directly to Realtime. Tool calls return through authenticated M_P_A APIs, and long-running coding work is handed to Temporal/OpenHands.

Hermes is configured with:
- M_P_A MCP Bridge for project registry, project-scoped memory, and durable coding tasks;
- Intiligence MCP for research/evidence tools;
- Playwright MCP for headless browser work.

Telegram is enabled only when a bot token and explicit allowed-user IDs are supplied. GATEWAY_ALLOW_ALL_USERS remains false.

## Deferred integrations

- Docker MCP Gateway lifecycle management: the custom M_P_A MCP Bridge currently provides the narrow policy boundary. Docker MCP Gateway is cloned for a later governed server lifecycle integration; do not mount the Docker socket into Hermes.
- LangGraph: use only for a bounded research/planning subflow if/when it adds value; it is not another primary runtime.
- Mem0: deferred until Hermes native memory + project memory retrieval has measured quality and recall gaps.
- Goose: cloned as source/reference only; OpenHands is the selected coding execution runtime.
- Approval handoff for OpenHands confirmation requests: worker fails closed and reports the approval state; interactive approve/resume is not yet enabled.
- Private GitHub repositories: require a GitHub App installation-token broker; no personal access token is injected into coding containers.

## Realtime API references

- Client secrets: https://developers.openai.com/api/reference/resources/realtime/subresources/client_secrets/methods/create
- Realtime WebRTC flow: https://developers.openai.com/api/docs/guides/realtime
