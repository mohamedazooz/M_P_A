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

For substantial changes, ask Hermes to research official documentation and maintained open-source implementations, create a structured draft plan with references, tasks, priorities, and acceptance criteria, and show you the plan ID. Explicitly approve before execution. Approved plans execute through the existing DBOS workflow and OpenHands worker. No automatic merge or deployment is enabled.

Telegram can also accept voice messages and media supported by the Hermes adapter. Tool progress and final responses are delivered according to the Hermes Telegram display configuration.

## Telegram alerts, alternative solutions, and buttons

The operations dashboard bot sends proactive Telegram alerts when a task reaches a failure state (`failed`, `tests_failed`, `dispatch_failed`).

Each alert message includes inline action buttons with alternative solutions:

- 🔄 جرب مرة أخرى — retry the failed task (`alert:retry:<task_id>`).
- 🧩 قسم إلى مهام أصغر — split the task into smaller sub-tasks (`alert:decompose:<task_id>`).
- 🗑️ تجاهل هذا التنبيه — dismiss the alert (`alert:dismiss`).

The pinned board message also carries an inline button row with a
`🌐 افتح التطبيق` button that opens the web app (`MPA_WEB_UI_URL`, default
`http://127.0.0.1:8081`).

When the user taps an alert button, the dashboard answers the callback and
re-renders the board. The human's next reply or button tap is the choice; the
agent should then answer in plain language (no raw internal formatting such as
`Q1` markers or brackets) and proceed with the chosen alternative.

## Security and troubleshooting

- Never paste the bot token into a public issue, commit, prompt, or log.
- If the token was exposed, revoke it with @BotFather and replace it in `.env`.
- If the bot does not respond, check that the numeric ID is correct and inspect `docker logs mpa-hermes --tail 100`.
- Do not start a second Hermes gateway with the same Telegram token; Telegram long polling permits only one active consumer for a bot token.
