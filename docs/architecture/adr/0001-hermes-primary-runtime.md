# ADR 0001 — Hermes as the primary assistant runtime

- Status: Accepted; the original Temporal workflow proposal is superseded by ADR 0003
- Date: 2026-11-28

## Decision

Use Hermes Agent as the primary Personal AI Agent runtime. Keep the M_P_A Control Plane as the owner-authenticated policy boundary, DBOS with PostgreSQL as the durable workflow engine, and OpenHands as the isolated coding runtime. Exa and Firecrawl provide hosted research; Playwright is reserved for dynamic browser tasks; Intiligence remains optional.

## Rationale

Hermes already provides the user-facing agent loop, persistent memory/skills, MCP integration, and messaging/voice surfaces. Duplicating those capabilities in a second general-purpose runtime would create competing memory and identity systems. DBOS and OpenHands have narrower responsibilities and are composed behind explicit interfaces. The local stack does not require Temporal Cloud or a separate Redis queue.

## Consequences

- Hermes remains the main assistant and channel gateway.
- Durable task state, retries, heartbeats, and recovery are owned by DBOS plus PostgreSQL.
- Coding workers are isolated and cannot merge directly.
- The GitHub App broker can create task branches and pull requests; merge remains a separate human-approved action.
- Realtime voice is a transport/interaction surface; all tool execution is delegated through M_P_A policy.
- Additional memory/vector systems are not introduced until retrieval quality is measured.

## Historical proposal

The original 2026-11-28 draft named Temporal for durable workflows. That workflow choice was replaced before production adoption by ADR 0003 (DBOS durable workflows).
