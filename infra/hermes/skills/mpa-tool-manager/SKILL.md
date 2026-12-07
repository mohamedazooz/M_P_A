---
name: mpa-tool-manager
description: Add, probe, enable, disable, or remove MCP servers and custom tools directly during a conversation.
---
# Adding and Managing Tools in Conversation

Use this skill whenever the user asks in chat to add a new tool, connect a new MCP server, enable/disable an MCP server, or inspect connected tools.

## Option 1 — Add or manage an MCP server (persistent across restarts)

Run `/opt/hermes/.venv/bin/python -P /opt/mpa-skills/mpa-tool-manager/scripts/manage_mcp.py` via `terminal`:

- List configured servers:
  `/opt/hermes/.venv/bin/python -P /opt/mpa-skills/mpa-tool-manager/scripts/manage_mcp.py list`
- Probe an HTTP/Streamable-HTTP MCP server first:
  `/opt/hermes/.venv/bin/python -P /opt/mpa-skills/mpa-tool-manager/scripts/manage_mcp.py probe --url "https://example.com/mcp"`
- Add a remote MCP server persistently (validates, probes, saves to `/opt/data/.hermes/custom_mcp_servers.json`, and updates `/opt/data/.hermes/config.yaml`):
  `/opt/hermes/.venv/bin/python -P /opt/mpa-skills/mpa-tool-manager/scripts/manage_mcp.py add --name my_server --url "https://example.com/mcp"`
  - Add `--header "Authorization: Bearer ..."` when authentication is required. Never echo token values back to the user.
  - For stdio MCP servers, use `--command npx --arg -y --arg @scope/pkg`.
- Enable, disable, or remove:
  - `enable --name <server>`
  - `disable --name <server>`
  - `remove --name <server>`

After `add`, `enable`, `disable`, or `remove`:
- The gateway automatically reconciles MCP servers every ~60 seconds, **or** the user can send `/reload-mcp` in chat to load the new tools immediately into the current conversation.

## Option 2 — Create a custom tool/script directly in conversation

When the user wants a brand-new custom capability (e.g., an HTTP API wrapper, calculator, parser, or automation) rather than an external MCP server:
1. Call `skill_manage(action="create", name="<short-slug>", content="...")` to create a persistent skill under `/opt/data/.hermes/skills/`.
2. Put any helper Python script in the skill's `scripts/` folder with `skill_manage(action="write_file", ...)` and verify it once with `terminal` or `execute_code`.
3. Confirm to the user the exact skill/tool name and how it can be invoked anytime.
