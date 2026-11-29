# ADR 0003: DBOS durable workflows

- Status: Accepted for the local M_P_A deployment
- Date: 2026-11-29
- Supersedes: the Temporal deployment choice in ADR 0002

## Context

The local M_P_A deployment must run without a managed orchestration account,
credit card, or additional paid control plane. The project already runs
PostgreSQL and has a small-host resource budget. A separate Temporal service
and a Redis/ARQ broker add infrastructure that is not needed for the current
single-worker deployment.

## Decision

Use DBOS Transact (Python SDK, pinned by the service dependency range
dbos>=3.7,<4) in the existing task-worker process. Persist workflow metadata,
step outputs, and queue state in the existing PostgreSQL database under the
dedicated dbos schema. Use one queue with global and worker concurrency set
to one by default. The Control Plane continues to submit and cancel jobs
through the authenticated internal task-worker API.

No DBOS Conductor or DBOS Cloud connection is configured or required.

OpenHands remains the coding execution runtime. Its conversation is an
external side effect; DBOS checkpoints the conversation ID after creation.
A narrow crash window remains between successful OpenHands creation and
checkpoint persistence, so duplicate-conversation reconciliation remains a
follow-up hardening item until OpenHands offers a confirmed idempotency
mechanism or lookup-by-task-tag contract.

## Consequences

- No Temporal Cloud account, credit card, Redis service, or separate queue
  broker is required.
- PostgreSQL backups must include the dbos schema as well as M_P_A's
  application schema.
- Workflow functions must preserve deterministic replay semantics; external
  side effects belong in DBOS steps.
- Workflow code changes require application-version discipline and recovery
  tests before production rollout.
- Cancellation is cooperative at DBOS step boundaries; long-running async
  steps must be marked preemptible and bounded by timeouts.
- The first deployment intentionally limits concurrency to one worker.

## Validation still required

- End-to-end OpenHands coding task with a real configured model provider.
- Restart the worker mid-step and prove recovery from the last checkpoint.
- Cancellation during the OpenHands polling step.
- PostgreSQL backup/restore including the dbos schema.
