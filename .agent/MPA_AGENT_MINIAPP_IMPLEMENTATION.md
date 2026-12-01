# M_P_A Agent Factory + Telegram Mini App — Implementation Plan

Date: 2026-12-01
Working branch: feat/openrouter-agent-factory
Repository root: C:\\Users\\azoozz\\Projects\\M_P_A_Ecosystem\\platform

## User-selected deployment settings
- Server: existing server (do not provision another VPS).
- Domain: existing domain; preserve the current site and reverse-proxy configuration.
- Autonomy: Continuous for ordinary scoped work; keep explicit confirmation for irreversible/high-impact operations.

## Execution constraints and current state
- Preserve all existing local changes. Do not reset, checkout, stash, or overwrite the already-modified files.
- Existing web app is React 19 + TypeScript + Vite in apps/web. Extend it rather than create a second dashboard.
- Existing Control Plane, Hermes MCP bridge, DBOS, OpenHands, PostgreSQL, and Telegram bot remain the backend foundation.
- Deploy the app and always-on workers as services under Docker Compose/VPS; the browser Mini App is opened on demand and is not itself a background process.
- Keep model selection editable from the UI and persist settings server-side. Never expose provider API keys to browser code.
- Do not display hidden chain-of-thought. Show user-facing execution trace: plan, status, tool name, purpose, concise result, decisions, errors, token/cost metrics, and model-provided summary. Raw private reasoning is not an API feature and should not be fabricated.

## Single Telegram bot architecture
- Exactly one Telegram bot token. Hermes Gateway is the sole inbound update consumer for text, voice, files, commands and chat.
- The M_P_A notifier uses the same bot token for outbound-only status/incident messages; it must never call getUpdates, setWebhook, or deleteWebhook.
- Inline notification buttons open the matching M_P_A Mini App task/incident deep link. All approve/reject/retry/fix actions are executed by authenticated Control Plane endpoints from the Mini App, not by unhandled Telegram callbacks.
- One Telegram identity maps to the same owner, projects, sessions, tasks and persistent memory. PostgreSQL/Control Plane remain the source of truth.
- The Menu Button opens the existing React SPA as the Telegram Mini App after the existing HTTPS domain is verified and configured in BotFather.
## Model roles — configurable profiles, not hard-coded assumptions
- Chat: DeepSeek V4 Flash (OpenRouter model ID to be confirmed from live catalog at implementation time); low reasoning, concise answers, context trimming and conversation summarization. Alternative: openai/gpt-oss-20b for low-cost simple chat if current tool support and latency pass tests.
- Inspection/tools: GLM-5.3 (verify exact live ID, tool-calling and Hermes compatibility); alternative DeepSeek V3.2. This role reads repos/logs, uses MCP, browser and shell.
- Planning: DeepSeek V3.2 for plan decomposition and research synthesis; escalate difficult architecture plans to GLM-5.3.
- Coding: OpenRouter Auto Code router or a pinned GLM-5.3 / Qwen coding-capable model after benchmark against the actual M_P_A task suite. Keep OpenHands model independently configurable.
- Review/testing: GLM-5.3 or DeepSeek V3.2 as independent reviewer; use deterministic formatters, typecheckers, linters, unit/integration/E2E tests as the actual test authority.
- Never market any hosted model as “unrestricted” or guarantee refusal-free behavior. Model policies and provider routing vary. Select a permissive-to-the-task model where lawful and available; do not design a bypass mechanism. Verify actual endpoint and provider.
- Model IDs/prices change. Query OpenRouter catalog before pinning; record input/output $/1M, context, tool calls, vision, latency, provider availability and date.
- Budget controls: per-role token/output limits, compact tool output, summarize long histories, avoid sending full repository context repeatedly, cache stable system prompts where supported, track spend per run and project.

## Agent workflow
1. Chat request -> classify -> inspect selected project.
2. Research/inspection agent returns evidence, relevant files and risks.
3. Planner creates editable plan with ordered tasks, acceptance criteria, dependencies, estimated model/cost.
4. User receives actionable notification: Approve / Reject / Edit / choose an alternative.
5. Execution agent runs work in OpenHands worktree; progress events stream to Control Plane.
6. Reviewer runs independent diff review and security/quality checks; test runner runs commands.
7. If a test or deployment step fails, create an incident with diagnosis, options, impact, recommended choice and Retry / Fix / Ignore / Stop actions.
8. User gets final report, artifacts, diff, test evidence and PR/deployment state.
9. No merge or production deployment without explicit owner selection in the UI or Telegram. Other low-risk work may continue unattended under configured autonomy.

## Human decision UX
- Every decision card: what happened, why it matters, evidence/log excerpt, options, recommended option, estimated time/cost, consequences, and action buttons.
- States: waiting_for_owner, approved, rejected, needs_input, blocked, retrying, resolved.
- Persist every decision and action in PostgreSQL audit/event records. Telegram messages are notification surfaces, not the source of truth.
- Global autonomy default: Continuous for routine, project-scoped coding/research/testing. Always request explicit owner choice before merge, production deploy, destructive data changes, secret rotation, billing changes, or infrastructure/network exposure.

## Telegram Mini App
Use apps/web as the single responsive React app and expose it as a Telegram Main Mini App via BotFather after HTTPS deployment. Telegram official docs support Main Mini Apps and full-screen apps.
- Validate Telegram initData on the server; never trust initDataUnsafe. Exchange it for a short-lived same-origin session.
- Browser dashboard remains available outside Telegram using existing owner login.
- Responsive desktop/mobile shell, Telegram theme variables and safe-area handling.
- Pages: Overview, Chat, Projects, Agents, Tasks, Plans, Approvals, Incidents, Runs/Logs, Code Review, Models & Routing, Tools/MCP, Skills, Schedules, Costs, System/Services, Settings.
- Model page: role -> provider -> model ID -> reasoning effort -> context/output limits -> fallback; live catalog search; ping/test; save/revert; show effective runtime model.
- Run page: event timeline, active tool, progress, model role, token/cost, elapsed time, cancel/pause/resume where supported, artifact and diff links.
- Approval center: approve/reject/edit plan, approve next phase, choose from proposed fixes, retry, stop, accept test waiver with explicit note.
- System page: service health, uptime, CPU/RAM/disk, worker queues, DBOS workflows, recent errors, restart/update actions with visible output.
- Notification preferences per event class, quiet hours, Telegram inline callbacks and deep links.
- Add PWA install support only if it improves browser fallback; Telegram Mini App is the primary mobile surface.

## Always-on VPS operation
- Run Hermes gateway, Control Plane, task worker/DBOS, PostgreSQL, MCP bridge, web app, notification dispatcher and monitoring as long-running Compose services with restart policies and healthchecks.
- Use a stable HTTPS hostname/reverse proxy and Telegram Main Mini App URL.
- Add persistent volumes and automated PostgreSQL backups; verify restore.
- Add service-level watchdog, structured logs, metrics, alerting and uptime checks. 24/7 means services persist; Telegram Mini App UI is opened by user and need not run constantly.
- Document deploy, upgrade, rollback, backup/restore and outage recovery.

## Prioritized implementation
### P0 — Baseline and preserve workspace
- Capture branch/status/diff and identify existing in-progress frontend/backend edits.
- Map existing endpoints and schemas to dashboard pages.
- Run existing tests and build to establish baseline.
- Do not modify secrets or print them.

### P1 — Runtime model registry and model routing
- Add server-side model-role settings and validated catalog metadata.
- Add read/update/test endpoints with owner session + CSRF.
- Add model role cards and effective-model health in the frontend.
- Wire Hermes chat and OpenHands coding model separately; inspection/planning/review routing only after the relevant execution path supports per-run model selection.
- Add usage/cost events and token budgets.

### P2 — Event and decision center
- Normalize run/task/DBOS/service events into durable event stream.
- Add incidents, decision options, callbacks and notification dispatch.
- Fix Telegram retry/decompose buttons so they perform real operations or remove them.
- Keep one Telegram bot token and one inbound update consumer; the notifier only sends outbound messages.

### P3 — Telegram Mini App
- Integrate Telegram initData validation in Control Plane.
- Add Telegram launch config/deep links.
- Extend existing React SPA with mobile navigation and requested pages.
- Keep existing login and desktop dashboard working.

### P4 — 24/7 VPS and operations
- Compose healthchecks/restart policies, HTTPS, backup/restore, metrics and notifications.
- End-to-end tests: Telegram -> Mini App -> chat -> plan -> owner choice -> OpenHands -> review -> tests -> incident choice -> completion.

### P5 — Validation and delivery
- TypeScript build, backend tests, lint, API contract tests, browser E2E, Telegram auth verification.
- Verify model changes take effect in actual Hermes/OpenHands runs.
- Verify restart/recovery after service/container and VPS reboot.
- Document known limitations and open PR only after local validation.

## Acceptance criteria
- Five separately configurable model roles are visible and editable in Mini App.
- Changing a role updates the actual runtime used by subsequent jobs and effective model is shown.
- User can chat, inspect, plan, execute, review, test, and resolve incidents using one Telegram bot plus its Mini App.
- Notifications include actionable choices and return results to the same task.
- All important operations and errors are observable and persisted.
- Compose stack survives service and host restarts and has verified backup/restore.
- Existing local work remains intact and is integrated, not overwritten.
