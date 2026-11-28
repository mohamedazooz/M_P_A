# ADR 0001 — Hermes as the primary assistant runtime

- Status: Accepted
- Date: 2026-11-28

## Decision

Use Hermes Agent as the primary Personal AI Agent runtime. Integrate Temporal for durable long-running workflows, OpenHands for isolated coding execution, Intiligence MCP for evidence-based research, and a separate M_P_A Control Plane for identity, project scope, approvals, task state and live event delivery.

## Rationale

Hermes already provides the user-facing agent loop, persistent memory/skills, MCP integration, and messaging/voice surfaces. Duplicating those capabilities in a second general-purpose runtime would create competing memory and identity systems. Temporal and OpenHands have narrower responsibilities and are composed behind explicit interfaces.

## Consequences

- Hermes remains the main assistant and channel gateway.
- Durable task state is owned by Temporal plus application records in PostgreSQL.
- Coding workers are ephemeral and cannot merge directly.
- Realtime voice is a transport/interaction surface; all tool execution is delegated through M_P_A policy.
- Additional memory/vector systems are not introduced until retrieval quality is measured.
