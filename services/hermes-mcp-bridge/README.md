# Hermes MCP Bridge

This is a deliberately narrow, authenticated Streamable HTTP MCP server. It exposes only:

- list registered projects
- search and save project-scoped memories
- create durable coding tasks
- inspect a coding task and recent progress events
- request cancellation
- create and list project-scoped implementation plans
- approve plans, execute approved plans, and update checklist item status

The bridge authenticates Hermes with a dedicated `MPA_HERMES_MCP_TOKEN`. It keeps the broader `MPA_API_TOKEN` server-side and uses it only when calling the Control Plane. The Hermes container never receives the Control Plane service token.

Plan execution starts a durable task only after explicit owner approval. The bridge exposes no GitHub push, PR creation, merge, filesystem browsing, or arbitrary HTTP tool.
