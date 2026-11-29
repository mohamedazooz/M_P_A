# ADR 0004 — GitHub writes require a separate approval broker

- Status: Accepted
- Date: 2026-11-28

## Decision

Do not give coding agents direct GitHub write credentials. Task execution ends with a patch/result artifact. A separate broker will create branches and PRs only after the user approves the exact diff and target branch.

## Rationale

A coding agent should be able to modify and test code in an isolated workspace without receiving credentials that can push or merge. The user's explicit review-before-merge requirement must be enforced outside the agent prompt.

## Consequences

- Public repositories can be cloned read-only by the current worker.
- Private repositories require GitHub App installation-token support.
- Branch creation, PR creation, and merge remain disabled until the broker and approval workflow are implemented.
