# M_P_A VPS Docker Deployment Checklist

- [x] Add `VITE_BASE_PATH` subpath support in `apps/web/vite.config.ts`, `apps/web/Dockerfile`, and `apps/web/src/App.tsx`
- [x] Update `infra/compose.yaml` (`VITE_BASE_PATH` build arg, `MPA_WEB_UI_URL` in `telegram-dashboard`, distinctive port vars)
- [x] Enable `intiligence_evidence` in `infra/hermes/config.yaml` and fix `scripts/check_env.py` quote/profile handling
- [x] Verify local `apps/web` TypeScript/Vite build (with `/` and `/agents/`) and `scripts/check_env.py` / `control-plane` tests
- [x] Clean old M_P_A nginx clutter (`mpa.conf`) on VPS, update `/etc/nginx/sites-enabled/default` (`/agents/`, `/agent_api/telegram/webhook`, `/api/v1/agent_control/`) and reload nginx
- [x] Sync `platform` and `intiligence-mcp` cleanly to `/opt/mpa` on VPS
- [x] Generate updated `/opt/mpa/M_P_A/.env` (distinctive ports `15432/18080/18081/18090/13080`, fresh VPS secrets, password `1234` Argon2id hash, merged API keys, local Langfuse URL) and validate with `check_env.py`
- [ ] Build and start all Compose profiles (`assistant`, `telegram`, `backups`, `observability`, `evidence`) with `compose.hardened.yaml`
- [ ] Initialize local Langfuse keys if needed and verify all containers healthy
- [ ] Run End-to-End tests: Web UI + login (`1234`) + system status + projects + Hermes run + Langfuse + DB backup + Telegram webhook + host services regression check
- [ ] Update `.agent/STATE.md`
