# ADR 0003 — OpenHands executes coding tasks in isolated worktrees

- Status: Accepted
- Date: 2026-11-28

## Decision

Use OpenHands Agent Server as the coding execution engine. Each task gets a Docker conversation and a Git worktree rooted at the task's selected base commit.

## Rationale

Coding execution needs a workspace boundary separate from the host, the Control Plane, and other projects. OpenHands provides an Agent Server and Docker runtime that can create per-conversation containers and worktrees.

## Consequences

- Only the trusted OpenHands Agent Server receives the Docker socket.
- The Task Worker and OpenHands server share only the explicit projects root; the Task Worker also writes to the artifacts root.
- Coding containers receive no Docker socket, host home directory, SSH agent, browser profile, or GitHub write credential.
- The worker saves result artifacts and does not push, create PRs, or merge.
- Private repositories remain unsupported until a GitHub App installation-token broker exists.
