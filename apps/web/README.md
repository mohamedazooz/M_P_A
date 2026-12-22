# M_P_A Web Client

The web client provides owner login, Hermes text chat, live task/run events, and a full-duplex Hakim STT/TTS voice surface backed by Hermes.

## Local development

1. Start the Control Plane from the M_P_A repository root on 127.0.0.1:8080.
2. In this directory run npm install.
3. Run npm run dev.
4. Open http://127.0.0.1:5173.

Vite proxies /v1 and /healthz to the local Control Plane. The browser uses an HttpOnly signed session cookie and an in-memory CSRF token; no M_P_A service token, Hermes API key, or OpenAI API key is embedded in the bundle.

## Production

The Dockerfile builds static assets and serves them with Nginx. Nginx proxies /v1 to the private Control Plane and disables buffering for SSE run events. The web container is published only on loopback; terminate TLS at the host reverse proxy before exposing it publicly.

Hakim live voice requires HTTPS (localhost is also a secure context), microphone permission, HAKIM_API_KEY, and the stable voice ID for an Egyptian Hakim preset in the server-side .env. The browser never receives the Hakim key. OpenAI Realtime remains optional.

## Note
This change was made via automated build/PR workflow.
