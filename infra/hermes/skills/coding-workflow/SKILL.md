---
name: mpa-coding-workflow
description: Plan and execute project-scoped code changes through DBOS and OpenHands with isolated worktrees and reviewable artifacts.
---
# Project coding workflow
1. Confirm the selected project slug and inspect its current branch, working tree, instructions, and recent history before editing.
2. Search project memory and relevant docs first. Create a plan with scope, risks, files likely to change, and acceptance criteria.
3. Delegate implementation to the durable coding-task workflow backed by DBOS and OpenHands. Keep one active coding activity on the small target host unless capacity is explicitly raised.
4. Never mix repositories or project contexts. Do not copy secrets into prompts, logs, artifacts, or coding containers.
5. Run focused tests after each logical change, then the full relevant test/build suite. Inspect the diff for regressions, unsafe operations, generated files, and unrelated changes.
6. Do not push, open PRs, merge, deploy, or mutate external systems without explicit user authorization. Produce a concise implementation report with commit/diff references and test evidence.