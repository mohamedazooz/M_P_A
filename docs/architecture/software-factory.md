# Software Factory integration

## Selected system

M_P_A uses Hermes Helmet as the initial GitHub-issue-driven software factory.
The source is installed outside the product repository at:

../software-factory/Hermes-Helmet

The current checkout is version 1.1.4 (Apache-2.0). The CLI is installed in
Ubuntu 24.04 WSL at ~/.venvs/hermes-helmet/bin/helmet. The Windows venv is
kept for help/inspection, but commands that use POSIX UID checks must run in
WSL or Linux. A Linux Python 3.12 container installed the bundled Hermes skills
into the persistent infra_hermes_data volume:

/opt/data/.hermes/skills/hermes-helmet/

Installed skills: helmet-epic, helmet-issue, helmet-review, helmet-write,
observe-chat, and setup-helmet (6 SKILL.md files verified). New Hermes sessions
can discover these skills; an existing session may need to be restarted to
refresh its skill catalogue. WSL command: ~/.venvs/hermes-helmet/bin/helmet.

## Separation of responsibilities

- Hermes remains the conversational planner and first-officer runtime.
- Hermes Helmet supplies the issue intake, coding/review workflow, and
  authority separation between captain and executor.
- M_P_A Control Plane remains the owner-authenticated policy and project
  boundary.
- DBOS Transact is the durable execution engine for M_P_A task workflows,
  persisted in PostgreSQL. It does not depend on Temporal Cloud or Redis.
- OpenHands remains the current isolated coding runtime for M_P_A tasks.

Hermes Helmet is not allowed to bypass M_P_A's approval, repository, egress,
or secret boundaries. It must not receive the owner's personal GitHub token.

## Not activated yet

The Hermes Helmet worker runtime has not been started. Its policy requires a
separate GitHub worker identity from the captain identity, plus a fresh,
least-privilege worker credential stored locally in
software-factory/Hermes-Helmet/deploy/.env. Never paste that credential into
ChatGPT or commit the file. Previously exposed credentials must be revoked
and replaced.

A model provider must also be configured for the worker. No paid fallback is
enabled, and a free inference endpoint is not assumed to be continuously
available. Until both requirements are met, the downloaded factory and
Hermes skills are installed, but autonomous GitHub issue execution is not
active.

## Activation checklist

1. Confirm the dedicated worker GitHub username (not the captain account).
2. Create a new least-privilege credential for only the repositories the worker
   is allowed to access; store it locally in deploy/.env.
3. Configure config/policy.json with captain, worker, repository allowlist,
   branch policy, review policy, and resource limits.
4. Select a model provider that supports the required tool calls; do not enable
   paid fallback without explicit approval.
5. Build the worker image from the checked-out source version rather than
   mixing the current CLI with an older prebuilt runtime image.
6. Run preflight, a disposable-repository smoke task, review-only intake,
   cancellation, and worker-restart recovery tests before enabling production
   repositories.

## Research candidates

Paddock was downloaded for comparison but not deployed. The inspected main
branch revision was dated 2026-06-25 and the project describes itself as Alpha,
so it is not the selected production path. Fabro, Hatchet, Restate, DBOS, and
Conductor remain alternative systems if the requirements change.
