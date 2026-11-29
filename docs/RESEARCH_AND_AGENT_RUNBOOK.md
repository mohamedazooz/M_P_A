# M_P_A Research, Memory, and Execution

## Research stack
- Exa MCP (https://mcp.exa.ai/mcp): semantic web search and page fetch. Keyless endpoint is rate-limited.
- Firecrawl MCP (https://mcp.firecrawl.dev/v2/mcp): keyless search, scrape, and parse. Full crawl/map/agent tools require an account/key.
- Playwright MCP: isolated browser for dynamic pages, interaction, and browser-level tests.
- Intiligence remains an optional evidence registry and extractor; the new search/crawl path does not depend on it.

Hermes connects to the hosted MCP endpoints directly through the restricted Squid egress proxy. Remote web MCPs are marked untrusted. Search and retrieval are read-only; any future write-capable web action must require approval.

## Project memory
PostgreSQL project memory remains the durable project context. Search it before work, save durable decisions and verified findings, and never mix memory between project slugs. Do not store API keys, tokens, passwords, or raw dumps.

## Coding and test loop
1. Inspect the selected repository, branch, working tree, project instructions, and prior memory.
2. Research the latest stable version and official migration notes before adding dependencies.
3. Create a plan and acceptance criteria, then dispatch one durable OpenHands task through DBOS/PostgreSQL.
4. Use isolated worktrees; run focused tests, full relevant tests, lint/typecheck, build, and container checks.
5. Inspect diffs, generated files, secrets, and unrelated changes.
6. Report exact passed/failed/blocked checks. Do not push, PR, merge, or deploy without explicit user approval.

## Voice and execution
The web UI uses browser WebRTC with an ephemeral Realtime client secret minted by the Control Plane. Permanent API credentials stay server-side. Realtime function calls are dispatched to the authenticated Control Plane and Hermes run/task APIs. The browser displays transcripts, live task events, and the 2D topology. The model must never claim an external action succeeded before the API confirms it.

## Runtime constraints
Keep one OpenHands coding activity at a time on a 2 vCPU / 4 GB host. Bound browser sessions, crawl pages, tool timeouts, and task concurrency. The research proxy is the only intended egress path for containerized web research.
