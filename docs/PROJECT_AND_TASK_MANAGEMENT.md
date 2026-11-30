# Project, Task, and Chat Management — Best Practices for M_P_A

Research-backed operating guide for running M_P_A day to day: how to manage the
project itself, how to chat with the agents, and how to follow up on projects and
tasks without hallucination or silent drift. Sources: DBOS durability model,
Langfuse observability, Roo Code orchestrator patterns, OpenHands upstream issues,
and durable-queue / review-queue practices common in open-source agent frameworks.

## 1. The durable queue is the management backbone

M_P_A already has the right primitive: a DBOS Transact durable workflow
(prepare_repository → create_conversation → run → wait → collect_artifact →
run_repository_tests → publish_PR) checkpointed in PostgreSQL.

Rules that follow from this:

- **Never manage work in chat.** Chat (Telegram/web) is only an instruction and
  observation surface. Every unit of real work must become a task row with a
  durable workflow ID. Chat messages are lossy; DBOS checkpoints are not.
- **One task = one narrow outcome.** "Add login rate limiting to control-plane"
  beats "improve security". Narrow outcomes are verifiable by a single acceptance
  check; broad mandates get decomposed by the planner first
  (`infra/hermes/skills/full-pipeline-planner/SKILL.md`).
- **Every task carries its acceptance check up front.** Set `MPA_TEST_COMMAND`
  per project so the fail-closed test gate (`workflows.py: run_repository_tests`)
  has something real to enforce. A task with no executable acceptance check is
  not done — it is *probably* done, which is how hallucinated completion happens.
- **Cancellation and retries are first-class.** Use `POST /v1/tasks/{id}/cancel`
  (or `mpa_client.py cancel`) instead of trying to interrupt the agent mid-run;
  DBOS will not lose the checkpoint.

## 2. Recovery: fork from the failed step, do not re-run from zero

DBOS supports `fork_workflow(workflow_id, start_step)` — resume a failed task
from its last successful checkpoint instead of repeating prepare/build/research.

- When a task fails (e.g. tests_failed at step 6), the fix is usually local.
  Fork from the run step with the corrected prompt/patch instead of creating a
  fresh task that re-does research and setup.
- Follow-up candidate (not yet built): expose "retry from failed step" in the
  control-plane API so the web/Telegram dashboards can offer one-click recovery.

## 3. Observability = the follow-up loop

Langfuse (already wired via `hermes plugins install langfuse` + compose profile
`observability`) closes the loop between "the agent said it" and "the agent did it":

- **Trace every task run end-to-end.** The Hermes trace ID should be recorded on
  the task record so `task-events` SSE streams and Langfuse traces can be
  cross-referenced by one ID.
- **Review traces, not vibes.** The morning routine (below) reads Langfuse traces
  for: tool calls that returned errors, skill invocations that were skipped,
  and reasoning turns that were not followed by any action (hallucination signal).
- **Skill/MCP usage metrics** come free from Langfuse spans: which skills fired,
  which MCP tools (Firecrawl, Exa, Playwright) were used, latency and failure
  rates per tool. Use this to retire tools that never help and pin versions of
  tools that always help.

## 4. Chat discipline: who says what to whom

- **Deny-by-default stays.** `TELEGRAM_ALLOWED_USERS` is a channel gate only;
  identity-to-owner linking is still a known gap (see
  `docs/TELEGRAM_OBSERVABILITY_AND_VPS.md`). Until it is built, treat any
  allowlisted Telegram user as holding the bridge token — keep the allowlist
  to actual operators.
- **Instructions through chat, state through the API.** Chatting "task #12
  failed, why?" should be answered by the dashboard probing the API
  (`mpa_client.py task-events <id>`), not by the agent recalling from memory.
  Memory is for project context; the database is for state.
- **Pin a pinned-status probe in Telegram** (community `telegram_dashboard_probe`
  pattern): one message, edited in place, showing active tasks, last event per
  task, and queue depth. No message spam; always current.
- **Compaction over transcript dumps.** Long Telegram threads lose context.
  The Hermes transcript stays authoritative in the web UI; Telegram threads
  reference task IDs and link to traces instead of pasting long logs.

## 5. Project records: a TASKS.md pattern that survives restarts

Inside each project worktree keep a machine-readable plan file (Roo Code /
Command-Fleet style) so any agent or human can reconstruct state after a crash:

```
docs/TASKS.md
- [ ] P1: Add login rate limiting (acceptance: 5 failed logins -> 429, test: tests/test_login.py::test_rate_limit)
- [x] P1: Pin image tags to digests (verified: compose config shows digests)
- [ ] P2: Arabic semantic memory search via pgvector + bge-m3 (blocked: needs embedding service)
```

Rules:

- Status lives in the file, not in anyone's head; the orchestrator persona
  re-reads it at the start of every run (already required by the planner skill).
- Each line has a measurable acceptance clause. The test gate is the arbiter.
- The planner skill persists the same plan via `save_project_memory`, so both
  the repo file and per-project memory agree.

## 6. Morning review-queue routine (15 minutes)

1. `mpa_client.py tasks --status failed` — triage failures, fork-recover the
   ones with local fixes, cancel the stale ones.
2. Langfuse: scan yesterday's traces for error spans and unused-skill patterns.
3. `docs/TASKS.md` per active project — re-prioritize; anything blocked gets an
   explicit blocker note, never silent.
4. Check `db-backup` logs and do a restore drill monthly
   (`docs/TELEGRAM_OBSERVABILITY_AND_VPS.md` documents the drill).

## 7. Evidence before close

The single anti-hallucination rule that matters most, already enforced
end-to-end by M_P_A:

- **No PR without a passing test gate** (`workflows.py` raises before
  `publish_PR` when `tests_failed`).
- **No claim without a claim-level check**: the planner skill requires
  verification of each acceptance criterion against repo state, not against the
  agent's own summary.
- **No merge by agents, ever**: the PR broker opens PRs; humans merge. Keep it.

## Sources

- DBOS Python docs — durable workflows, `fork_workflow`, checkpoint semantics.
- Langfuse — trace/span model, Hermes plugin.
- Roo Code — custom modes, orchestrator/boomerang subtask pattern.
- OpenHands upstream — docker-socket exposure (issue #14902), agent-server
  runtime notes (issue #18584).
- Durable-queue and TASKS.md patterns from open-source agent frameworks
  (Beads, Command Fleet discussions).
