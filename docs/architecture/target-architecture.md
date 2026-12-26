# Target Architecture

## Design decisions

- **Hermes is the primary Personal Agent runtime.** It owns the everyday conversation, messaging channels, skills, and its native persistent memory.
- **DBOS owns durable task execution.** Long-running coding jobs are not represented as a fragile in-memory chat loop.
- **OpenHands is the coding execution engine.** Each task runs in its own Docker conversation and Git worktree.
- **The M_P_A Control Plane is the policy and state boundary.** It owns project registration, task lifecycle, GPT-Live WebRTC session creation, server-side sideband delegation, and the task event log.
- **MCP is the integration contract.** Hermes receives a narrow bridge to M_P_A operations; research and browser tools will be attached through separate governed adapters.
- **The 2 vCPU / 4 GB server is a control plane, not a local-model host.** Use hosted model APIs and one concurrent coding task. Use an external DBOS endpoint for production.
- **No automatic GitHub push or merge.** The intended path is task → isolated worktree → tests → artifact → review → separately approved PR.

## Runtime map

```text
Browser Chat / WebRTC Voice ───────────────┐
Telegram / Discord / Slack ────────────────┤
                                           v
                                    Hermes Agent
                                           |
                         M_P_A MCP Bridge (scoped token)
                                           |
                                           v
                                   M_P_A Control Plane
                                   /       |        \
                                  /        |         \
                           PostgreSQL  GPT-Live   Task API
                                      Session Broker   |
                                          |            |
                                   Hermes Sideband    |
                                                     v
                                              Task Dispatcher
                                                     |
                                                  DBOS
                                                     |
                                               Task Worker
                                                     |
                                          OpenHands Agent Server
                                                     |
                                      Per-task Docker + Git Worktree
                                                     |
                                          Result Artifact + Events

Research: Intiligence MCP ── planned adapter
Browser: Playwright MCP ─── planned isolated adapter
Tool lifecycle: Docker MCP Gateway ─ planned policy integration
```

## Responsibilities

### Hermes Agent

- Primary natural-language interface.
- Telegram and other supported messaging channels.
- Skills and native persistent memory.
- General research, planning, and conversational delegation.
- Calls M_P_A task tools through the dedicated MCP bridge.

Hermes is not the source of truth for task state. PostgreSQL and DBOS are.

### M_P_A Control Plane

- Owner login and CSRF-protected browser writes.
- Project registry and project-scoped task records.
- Idempotent task creation and lifecycle event storage.
- GPT-Live WebRTC SDP negotiation; the permanent OpenAI API key remains server-side, with a trusted sideband connection for Hermes delegation.
- Hermes API proxy and task API.
- Internal service-token authentication.

### Hermes MCP Bridge

Exposes only:
- `list_projects`
- `create_coding_task`
- `get_coding_task`
- `get_coding_task_events`
- `cancel_coding_task`

Hermes receives a dedicated MCP token. The bridge holds the broader Control Plane service token.

### DBOS Task Worker

- Starts workflows with deterministic IDs.
- Heartbeats long-running activities.
- Retries after worker restarts using stored OpenHands conversation IDs.
- Limits coding concurrency to one task on the target VPS.
- Reports progress, completion, failure, and cancellation to the Control Plane.

### OpenHands Agent Server

- Trusted service that owns the Docker socket.
- Creates one Docker conversation per task.
- Uses a Git worktree rooted at the task's selected base commit.
- Applies per-conversation CPU, memory, and PID limits.
- Does not expose a public host port.
- Does not provide the Docker socket to the coding container.

### Data and memory

PostgreSQL currently stores project records, task records, idempotency keys, and task events. Hermes' native memory remains the primary assistant memory.

The planned memory layers are:
- Personal memory — stable user preferences and operating rules.
- Project memory — architecture, decisions, constraints, and project-specific facts.
- Session memory — current conversation and active task context.
- Knowledge/evidence — research claims, source references, and provenance.
- Execution memory — commands, tests, results, failures, and task history.
- Skills — reusable procedures with explicit scope and versioning.

Project-scoped memory retrieval, evidence capsules, embeddings, and pgvector are not yet connected. They should be added only with explicit project filters and cross-project access rules.

## Live interaction

- Text chat routes through Hermes.
- Live voice uses native GPT-Live 1.2 over WebRTC with the Yomna feminine Egyptian Arabic voice. The server-side sideband routes delegated research, memory, MCP, and coding tasks through Hermes.
- GPT-Live owns voice turn-taking, live captions, and interruption. Client delegations are correlated with transcript timestamps and routed through the existing Hermes/M_P_A task policy.
- Task events stream to the browser over SSE.
- Terminal task results can be sent back into the live voice conversation for spoken follow-up.
- Telegram uses Hermes' channel gateway; identity linking to the browser owner session remains future work.

## Deployment profile

Target VPS: 2 vCPU / 4 GB RAM.

- Hosted LLM APIs; no local model server.
- PostgreSQL with a bounded memory budget.
- Hermes and Control Plane remain always on.
- One DBOS worker activity at a time.
- OpenHands conversation containers capped at 1 GB RAM and 0.5 CPU by default.
- DBOS runs inside the task-worker process and stores workflow checkpoints in the existing PostgreSQL database (dbos schema).
- Persistent project and artifact directories on disk.

## Implemented in this repository

- Hermes as the selected primary runtime.
- Owner-authenticated Control Plane and PostgreSQL project/task registry.
- Durable task API with idempotency, status, task events, and SSE.
- DBOS dispatcher/worker service and OpenHands Agent Server adapter.
- Isolated OpenHands conversation/worktree request with resource limits.
- Hermes MCP bridge for task management.
- GPT-Live 1.2 session broker, Yomna voice configuration, and trusted server-side Hermes sideband delegation.
- Initial project seeds for `mpa` and `solana-hft`.

## Not yet production-complete

- Approval/resume UI for OpenHands confirmation states.
- GitHub App broker for private repositories.
- Branch/PR creation and merge approval workflow.
- Intiligence MCP connection and evidence-backed research UI.
- Docker MCP Gateway and Playwright MCP policy integration.
- Full project-scoped memory and pgvector retrieval.
- Telegram identity linking and unified conversation/task context.
- DBOS/PostgreSQL backup and restore, workflow versioning, and crash-recovery drills.
- Network egress policy, disk quotas, artifact janitor, and full tool audit trail.

These are implementation slices, not reasons to install additional agent runtimes. Hermes remains the selected primary runtime; DBOS and OpenHands have separate responsibilities.
