# Live Conversation: Text, Voice, and Work

## Interaction paths

M_P_A currently has two mediated conversation paths:

- **Text chat** — browser session to the Control Plane, then Hermes API Server. Hermes can discover projects and start/inspect/cancel durable coding tasks through the authenticated M_P_A MCP bridge.
- **Live voice** — browser requests a short-lived Realtime client secret from the Control Plane, connects over WebRTC, and handles function calls in the authenticated web client.

The browser never receives the permanent OpenAI API key, Hermes API server key, Control Plane service token, OpenHands API key, or GitHub credentials.

## Live voice tools

The Realtime session exposes:

- `delegate_to_hermes` for general research, planning, and conversation
- `list_projects` to discover registered project slugs
- `start_coding_task` for durable repository changes
- `get_coding_task` to inspect status/result
- `cancel_coding_task` to request cancellation
- Hermes run status and stop tools for short-lived Hermes executions

The selected project slug may be passed into the Realtime session. Otherwise the assistant must discover projects and ask when the target is ambiguous.

## Durable coding path

1. The Control Plane creates a task row and a `task.created` event in PostgreSQL.
2. An idempotent workflow request is sent to the Task Worker dispatcher.
3. Temporal records the workflow and schedules the coding activity.
4. The worker checks out a registered public GitHub repository under the shared projects root.
5. OpenHands Agent Server creates a Docker-isolated conversation and a separate Git worktree at the selected base commit.
6. The worker heartbeats to Temporal, polls OpenHands execution status, and records task progress events.
7. On completion, it saves a result artifact and persists the final task result in PostgreSQL.
8. The UI streams task events with Server-Sent Events; Hermes can query recent events through MCP.

The coding worker runs one task at a time by default on the 2 vCPU / 4 GB target. It does not push, open PRs, or merge.

## Approval and cancellation

- User cancellation is routed through the Control Plane to Temporal; a running OpenHands conversation receives an interrupt request.
- OpenHands confirmation states are reported as `task.awaiting_approval` and are not treated as successful completion.
- The interactive approval/resume bridge is not implemented yet. Until it is, an unexpected confirmation state stops the coding activity with an explicit failure rather than silently proceeding.
- GitHub write/PR and merge permissions remain separate future capabilities.

## Telegram and other messaging

Hermes' messaging gateway owns Telegram and its other supported channels. `TELEGRAM_ALLOWED_USERS` is deny-by-default when empty. Telegram user linking to the M_P_A owner identity is not implemented yet; the allowlist is only a channel access gate.

## Current limitations

- The task worker clones public GitHub repositories. Private repository support requires a GitHub App installation-token broker; personal access tokens must not be placed in agent containers or repository URLs.
- Task results are stored as artifacts and database records. The PR creation and merge workflow is not yet connected.
- Intiligence MCP, Docker MCP Gateway, and Playwright MCP are staged for later integration.
