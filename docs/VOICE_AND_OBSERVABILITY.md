# Voice and observability integrations

This document describes the optional ElevenLabs voice provider and LangSmith tracing added to M_P_A.

## ElevenLabs voice

M_P_A's default Voice Mini App path is Hakim streaming STT/TTS with Hermes as the sole conversational agent. OpenAI Realtime and ElevenLabs are optional alternative integrations.

Configure only these variables in the local, ignored `.env` file:

```dotenv
ELEVENLABS_API_KEY=replace-with-a-new-rotated-key
ELEVENLABS_AGENT_ID=your-private-agent-id
```

The Control Plane exposes an authenticated `POST /v1/elevenlabs/conversation-token` endpoint. It calls the fixed official API origin `https://api.elevenlabs.io/v1/convai/conversation/token`, passes the server-side API key in `xi-api-key`, and returns only the short-lived conversation token. The browser uses `@elevenlabs/react` with WebRTC and never receives the permanent account key. Responses are marked `Cache-Control: no-store`.

Do not set `ELEVENLABS_ENDPOINT` to an arbitrary host. The custom URL `https://www.manhattanschool.net/agents` is not an ElevenLabs API origin and is not used by this integration. Keep the voice agent private. This is a standalone ElevenLabs conversational agent, not a voice transport for Hermes: its replies do not run through Hermes, and it cannot access M_P_A projects or coding tools. Until M_P_A implements a user-bound server-side tool bridge, configure the agent as conversational-only and do not attach write-capable tools, webhooks, or repository actions to it.

ElevenLabs usage is a separate provider service and may incur per-minute/LLM charges. The OpenAI Realtime and text-chat paths remain available as alternatives. The ElevenLabs webhook secret is not currently consumed by M_P_A; do not configure post-call transcription/audio webhooks until a signed, replay-resistant, idempotent receiver and retention policy are implemented. If webhooks are later enabled, verify the raw request body using the official `ElevenLabs-Signature` HMAC method and deduplicate on conversation/event identifiers.

## LangSmith tracing

LangSmith export is optional and disabled by default:

```dotenv
MPA_TRACING_ENABLED=false
MPA_TRACING_SAMPLE_RATE=0.05
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=mpa
```

After rotating any previously exposed key, add the new key to the ignored local `.env` file and explicitly set `MPA_TRACING_ENABLED=true` to enable traces. The exporter accepts only the official LangSmith SaaS HTTPS origins (US, EU, APAC, AWS) so the API key cannot be redirected to an arbitrary endpoint. It sends OTLP traces to the LangSmith trace endpoint for the selected project.

Current instrumentation is privacy-minimal: HTTP method, route template, status, service name, project slug, and opaque task ID only. It does not attach prompt text, model input/output, request/response bodies, headers, query strings, source code, or diffs. W3C trace context is passed from the Control Plane through the internal task dispatcher; DBOS 3.7 uses its native PropagateOtelContext option to persist only trace context in workflow metadata and rejoin spans after queue handoff or recovery. enable_otlp is enabled only when the optional exporter has been configured. Sampling is low by default. Export is best-effort; tracing outages must not affect API or worker execution.

M_P_A already includes Langfuse integration for Hermes. Keep Langfuse for Hermes-specific telemetry unless there is a deliberate migration plan. Avoid enabling duplicate full-payload tracing in Langfuse and LangSmith. LangSmith currently observes M_P_A's API/orchestration and coding-workflow lifecycle; it does not claim to capture every model span produced inside the upstream Hermes or OpenHands runtimes.

## Coding task test gate

A repository task must pass its configured `MPA_TEST_COMMAND` before the GitHub PR broker is called. A missing test command is now treated as skipped and blocks PR publication by default. Configure a meaningful command for the target repository. The explicit escape hatch `MPA_ALLOW_UNVERIFIED_PULL_REQUESTS=true` permits skipped tests and records a warning event; it must remain false for normal operation.

The test process runs with service credentials removed from its environment. Do not weaken the environment sanitizer to make tests access provider keys.


## Hakim Egyptian voice (free online tier)

The M_P_A Voice Mini App uses the existing Hermes runtime as its only conversational brain. Hakim provides Arabic-first transcription and Egyptian preset speech while keeping the permanent key inside the private `voice` container. The persistent live WebSocket requires Hakim STT and fails closed if the key or provider is unavailable. The older one-shot transcription/synthesis endpoints retain Gemini/Whisper STT and local Piper TTS fallbacks when the local models are enabled.

Configure the following in the ignored server-side `.env`:

```dotenv
HAKIM_API_KEY=
HAKIM_STT_MODEL=hakim-arab-v2
HAKIM_STT_LANGUAGE=auto
HAKIM_TTS_MODEL=hakim-fast-v1
HAKIM_TTS_VOICE_ID=
# Optional: true loads local Whisper/Piper fallback; blank selects it automatically.
MPA_VOICE_LOCAL_FALLBACK=
```

Create a Hakim API key from [Hakim](https://tryhakim.ai/). For TTS, list the Egyptian presets and copy the stable ID for **Yusuf Egyptian**:

```bash
curl -sS 'https://api.tryhakim.ai/v1/audio/voices' \
  -H "Authorization: Bearer $HAKIM_API_KEY"
```

Find the preset whose slug is `yusuf-egyptian` (Egyptian conversational voice) and set its `id` as `HAKIM_TTS_VOICE_ID`. The speech API also accepts a voice slug, but the stable ID is preferred. The Hakim API key needs both `stt:write` and `tts:write` scopes for this combined voice path. The current service asks Hakim for WAV audio so the browser's existing Web Audio playback path can decode it. The API key is passed only to the internal voice service and must never be placed in Vite variables or browser storage. When both the Hakim key and Egyptian voice ID are configured, local Whisper/Piper loading is skipped by default to save VPS RAM and disk; set `MPA_VOICE_LOCAL_FALLBACK=true` to retain the local fallback at higher resource cost.

Rebuild/restart the assistant stack after editing `.env`:

```bash
docker compose --env-file .env -f infra/compose.yaml --profile assistant up -d --build voice control-plane web
```

The free Hakim prototype tier currently advertises 10,000 monthly credits, a 10-requests-per-minute rate limit, no credit card, and the preset catalogue. It is a capped evaluation tier, not unlimited production voice. Monitor the provider usage page and configure its overage/hard-cap controls. When local fallback is enabled, M_P_A can fall back to Piper/Whisper; with cloud-only mode, a Hakim failure or exhausted quota returns an error instead of silently starting a local model.

Hermes uses the model role already selected in M_P_A Settings. The repository's documented default is OpenRouter Particle-1 Free, but a different configured role/provider may have its own usage charges; verify the active role before assuming every inference is free. Hakim handles only speech recognition and speech generation, not the agent's reasoning or project tools.

The Voice Mini App uses a continuous microphone session, partial Hakim transcripts, local VAD, Hermes-run replies, sentence-sized Hakim TTS chunks, and barge-in cancellation. OpenAI Realtime remains an optional separate WebRTC path and still requires its own provider credential.

Official references:
- [Hakim pricing](https://tryhakim.ai/en/pricing)
- [Hakim streaming guide](https://tryhakim.ai/en/docs/guides/streaming)
- [Hakim API reference](https://api.tryhakim.ai/docs)


## Full-duplex live voice (Hakim STT + Hermes + Hakim TTS)

The Voice Mini App now supports a persistent browser microphone session. The browser sends PCM16 mono 16 kHz speech frames to the same-origin Control Plane WebSocket at `/v1/voice/stream`. A local VAD gate sends only speech, retaining approximately 180 ms of pre-roll and committing each utterance after 650 ms of detected silence. Hakim returns interim `transcription.delta` events and a final `transcription.done` event. Each final utterance starts the existing Hermes run/event stream; Hermes remains the only agent brain and still applies the active M_P_A model role, memory, tools, and execution policy.

The Control Plane validates the owner session, same-origin request, and CSRF token carried as a WebSocket subprotocol before proxying to the private voice container. The private container attaches the Hakim Bearer key server-side. Neither the browser nor the WebSocket URL receives the permanent key. Nginx forwards WebSocket upgrades on `/v1/`.

The microphone uses browser echo cancellation/noise suppression and stays open while Hakim TTS plays. Speech detected over the local VAD threshold while Hermes is speaking cancels the current TTS stream and requests cancellation of the active Hermes run, enabling barge-in. A headset is recommended in noisy speaker environments to reduce acoustic echo. Muting stops microphone frames from being sent.

Rebuild the affected services after deploying the PR:

```bash
docker compose --env-file .env -f infra/compose.yaml --profile assistant up -d --build voice control-plane web
```

This uses one long-lived STT WebSocket per live conversation. Audio is gated locally so idle silence is not continuously uploaded or billed; Hakim's STT session still uses the provider's current free-tier quota and monthly audio allowance. TTS and Hermes inference consume their own provider quotas independently.
