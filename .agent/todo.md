# Task Ledger — Configure Model Roles & Verify Live Agent + Tool Execution
- **Objective**: Configure all 5 M_P_A model roles (`chat`, `inspection`, `planning`, `coding`, `review`) to working OpenRouter free models, verify Hermes agent execution with MCP tool calling (`list_projects`, Exa/Firecrawl), and confirm OpenHands coding-task readiness.
- **Assumptions**: `OPENROUTER_API_KEY` is configured in `.env`; `GEMINI_API_KEY` is intentionally unset.
- **Verification Cmd**: `python -m pytest services/control-plane/tests services/task-worker/tests`

## Checklist
- [ ] T1: Verify live OpenRouter free models with tool-calling support and check how `task-worker` formats `llm_model` for OpenHands
- [ ] T2: Configure all 5 model roles (`chat`, `inspection`, `planning`, `coding`, `review`) in `Settings / Models` to working OpenRouter free models
- [ ] T3: Run a live Hermes agent chat/run in M_P_A that invokes MCP tools (`list_projects` + `web_search_exa` or `firecrawl_scrape`) and verify tool execution + response
- [ ] T4: Run `audit_gate.py --todo .agent/todo.md` and update `.agent/STATE.md`
