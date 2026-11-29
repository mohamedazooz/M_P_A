# Control Plane

FastAPI service for owner authentication, projects, coding tasks, task events, Hermes runs, and short-lived Realtime client secrets.

## Authentication

- Browser login uses the owner password and an HTTP-only session cookie. Mutating browser requests are protected by a CSRF token.
- Internal service-to-service endpoints use `MPA_API_TOKEN` as a bearer token.
- Provider API keys and the internal token remain server-side; never place them in frontend bundles.

## Main endpoints

- `GET /healthz`
- `POST /v1/auth/login`, `GET /v1/auth/me`, `POST /v1/auth/logout`
- `POST /v1/projects`, `GET /v1/projects`
- `POST /v1/tasks`, `GET /v1/tasks`, `GET /v1/tasks/{task_id}`
- `GET /v1/tasks/{task_id}/events/recent`, `GET /v1/tasks/{task_id}/events`
- `POST /v1/tasks/{task_id}/cancel`
- `POST /v1/realtime/client-secret`
- `POST /v1/hermes/runs`, `GET /v1/hermes/runs/{run_id}`, `POST /v1/hermes/runs/{run_id}/stop`, `GET /v1/hermes/runs/{run_id}/events`

Internal worker callbacks are under `/internal/` and require the service token.

## Durable task dispatch

The Control Plane stores task/project/event records in the application database and dispatches a stable workflow ID to the Task Worker. The Task Worker runs **DBOS** workflows with PostgreSQL-backed durable execution state. The application database and DBOS system schema are separate logical concerns; Redis and Temporal Cloud are not required.

## Local development

Use the repository-root `.env.example` as the configuration reference and `infra/compose.yaml` for the supported local stack. Keep `.env` and all credentials out of Git. Run tests with:

```bash
python -m pytest services/control-plane/tests -q
```
