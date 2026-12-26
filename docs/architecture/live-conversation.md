# Live Conversation: GPT-Live, Hermes, and Work

## Interaction paths

- **Text chat** — the authenticated browser session calls the Control Plane, which forwards requests to Hermes. Hermes can use the active model role, project-scoped memory, skills, MCP tools, and durable coding workflows.
- **Live voice** — the browser negotiates a native GPT-Live 1.2 WebRTC session through the Control Plane. The configured voice is yomna, a natural feminine Egyptian Arabic voice. Audio and transcript events flow over the WebRTC session; the UI displays live captions and the user can interrupt speech naturally.

The browser never receives the permanent OpenAI API key, Hermes API server key, Control Plane service token, OpenHands API key, GitHub App private key, or any provider secret.

## GPT-Live and backend delegation

The Control Plane creates the Live session using OPENAI_API_KEY and returns only the session ID and SDP answer. The permanent key stays server-side. The session uses gpt-live-1.2, OPENAI_LIVE_VOICE=yomna, and client delegation.

A trusted server-side sideband WebSocket attaches to the Live session using the permanent key. When GPT-Live emits session.delegation.created, the sideband correlates the delegation with recent input/output transcript deltas and submits the current user request to the existing Hermes run path. The run inherits the selected M_P_A mode, project slug, session context, enabled skills, model role, and existing policy controls. Verified backend results are returned to GPT-Live with session.commentary.append; internal progress can be supplied with session.thinking.append.

GPT-Live is responsible for voice conversation, turn-taking, and interruption. Hermes is responsible for current research, project memory, MCP use, task orchestration, code changes, tests, and GitHub workflows. The browser data channel cannot send client events to the model; media remains on WebRTC.

## Durable coding path

1. The Control Plane creates a task row and a task.created event in PostgreSQL.
2. An idempotent workflow request is sent to the Task Worker dispatcher.
3. DBOS records the workflow and schedules the coding activity.
4. The worker checks out a registered GitHub repository under the shared projects root; private repositories use a short-lived installation token from the GitHub App.
5. OpenHands Agent Server creates a Docker-isolated conversation and a separate Git worktree at the selected base commit.
6. The worker heartbeats to DBOS, polls OpenHands execution status, and records task progress events.
7. On completion, it saves a result artifact, attempts GitHub branch/PR publication through the scoped GitHub App broker, and persists the final task result in PostgreSQL. The worker never merges.
8. The UI streams task events with Server-Sent Events; Hermes can query recent events through the M_P_A MCP bridge.

The coding worker runs one task at a time by default on the small VPS target. GitHub branch/PR publication requires the repository-scoped GitHub App; it never merges.

## Approval and cancellation

- User cancellation is routed through the Control Plane to DBOS; a running OpenHands conversation receives an interrupt request.
- OpenHands confirmation states are not treated as successful completion. Until an approval/resume bridge is implemented, the worker fails closed.
- Merges, production deployment, destructive data operations, credential rotation, billing changes, and infrastructure/network exposure require an explicit owner decision.

## Telegram and other messaging

Hermes' messaging gateway owns Telegram and its other supported channels. TELEGRAM_ALLOWED_USERS is deny-by-default when empty. Telegram user linking to the M_P_A owner identity is not implemented yet; the allowlist is only a channel access gate.
