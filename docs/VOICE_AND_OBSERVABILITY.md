# GPT-Live voice and observability

## Native GPT-Live voice

M_P_A uses the native GPT-Live 1.2 session API for the default voice experience. The default voice is yomna, documented as a natural feminine Egyptian Arabic voice. The browser connects using WebRTC; the Control Plane creates the session and returns only the session ID and SDP answer. The permanent OpenAI API key never reaches the browser.

Configure the following in the ignored server-side .env:

~~~dotenv
OPENAI_API_KEY=
OPENAI_LIVE_MODEL=gpt-live-1.2
OPENAI_LIVE_VOICE=yomna
~~~

The default voice path requires no Hakim API key, separate STT/TTS provider, local Whisper model, or Piper model. The old local speech-service container is not part of the Compose stack.

GPT-Live handles live speech, turn-taking, transcript streaming, and interruption. For work that needs research, current sources, project memory, MCP tools, repository inspection, or coding execution, GPT-Live delegates through a trusted sideband WebSocket to the existing Hermes run gateway. The selected M_P_A mode, project slug, session context, enabled skills, and established task policy are preserved. The sideband stays server-side; the browser does not receive a general-purpose backend tool interface.

The default prompt gives the voice assistant a calm, natural Egyptian Arabic female persona named Leila. The voice itself is Yomna. Adjust the persona instructions in the Control Plane's GPT-Live session prompt; do not expose provider credentials or backend policy in the browser.

## LangSmith tracing

LangSmith export is optional and disabled by default:

~~~dotenv
MPA_TRACING_ENABLED=false
MPA_TRACING_SAMPLE_RATE=0.05
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=mpa
~~~

After rotating any previously exposed key, add the new key to the ignored local .env file and explicitly set MPA_TRACING_ENABLED=true to enable traces. The exporter accepts only the official LangSmith SaaS HTTPS origins (US, EU, APAC, AWS) so the API key cannot be redirected to an arbitrary endpoint. It sends OTLP traces to the LangSmith trace endpoint for the selected project.

Current instrumentation is privacy-minimal: HTTP method, route template, status, service name, project slug, and opaque task ID only. It does not attach prompt text, model input/output, request/response bodies, headers, query strings, source code, or diffs. W3C trace context is passed from the Control Plane through the internal task dispatcher; DBOS 3.7 uses its native PropagateOtelContext option to persist only trace context in workflow metadata and rejoin spans after queue handoff or recovery. enable_otlp is enabled only when the optional exporter has been configured. Sampling is low by default. Export is best-effort; tracing outages must not affect API or worker execution.

M_P_A already includes Langfuse integration for Hermes. Keep Langfuse for Hermes-specific telemetry unless there is a deliberate migration plan. Avoid enabling duplicate full-payload tracing in Langfuse and LangSmith. LangSmith currently observes M_P_A's API/orchestration and coding-workflow lifecycle; it does not claim to capture every model span produced inside the upstream Hermes or OpenHands runtimes.

## Coding task test gate

A repository task must pass its configured MPA_TEST_COMMAND before the GitHub PR broker is called. A missing test command is treated as skipped and blocks PR publication by default. Configure a meaningful command for the target repository. The explicit escape hatch MPA_ALLOW_UNVERIFIED_PULL_REQUESTS=true permits skipped tests and records a warning event; it must remain false for normal operation.

The test process runs with service credentials removed from its environment. Do not weaken the environment sanitizer to make tests access provider keys.
