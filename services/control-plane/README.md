# Control Plane

This service is the policy boundary between Hermes and execution services.

## Local setup

Run commands from the M_P_A repository root so the service reads the root .env file:

1. Create a Python 3.12 virtual environment.
2. Install with: pip install -e "services/control-plane[dev]".
3. Copy .env.example to .env and replace all placeholder secrets.
4. Generate the owner password hash with: python scripts/generate_owner_password_hash.py; paste it into MPA_OWNER_PASSWORD_HASH.
5. Set OPENAI_API_KEY only on the server that runs this service.
6. Set HERMES_API_SERVER_KEY to the same value used by Hermes API_SERVER_KEY.
7. Start with: uvicorn mpa_control_plane.main:app --app-dir services/control-plane/src --host 127.0.0.1 --port 8080.

## Current endpoints

- GET /healthz — liveness.
- POST /v1/realtime/client-secret — mints a short-lived Realtime client secret and includes the delegate_to_hermes function tool. The permanent provider key stays server-side.
- POST /v1/hermes/runs — starts an idempotent Hermes run through its private API server.
- GET /v1/hermes/runs/{run_id} — reads run status.
- GET /v1/hermes/runs/{run_id}/events — streams Hermes progress events.
- POST /v1/hermes/runs/{run_id}/stop — requests a stop.

All current write/read routes require the internal MPA bearer token. Do not put that token or the Hermes API_SERVER_KEY in browser code. Browser login/session auth and the Temporal task API are the next implementation slice; keep the service bound to loopback or an internal Docker network until then.
