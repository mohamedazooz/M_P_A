# Telegram access for M_P_A

M_P_A uses the existing Hermes gateway as the Telegram adapter. Telegram and the web dashboard therefore share the same Hermes agent, MCP tools, registered projects, project memory, and DBOS/OpenHands execution pipeline. Do not run a second bot process with the same token.

## Configure credentials

1. Create a bot with Telegram's official @BotFather and copy its token.
2. Obtain your numeric Telegram user ID with `@userinfobot`. This is the human owner's numeric ID, not the bot's username (for example `@Ownthesignals_bot`) and not the bot's own chat identity.
3. If a bot token has ever been pasted into a chat, issue `/revoke` with `@BotFather` and generate a replacement before using it. Do not reuse an exposed token.
4. Put these values in the repository-root `.env` file:
   - `TELEGRAM_BOT_TOKEN=<BotFather token>`
   - `TELEGRAM_ALLOWED_USERS=<your numeric Telegram user ID>`
5. Never set `GATEWAY_ALLOW_ALL_USERS=true` or `TELEGRAM_ALLOW_ALL_USERS=true` on a public bot. Keep the allowlist restricted to your own numeric ID.
6. Restart only the Hermes gateway after saving the values:
   `docker compose --env-file .env -f infra/compose.yaml --profile assistant up -d --no-deps --force-recreate hermes`

The repository compose file already passes both variables to the Hermes container. The bot remains inactive while the token is blank.

## Use one bot for several projects

- Start with `/help` in the private chat.
- Send `/topic` to enable multi-session private-chat topics when supported by the Telegram bot/client, then create one topic per project.
- Name topics clearly, for example `Solana HFT`, `M_P_A`, or `Intiligence MCP`.
- In a topic, ask Hermes to list registered projects and bind the conversation to the exact project slug. If the topic's project is ambiguous, Hermes must ask rather than guessing.
- Each topic is a separate Hermes session. Project-specific facts and decisions are stored only in that project's memory through the M_P_A MCP tools.
- You can still use the root chat for general questions that are not tied to a repository.

## How to work

For substantial changes, ask Hermes to research official documentation and maintained open-source implementations, create a structured plan with references, tasks, priorities, and acceptance criteria, and show you the plan ID. In continuous mode routine project-scoped work starts automatically through the existing DBOS workflow and OpenHands worker. Merge, production deployment, destructive data changes and infrastructure/credential changes still require your explicit decision.

Telegram can also accept voice messages and media supported by the Hermes adapter. Tool progress and final responses are delivered according to the Hermes Telegram display configuration.

## Telegram alerts and the Mini App

The same single bot handles the conversation and proactive M_P_A notifications.
Hermes is the only inbound update consumer for chat, voice notes, files and commands.
The task-worker notifier uses the same TELEGRAM_BOT_TOKEN only to send outbound
status and incident messages. It does not call getUpdates, setWebhook or deleteWebhook.

Set TELEGRAM_HOME_CHANNEL to a numeric private-chat or group ID. For one private
owner, the notifier can fall back to the single TELEGRAM_ALLOWED_USERS entry.

Failure alerts link directly to the affected task in the existing web app / Mini App.
Open that task to inspect logs and choose a real action. The previous Retry and
Decompose buttons were not wired to actual Control Plane operations and have been
removed rather than displaying a false success response.

Configure the Telegram bot Main Mini App / Menu Button in BotFather to the existing
HTTPS MPA_WEB_UI_URL (currently https://mpa.manhattanschool.net/). The bot must be started by the
owner at least once before it can send a private chat message.

## Security and troubleshooting

- Never paste the bot token into a public issue, commit, prompt, or log.
- If the token was exposed, revoke it with @BotFather and replace it in `.env`.
- If the bot does not respond, check that the numeric ID is correct and inspect `docker logs mpa-hermes --tail 100`.
- Do not start a second Hermes gateway with the same Telegram token; Telegram long polling permits only one active consumer for a bot token.

### Polling conflict (409) runbook

Symptom in `docker logs mpa-hermes`: `Conflict: terminated by other getUpdates request`, `telegram_polling_conflict`, or `bot token still polled elsewhere`. Another process is polling the same bot token: a leftover gateway, a host-mode `gateway run`, a local Docker stack, or another machine. Telegram long polling allows exactly one consumer per token, so two pollers keep terminating each other's sessions.

1. On the VPS, run `bash scripts/telegram_poll_guard.sh`. It must report exactly one gateway process inside `mpa-hermes`, no host-mode gateway, and no polling conflict after the last `Connected to Telegram` line.
2. The guard prints a token fingerprint (SHA-256 prefix, never the token) per container. `mpa-hermes`, `mpa-telegram-notifier`, and `mpa-control-plane` legitimately share the production fingerprint: only Hermes polls, the other two are send-only. Any other gateway running anywhere with the `mpa-hermes` fingerprint is the competing poller — stop it.
3. After stopping the competing poller, restart the gateway (`docker restart mpa-hermes`) and wait for `Connected to Telegram (polling mode)` in the log. First boot can take several minutes; plugin load timeouts during boot are not fatal by themselves.
4. Never run a Hermes gateway locally (host process or local Docker) with the production bot token. Local development must use a separate BotFather bot token in the local `.env`; leave `TELEGRAM_BOT_TOKEN` blank locally if no development bot exists yet (the bot stays inactive while the token is blank). The production token belongs only in the VPS `.env`.
5. If the production token was pasted into a chat or otherwise shared, revoke it with BotFather `/revoke`, issue a new token, update only the VPS `.env`, and restart Hermes.
