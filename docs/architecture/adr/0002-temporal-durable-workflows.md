# ADR 0002 — Temporal owns durable task execution

- Status: Accepted
- Date: 2026-11-28

## Decision

Use Temporal workflows for long-running coding and project tasks. The Control Plane creates task records and dispatches deterministic workflow IDs to a separate Task Worker service.

## Rationale

A chat request or in-memory agent loop is not sufficient recovery state for work that may run for hours or survive process restarts. Temporal provides persisted workflow history, retries, heartbeats, and cancellation.

## Consequences

- PostgreSQL remains the application task/event system of record.
- Temporal is the workflow execution and recovery engine.
- The Task Worker is stateless apart from shared workspaces/artifacts and Temporal history.
- The 2 vCPU / 4 GB production profile uses an external Temporal endpoint; the local Temporal server is for workstation development.
- Temporal Cloud API-key authentication is supported but still needs a live-namespace test.


> Superseded for the M_P_A local deployment by ADR 0003: DBOS durable workflows. This ADR is retained as historical decision context.

> Historical note: this proposal was superseded before production adoption by [ADR 0003](0003-dbos-durable-workflows.md). The active implementation uses DBOS with PostgreSQL; Temporal is not a runtime dependency.
