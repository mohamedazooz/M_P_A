# M_P_A Web Client

The web client provides owner login, Hermes text chat, durable task/run events, and a native GPT-Live 1.2 full-duplex voice surface.

## Native GPT-Live voice

The Voice Mini App uses OpenAI's Live WebRTC session API with gpt-live-1.2 and the yomna built-in natural feminine Egyptian Arabic voice. The browser requests microphone permission, negotiates WebRTC SDP through the authenticated Control Plane, and receives live audio and transcript events. The browser never receives the permanent OpenAI API key.

The Control Plane attaches a trusted server-side sideband WebSocket to each live session. GPT-Live delegates research, project memory, tool use, and coding work through that connection to the existing Hermes runtime. Hermes remains responsible for M_P_A skills, MCP integrations, project isolation, DBOS/OpenHands tasks, and GitHub PR policy.

Configure only the following in the ignored server-side .env:

~~~dotenv
OPENAI_API_KEY=
OPENAI_LIVE_MODEL=gpt-live-1.2
OPENAI_LIVE_VOICE=yomna
~~~

The API key must remain server-side. No Hakim API key, separate STT key, or separate TTS key is required. Live voice requires HTTPS (localhost is also a secure context), microphone permission, and an OpenAI API key with access to GPT-Live sessions.

## Local development

From the repository root:

~~~bash
cd apps/web
npm ci
npm run dev
~~~

Vite proxies /v1 and /healthz to the local Control Plane. The Dockerfile builds static assets and serves them with Nginx. Nginx proxies /v1 to the private Control Plane and disables buffering for SSE run events. The web container is published only on loopback; terminate TLS at the host reverse proxy before exposing it publicly.
