# M_P_A Task Worker

This service is the Temporal dispatcher and worker for durable coding tasks.

- The Control Plane creates a task record in PostgreSQL and sends an idempotent workflow request here.
- Temporal stores workflow state and retries; this service runs one coding activity at a time on the 2 vCPU / 4 GB target.
- The activity checks out a registered public GitHub repository into the shared project root, asks OpenHands Agent Server to create a Docker-isolated conversation and Git worktree, polls execution status, and stores a result artifact.
- The activity heartbeats during Git operations and OpenHands startup, and stores the OpenHands conversation ID in Temporal heartbeat details so a retry can resume polling.
- The worker reports progress and terminal status back to the Control Plane using the internal service token.
- It never pushes or merges. Patch/result artifacts are reviewed before a separate GitHub write broker can create a PR.

## Temporal connection

For local development, point MPA_TEMPORAL_ADDRESS at the local Temporal dev server and leave MPA_TEMPORAL_API_KEY empty.

For Temporal Cloud, set the namespace endpoint, namespace, and MPA_TEMPORAL_API_KEY. The Temporal Python SDK automatically enables TLS when an API key is supplied.

The local Temporal dev server is not intended for the production 2 vCPU / 4 GB VPS; use an external Temporal endpoint there.

## Repository access

Private GitHub repositories are deliberately unsupported until a GitHub App installation-token broker is configured. Do not solve this by placing a personal access token in a coding container or repository URL.

## Approval boundary

OpenHands confirmation prompts currently stop the task with an explicit awaiting-approval event; the interactive approval/resume bridge is a later slice. The default agent policy is non-interactive, but any unexpected confirmation state is not treated as success.
