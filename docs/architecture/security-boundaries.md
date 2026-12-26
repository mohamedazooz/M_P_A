# Security Boundaries

## Trust zones

1. **User clients** — browser and messaging channels; all input is untrusted.
2. **Hermes runtime** — primary assistant; can reason and call only configured tools.
3. **Control Plane** — owner authentication, project/task API, GPT-Live WebRTC session broker, trusted sideband delegation, and task-event system of record.
4. **M_P_A MCP Bridge** — narrow authenticated tool surface for Hermes; does not expose arbitrary HTTP, shell, filesystem, GitHub writes, or the Control Plane service token.
5. **DBOS Task Worker** — durable workflow dispatcher and coding activity; has the service token and OpenHands client credential but no Docker socket.
6. **OpenHands Agent Server** — trusted Docker orchestrator; the only service with the Docker socket.
7. **OpenHands conversation container** — isolated coding process with bounded CPU, memory, and PID count; no Docker socket or GitHub credential.
8. **External providers** — model APIs, GitHub, research sources, and MCP services.

## Implemented controls

- Browser writes require an authenticated HttpOnly session and CSRF token.
- Permanent OpenAI, Hermes, Control Plane, and OpenHands keys are not placed in browser JavaScript.
- GPT-Live sessions are created by the Control Plane using the server-side OpenAI key. The browser receives only the WebRTC SDP answer and session ID.
- The trusted Live sideband connection is server-side. It routes client delegations through the existing Hermes runtime and never gives the browser a direct tool or shell interface.
- The GPT-Live WebRTC data channel is configured to receive selected transcript/status events and does not accept client-originated control events.
- Hermes receives a dedicated MPA_HERMES_MCP_TOKEN; the broader MPA_API_TOKEN remains in the MCP bridge, Control Plane, and Task Worker.
- The MCP bridge exposes only project listing and coding-task create/read/events/cancel operations.
- Telegram access is deny-by-default when TELEGRAM_ALLOWED_USERS is empty.
- The Task Worker has no Docker socket. The Docker socket is mounted only into the internal OpenHands Agent Server.
- The OpenHands conversation container is configured for bounded RAM, CPU, and PIDs; worker concurrency is one.
- Coding tasks use separate OpenHands conversations and Git worktrees.
- The worker uses the repository-scoped GitHub App broker to publish branches and PRs after the test gate; it never merges.
- Repository URLs are HTTPS GitHub URLs; private repositories fail until a GitHub App broker is configured.
- Task creation uses an idempotency key. Task lifecycle events and final results are persisted in PostgreSQL.

## Known gaps before public production exposure

- Telegram allowlisting is configured, but mapping Telegram identities to the M_P_A owner account is not implemented.
- Project-level ACLs and multi-user/multi-tenant authorization are not implemented; the current Control Plane is owner-only.
- OpenHands confirmation/approval and resume are not connected to an approval UI. A confirmation state is surfaced and not treated as success.
- GitHub App installation-token issuance, branch/PR creation, merge approvals, and deployment approvals remain separate policy-controlled capabilities.
- The agent container's outbound network policy and per-task disk quota still need enforcement and tests.
- Full tool-call audit records, approval records, and centralized secret redaction need additional work.
- Durable workflow state is stored in the local PostgreSQL database under the dedicated dbos schema. No DBOS Cloud or Conductor account is required.
- OpenHands server and conversation images need immutable version/digest pinning before production.
- PostgreSQL backup/restore and schema migration automation need to be validated.

## Recovery and cleanup

DBOS records workflow history and the coding activity heartbeats while OpenHands runs. The activity stores its conversation ID in heartbeat details so a retry can resume polling the existing conversation. Task results are written to the shared artifact directory before the completed event is sent.

A production janitor still needs to reconcile orphaned OpenHands conversations, stale worktrees, and expired artifacts. Cleanup must never remove a workspace while its task is active.
