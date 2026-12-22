# OpenRouter and autonomous software factory

Updated: 2026-11-29

## Inference policy

OpenRouter is the only model gateway for Hermes and coding agents. The configuration is deliberately free-only:

| Role | Provider | Model |
| --- | --- | --- |
| Hermes planner / primary chat | OpenRouter | particle-ai/particle-1:free |
| OpenHands coding agent | OpenRouter | openrouter/particle-ai/particle-1:free (LiteLLM provider/model form) |

No paid provider or alternate model is listed as a fallback. OpenHands is configured for five LLM retries with exponential backoff from 8 to 64 seconds for transient failures and rate limits. This handles short rate-limit windows; the free model's daily quota remains a hard cap, after which the task reports a provider failure rather than switching models or incurring a charge.

Particle-1 is the selected model for both planning and coding because it is designed for agentic coding and its provider's current terms state that standard synchronous inference is Zero Data Retention by default and prompt/output content is not used for training unless separately opted in. The Nemotron free endpoint was not selected for private repository work because its free endpoint terms explicitly describe logging and product-improvement use. OpenRouter provider routing is set to data_collection: deny. The selected Particle-1 model currently has a single provider, Particle AI; Particle AI's current privacy policy states standard synchronous inference is ZDR by default and prompts/outputs are not used for training unless the customer opts in. No alternate-model fallback is configured, so inference fails closed if Particle-1 is unavailable. This avoids silently routing private repository code to a different provider. Verify provider privacy terms before changing models.

OpenRouter free variants have changing availability and low-volume limits. Current OpenRouter documentation lists a 20 requests/minute limit and 50 requests/day for free variants before any credit purchase; failed requests count toward the daily cap. These limits and model availability can change. This is suitable for a personal prototype and low-volume use, not a guaranteed always-on production inference SLA.

Set `OPENROUTER_API_KEY` in the local, ignored `.env`. Do not paste it into source code, policy JSON, chat, or a committed file. The same key is passed only to the Hermes and Task Worker containers.

### Realtime voice

The default Voice Mini App uses Hakim for realtime Arabic STT/TTS and Hermes for all agent reasoning, memory, tool calls, and execution. Configure `HAKIM_API_KEY` plus the stable Egyptian TTS voice ID in the server-side `.env`; the browser never receives that key. OpenAI WebRTC Realtime remains an optional alternative and still requires a direct provider credential—OpenRouter chat-completions credentials are not a drop-in replacement for Realtime client secrets. Text chat and coding agents continue to use the model role selected in M_P_A Settings.

## Software factory roles

- **Hermes Agent** is the primary planner, conversational interface, memory and skill router.
- **Hermes Helmet 1.1.4** is installed as the issue-driven factory runtime. Its six bundled skills are installed in the persistent Hermes data volume.
- **DBOS + PostgreSQL** own durable task state, retries, checkpoints, cancellation and restart recovery.
- **OpenHands** performs isolated coding in a worktree and returns a result artifact.
- **GitHub App PR broker** turns a successful OpenHands diff into a branch and pull request using a short-lived installation token. It never merges.
- **Agentic Software Factory** from `OmegaMc1331/agentic-software-factory` was cloned to the sibling workspace for evaluation. It is not started in parallel with DBOS/Hermes Helmet: it overlaps orchestration, uses its own local state and agent CLIs, and would add another scheduler to a 2 vCPU / 4 GB host.

## GitHub App setup

The worker supports a GitHub App instead of embedding a personal access token in an agent container. Install the App only on the repositories it is allowed to modify.

Required permissions:
- Metadata: read
- Contents: read and write
- Pull requests: read and write

Do not grant Administration, Actions, Secrets, or workflow permissions. Keep the App installation limited to the M_P_A repository allowlist.

Set these local `.env` values:
- `GITHUB_APP_ID`
- `GITHUB_APP_INSTALLATION_ID`
- `GITHUB_APP_PRIVATE_KEY` (PEM with escaped newline sequences)

The App installation must include the target repository. The worker requests a short-lived token scoped to that repository, reads the OpenHands changed-file contents, rejects credential paths and common secret patterns, limits each file to 2 MiB and each PR to 10 MiB, creates a new `mpa/agent-<task-id>` branch and opens a PR against the registered default branch. Existing open PRs for the same task branch are reused. Merge is never performed.

Until all three App credentials are configured, coding artifacts still complete and persist, but the task reports that PR publishing is blocked. Private repository cloning also requires the App installation.

Hermes Helmet has a separate worker GitHub identity requirement. Do not reuse the owner's personal GitHub identity for the autonomous Helmet worker. The Helmet worker remains inactive until its dedicated account/token and policy identities are configured. Its merge policy template is set to `explicit_captain_approval`.

## Skills installed

The following upstream Hermes optional skills were copied from the local Hermes source checkout at commit `ee01cfb9806dedc5dc24e327c2598bb68907369c` into `infra/hermes/skills`:

- `agent-merge-conflict-arbiter`
- `dynamic-workflow`
- `openhands`
- `opencode`
- `subagent-driven-development`
- `grill-me`
- `rest-graphql-debug`
- `docker-management`
- `oss-forensics`
- `gitnexus-explorer`
- `code-wiki`
- `pr-lens`
- `hermes-agent-skill-authoring`
- `scrapling`
- `qmd`
- `domain-intel`

The existing M_P_A research, crawling, coding and test/release skills remain. The Hermes Agent MIT license is included at infra/hermes/skills/HERMES_AGENT_LICENSE.txt, and skill-specific license files are retained with their skills. Skill instructions are loaded by Hermes; optional external CLIs and credentials are not installed or fabricated just because a skill is present. Review each skill's dependencies before invoking it.

Installed in the repository's Hermes skill directory:
- Upstream Hermes Agent skills: agent-merge-conflict-arbiter, code-wiki, docker-management, domain-intel, dynamic-workflow, gitnexus-explorer, grill-me, hermes-agent-skill-authoring, opencode, openhands, oss-forensics, pr-lens, qmd, rest-graphql-debug, scrapling, and subagent-driven-development.
- M_P_A maintained skills: coding-workflow, research-evidence, test-release, and web-crawling.
- Hermes Helmet skills in the persistent Hermes data volume: helmet-epic, helmet-issue, helmet-review, helmet-write, observe-chat, and setup-helmet.


## Host limits and execution policy

- Target: 2 vCPU / 4 GB RAM.
- DBOS worker concurrency: 1.
- One OpenHands coding activity at a time.
- No Temporal Cloud, Redis queue, or paid inference fallback.
- Task completion includes a result artifact and a PR attempt. PR creation is not merge approval.
- The HTML5/SVG 2D map shows the selected topology, execution boundaries, and authenticated 20-second health probes for PostgreSQL, DBOS Worker, Hermes, OpenHands, and the MCP Bridge. Model and GitHub readiness are configuration-presence indicators, not successful end-to-end write/inference tests.


## Upstream references

- Hermes Agent source and optional skills: https://github.com/NousResearch/hermes-agent
- Hermes OpenRouter provider routing: https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/features/provider-routing.md
- OpenRouter provider routing and data-collection controls: https://openrouter.ai/docs/guides/routing/provider-selection
- OpenRouter free model rate limits: https://openrouter.ai/docs/api-reference/limits
- Particle-1 free model card: https://openrouter.ai/particle-ai/particle-1:free
- Particle AI privacy policy: https://particle.ai/privacy
- Particle AI terms: https://particle.ai/terms
- Agentic Software Factory source: https://github.com/OmegaMc1331/agentic-software-factory
- Hermes Helmet source: https://github.com/MachineWisdomAI/hermes-helmet
- OpenHands Agent Server: https://github.com/All-Hands-AI/OpenHands
