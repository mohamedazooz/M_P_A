# Live Conversation: Text, Voice, and Work

## Interaction paths

M_P_A has two primary mediated conversation paths:

- **Text chat** — browser session to the Control Plane, then Hermes API Server. Hermes can discover projects and start/inspect/cancel durable coding tasks through the authenticated M_P_A MCP bridge.
- **Live voice** — the browser keeps a microphone open and sends locally VAD-gated PCM16 frames over an authenticated same-origin WebSocket. The Control Plane proxies frames to Hakim's Arabic STT stream; final transcripts start Hermes runs, whose sentence deltas are spoken through Hakim TTS. The browser can interrupt playback and cancel the active Hermes run.

The browser never receives the Hakim API key, permanent OpenAI API key, Hermes API server key, Control Plane service token, OpenHands API key, or GitHub credentials.

## Live voice execution

The browser does not run a separate voice-agent tool list. Every completed speech turn is passed into the primary Hermes API/runtime, so the active Hermes profile, model role, skills, M_P_A MCP bridge, project-scoped memory, and DBOS/OpenHands coding workflows remain the same as text chat. Project selection and ambiguity handling are therefore governed by Hermes and the existing Control Plane policies, not by a second voice agent.

## Durable coding path

1. The Control Plane creates a task row and a `task.created` event in PostgreSQL.
2. An idempotent workflow request is sent to the Task Worker dispatcher.
3. DBOS records the workflow and schedules the coding activity.
4. The worker checks out a registered GitHub repository under the shared projects root; private repositories use a short-lived installation token from the GitHub App.
5. OpenHands Agent Server creates a Docker-isolated conversation and a separate Git worktree at the selected base commit.
6. The worker heartbeats to DBOS, polls OpenHands execution status, and records task progress events.
7. On completion, it saves a result artifact, attempts GitHub branch/PR publication through a short-lived GitHub App installation token, and persists the final task result in PostgreSQL. If App credentials are absent or the PR operation fails, the coding artifact still completes and the PR failure is reported separately.
8. The UI streams task events with Server-Sent Events; Hermes can query recent events through MCP.

The coding worker runs one task at a time by default on the 2 vCPU / 4 GB target. It creates a branch and PR only through the scoped GitHub App broker when configured; it never merges.

## Approval and cancellation

- User cancellation is routed through the Control Plane to DBOS; a running OpenHands conversation receives an interrupt request.
- OpenHands confirmation states are reported as `task.awaiting_approval` and are not treated as successful completion.
- The interactive approval/resume bridge is not implemented yet. Until it is, an unexpected confirmation state stops the coding activity with an explicit failure rather than silently proceeding.
- GitHub branch/PR publication is implemented through a repository-scoped GitHub App. Merge permission is intentionally not used.

## Telegram and other messaging

Hermes' messaging gateway owns Telegram and its other supported channels. `TELEGRAM_ALLOWED_USERS` is deny-by-default when empty. Telegram user linking to the M_P_A owner identity is not implemented yet; the allowlist is only a channel access gate.

## Current limitations

- GitHub App installation and credentials are required for private repository cloning and PR publication; personal access tokens must not be placed in agent containers or repository URLs.
- Task results are stored as artifacts and database records. PR creation is connected but remains inactive until GitHub App credentials are configured. Merge remains disabled.
- Exa, Firecrawl, and Playwright MCP are configured; Playwright browser-action smoke tests remain pending. Intiligence is optional, and Docker MCP Gateway lifecycle integration remains staged.
