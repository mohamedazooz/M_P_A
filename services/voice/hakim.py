"""Hakim cloud speech adapter for Arabic-first voice conversations.

The API key remains server-side. The adapter intentionally uses a fixed
provider origin and bounded timeouts; it never accepts caller-controlled URLs.
"""

from __future__ import annotations

import logging
import os

import httpx

LOGGER = logging.getLogger("voice.hakim")
BASE_URL = "https://api.tryhakim.ai/v1"


class HakimVoiceProvider:
    def __init__(self) -> None:
        self.api_key = os.environ.get("HAKIM_API_KEY", "").strip()
        self.stt_model = os.environ.get("HAKIM_STT_MODEL", "hakim-arab-v2").strip()
        self.stt_language = os.environ.get("HAKIM_STT_LANGUAGE", "auto").strip()
        self.tts_model = os.environ.get("HAKIM_TTS_MODEL", "hakim-fast-v1").strip()
        self.tts_voice_id = os.environ.get("HAKIM_TTS_VOICE_ID", "").strip()

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    @property
    def egyptian_tts_configured(self) -> bool:
        return self.enabled and bool(self.tts_voice_id)

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise RuntimeError("HAKIM_API_KEY is not configured")
        return {"Authorization": f"Bearer {self.api_key}"}

    def transcribe(self, wav_bytes: bytes) -> str | None:
        """Transcribe a completed WAV turn; None means cloud STT is disabled."""
        if not self.enabled:
            return None

        with httpx.Client(timeout=httpx.Timeout(45.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(
                f"{BASE_URL}/audio/transcriptions",
                headers=self._headers(),
                files={"file": ("voice-turn.wav", wav_bytes, "audio/wav")},
                data={
                    "model": self.stt_model,
                    "language": self.stt_language,
                    "response_format": "json",
                },
            )
        if response.status_code == 202:
            raise RuntimeError("Hakim queued this audio; use a shorter voice turn (maximum 10 minutes)")
        response.raise_for_status()
        payload = response.json()
        transcript = payload.get("text") if isinstance(payload, dict) else None
        if not isinstance(transcript, str) or not transcript.strip():
            raise RuntimeError("Hakim returned an empty transcription")
        return transcript.strip()

    def synthesize(self, text: str) -> bytes | None:
        """Return WAV speech from the configured Egyptian preset, or None if disabled."""
        if not self.enabled:
            return None
        if not self.tts_voice_id:
            raise RuntimeError(
                "HAKIM_TTS_VOICE_ID is missing; select the Yusuf Egyptian preset voice ID"
            )

        with httpx.Client(timeout=httpx.Timeout(60.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(
                f"{BASE_URL}/audio/speech",
                headers={**self._headers(), "Content-Type": "application/json"},
                json={
                    "model": self.tts_model,
                    "input": text,
                    "voice": self.tts_voice_id,
                    "response_format": "wav",
                },
            )
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if "audio/" not in content_type or not response.content:
            raise RuntimeError("Hakim returned an invalid audio response")
        return response.content


hakim_voice = HakimVoiceProvider()
