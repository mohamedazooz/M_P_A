# Session State

- **Active Focus**: Removed `OPENAI_API_KEY` from `.env`, `infra/compose.yaml`, `apps/web/nginx.conf`, and frontend voice UI; switched all live voice to ElevenLabs.
- **Changes Applied**:
  - `.env` & `infra/compose.yaml`: Removed `OPENAI_API_KEY`.
  - `apps/web/nginx.conf`: Removed `https://api.openai.com wss://api.openai.com` from CSP `connect-src`.
  - `services/control-plane/src/mpa_control_plane/main.py`: Updated `/v1/system/status` `realtime` to report `elevenlabs` readiness (`provider: "elevenlabs"`, `model: "elevenlabs-convai"`).
  - `apps/web/src/App.tsx` & `ArchitectureMap.tsx`: Replaced OpenAI Realtime WebRTC code with `<ElevenLabsVoice />` using `/v1/elevenlabs/conversation-token`.
- **Verified Live**:
  - `OPENAI_KEY_IN_ENV: False` in `mpa-control-plane`.
  - `POST /agents/v1/elevenlabs/conversation-token` -> `200 OK` (`token_len=1039`, `conversation_id=conv_6101m98hf0pwec5r5sgda5xkrw45`).
  - `GET /v1/convai/agents/agent_6601m96dp8c2fd6rhk3em3zbqb4g` -> `M_P_A Arabic Egyptian Female Agent` (`language=ar`, `tools_count=20`).
  - `GET /v1/convai/conversation/get-signed-url` -> `200 OK` (`wss://api.elevenlabs.io/...`).
  - `POST /v1/text-to-speech/EXAVITQu4vr4xnSDxMaL` -> `200 audio/mpeg` (`15925` bytes).
  - `GET /v1/user/subscription` -> `tier: free`, `20/10000` chars used.
