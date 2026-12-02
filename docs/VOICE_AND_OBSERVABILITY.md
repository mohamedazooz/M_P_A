# Voice and observability integrations

This document describes the optional ElevenLabs voice provider and LangSmith tracing added to M_P_A.

## ElevenLabs voice

M_P_A keeps OpenAI Realtime as the default voice path. ElevenLabs is an optional second provider.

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
