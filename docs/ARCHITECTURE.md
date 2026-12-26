# Architecture

M_P_A is a local-first personal AI agent and software factory. The browser talks to a FastAPI Control Plane; the Control Plane coordinates Hermes, OpenHands, the research MCP services, and durable coding tasks.

## Runtime components

| Component | Responsibility | Trust boundary |
|---|---|---|
| Web UI | Owner dashboard, task/event views, native GPT-Live 1.2 WebRTC client | Browser; no permanent provider or service secrets |
| Control Plane | Owner sessions, project/task APIs, event persistence, service orchestration | Authenticated API; internal network |
| PostgreSQL application DB | Projects, tasks, task events, owner/session data | Persistent application data |
| DBOS | Durable workflow execution, step recovery, retries, cancellation | Separate DBOS system schema in PostgreSQL |
| Task Worker | Isolated worktree preparation, OpenHands lifecycle, artifact persistence | Internal service; bounded concurrency |
| Hermes | Long-running personal-agent runtime and tool/skill orchestration | Container with restricted egress and mounted skills |
| OpenHands | Coding agent runtime for repository work | Isolated workspace; scoped credentials |
| MCP services | Research, browser, and supporting tools | Explicit tool allowlists and egress controls |

## Durable coding-task flow

1. Owner submits a task through the authenticated Web UI.
2. Control Plane persists the project/task record and a stable workflow ID.
3. Control Plane dispatches that ID to the internal Task Worker.
4. DBOS persists workflow and step state in PostgreSQL; steps prepare the worktree, start OpenHands, wait for completion, and collect artifacts.
5. Worker reports lifecycle events to the Control Plane; the UI reads persisted task/event state.
6. Cancellation is forwarded to DBOS and reflected as a task event.

DBOS replaces the earlier Temporal proposal. No Temporal Cloud account, Redis queue, or payment card is required for the local Compose stack.

## Security principles

- Browser authentication uses an HTTP-only owner session and CSRF protection for writes.
- Internal service calls use a separate bearer token.
- Provider credentials remain server-side and are not returned to the browser.
- Research egress is routed through the dedicated proxy; internal service names are excluded from proxying.
- Worker and agent containers use mounted workspace/artifact directories and bounded resources.
- `.env`, credentials, generated artifacts, and local worktrees are not committed.

## Deployment shape

The supported local stack is Docker Compose with PostgreSQL and the application services. DBOS uses the PostgreSQL system schema for durable workflow state. The worker defaults to concurrency 1 to fit a modest 2 vCPU / 4 GB server; raise it only after resource and provider-rate testing.
