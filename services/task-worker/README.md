# Task Worker

The Task Worker is the durable coding-workflow runtime. It uses **DBOS with PostgreSQL**; Temporal and Redis are not runtime dependencies.

## Responsibilities

- Accept authenticated internal dispatch and cancellation requests from the Control Plane.
- Persist workflow state, step results, retries, and execution history in the DBOS system schema.
- Prepare an isolated project worktree, start an OpenHands conversation, wait for completion, and persist the resulting artifact/event state.
- Run one coding workflow at a time by default on the 2 vCPU / 4 GB target.

## Required configuration

- `MPA_API_TOKEN`: shared internal service token.
- `MPA_DBOS_SYSTEM_DATABASE_URL`: PostgreSQL connection URL dedicated to DBOS system state (can use the same PostgreSQL server with a separate schema).
- `MPA_DBOS_SYSTEM_SCHEMA`: defaults to `dbos`.
- `MPA_DBOS_APPLICATION_VERSION`: workflow compatibility version.
- `MPA_CONTROL_PLANE_URL`: internal Control Plane URL.
- `MPA_PROJECTS_ROOT` and `MPA_ARTIFACTS_ROOT`: writable mounted directories.
- `OPENHANDS_AGENT_SERVER_URL` and `OPENHANDS_AGENT_SERVER_KEY`: OpenHands runtime endpoint and key.
- `OPENHANDS_LLM_MODEL`; `OPENHANDS_LLM_API_KEY` and `OPENHANDS_LLM_BASE_URL` when required by the selected provider.

## Internal endpoints

- `GET /healthz`: readiness including DBOS runtime initialization.
- `POST /internal/jobs/start`: enqueue a workflow with a stable workflow ID.
- `POST /internal/jobs/cancel`: request workflow cancellation.

All internal endpoints require the shared service bearer token. Do not expose this service publicly.

## Local checks

```bash
python -m pytest -q
```

The Compose stack waits for PostgreSQL health before starting the worker, and the Control Plane waits for worker health before accepting task dispatch. DBOS workflow history is persisted in PostgreSQL across worker restarts.
