"""Free self-hosted voice service: Arabic STT (faster-whisper) + Piper TTS.

Internal-only service (no published host port). The control plane is the sole
caller and forwards the owner's authenticated requests here. Audio input must
be PCM16 WAV (mono preferred); decoding is done with the stdlib ``wave``
module so no PyAV/ffmpeg dependency is involved.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import secrets
import urllib.request
import wave

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from websockets.asyncio.client import connect as websocket_connect
from pydantic import BaseModel, Field

from hakim import hakim_voice

LOCAL_FALLBACK_DEFAULT = "false" if hakim_voice.egyptian_tts_configured else "true"
LOCAL_FALLBACK_VALUE = os.environ.get("MPA_VOICE_LOCAL_FALLBACK", "").strip().lower() or LOCAL_FALLBACK_DEFAULT
LOCAL_FALLBACK_ENABLED = LOCAL_FALLBACK_VALUE in {"1", "true", "yes", "on"}

MODEL_DIR = Path(os.environ.get("VOICE_MODEL_DIR", "/models"))
WHISPER_MODEL_NAME = os.environ.get("WHISPER_MODEL", "small")
WHISPER_COMPUTE_TYPE = os.environ.get("WHISPER_COMPUTE_TYPE", "int8")
CPU_THREADS = max(1, int(os.environ.get("WHISPER_CPU_THREADS", "2")))
API_TOKEN = os.environ.get("VOICE_API_TOKEN", "")
MAX_AUDIO_BYTES = 12 * 1024 * 1024
TARGET_SAMPLE_RATE = 16000

PIPER_MODEL_URL = os.environ.get(
    "PIPER_MODEL_URL",
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/ar/ar_JO/clartts/medium/ar_JO-clartts-medium.onnx",
)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_STT_MODEL = os.environ.get("GEMINI_STT_MODEL", "gemini-2.5-flash")
LOGGER = logging.getLogger("voice")
PIPER_DIR = MODEL_DIR / "piper"
_piper_file_name = Path(PIPER_MODEL_URL.split("?", 1)[0]).name or "ar_JO-clartts-medium.onnx"
PIPER_MODEL_PATH = PIPER_DIR / _piper_file_name
PIPER_CONFIG_PATH = PIPER_DIR / (_piper_file_name + ".json")

_state: dict[str, object] = {
    "whisper_model": None,
    "piper_voice": None,
    "ready": False,
    "error": None,
}
_transcribe_lock = asyncio.Lock()
_synthesize_lock = asyncio.Lock()


def _download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)  # noqa: S310 - fixed official URLs only
    tmp.replace(dest)


def _load_models() -> None:
    if not LOCAL_FALLBACK_ENABLED:
        LOGGER.info("Local Whisper/Piper fallback disabled; using configured cloud voice providers")
        _state["ready"] = True
        return
    _download(PIPER_MODEL_URL, PIPER_MODEL_PATH)
    _download(PIPER_MODEL_URL + ".json", PIPER_CONFIG_PATH)
    try:
        from piper_tts import PiperVoice  # piper >= 1.2
    except ImportError:  # pragma: no cover - older piper-tts releases
        from piper import PiperVoice  # type: ignore[no-redef]

    _state["piper_voice"] = PiperVoice.load(str(PIPER_MODEL_PATH), str(PIPER_CONFIG_PATH))

    from faster_whisper import WhisperModel

    _state["whisper_model"] = WhisperModel(
        WHISPER_MODEL_NAME,
        device="cpu",
        compute_type=WHISPER_COMPUTE_TYPE,
        cpu_threads=CPU_THREADS,
        download_root=str(MODEL_DIR / "whisper-cache"),
    )
    _state["ready"] = True


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        await asyncio.to_thread(_load_models)
    except Exception as exc:  # service stays up so /healthz can report the failure
        _state["error"] = f"{type(exc).__name__}: {exc}"
    yield


app = FastAPI(title="mpa-voice", lifespan=lifespan)


def _require_token(x_api_token: str | None) -> None:
    if API_TOKEN and (
        not isinstance(x_api_token, str)
        or not secrets.compare_digest(x_api_token, API_TOKEN)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")


def _require_ready() -> None:
    if not _state["ready"]:
        detail = _state["error"] or "models are still loading"
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)


def _decode_wav_to_16k(data: bytes) -> tuple[np.ndarray, float]:
    with wave.open(io.BytesIO(data), "rb") as wav:
        channels = wav.getnchannels()
        sampwidth = wav.getsampwidth()
        framerate = wav.getframerate()
        frames = wav.getnframes()
        if sampwidth != 2:
            raise ValueError("expected PCM16 WAV audio")
        raw = wav.readframes(frames)
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio[::channels].copy()
    duration = len(audio) / TARGET_SAMPLE_RATE if framerate == TARGET_SAMPLE_RATE else len(audio) / framerate
    if framerate != TARGET_SAMPLE_RATE and len(audio) > 1:
        x_old = np.linspace(0, len(audio) / framerate, num=len(audio))
        x_new = np.linspace(0, len(audio) / framerate, num=int(len(audio) * TARGET_SAMPLE_RATE / framerate))
        audio = np.interp(x_new, x_old, audio).astype(np.float32)
    return audio, float(duration)


def _transcribe_gemini(data: bytes) -> str | None:
    """Fast free-tier Gemini transcription; returns None to fall back to Whisper."""
    if not GEMINI_API_KEY or len(data) > 8 * 1024 * 1024:
        return None
    import base64

    body = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "Transcribe this audio exactly as spoken (Egyptian Arabic "
                            "dialect if applicable), in Arabic script. Output only the transcript."
                        )
                    },
                    {
                        "inline_data": {
                            "mime_type": "audio/wav",
                            "data": base64.b64encode(data).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"temperature": 0},
    }
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_STT_MODEL}:generateContent"
    )
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8", "ignore"))
    parts = (
        payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        if isinstance(payload, dict)
        else []
    )
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
    text = text.strip("`").strip()
    return text or None


def _run_transcribe(audio: np.ndarray) -> dict[str, object]:
    model = _state["whisper_model"]
    if model is None:
        raise RuntimeError("Hakim/Gemini STT failed and local Whisper fallback is disabled")
    segments, info = model.transcribe(
        audio,
        language="ar",
        vad_filter=True,
        beam_size=1,
        condition_on_previous_text=False,
    )
    text = "".join(segment.text for segment in segments).strip()
    return {
        "text": text,
        "language": info.language,
        "language_probability": info.language_probability,
        "duration_s": info.duration,
    }


def _run_synthesize(text: str) -> bytes:
    if hakim_voice.egyptian_tts_configured:
        try:
            cloud_audio = hakim_voice.synthesize(text)
            if cloud_audio:
                return cloud_audio
        except Exception as exc:
            LOGGER.warning("Hakim Egyptian TTS failed; using local fallback (%s)", exc)
    voice = _state["piper_voice"]
    if voice is None:
        raise RuntimeError("No speech synthesis provider is currently available")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        voice.synthesize_wav(text, wav)
    return buffer.getvalue()


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.get("/healthz")
async def healthz() -> dict[str, object]:
    if not _state["ready"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(_state["error"] or "loading"),
        )
    return {
        "status": "ok",
        "whisper_model": WHISPER_MODEL_NAME,
        "piper_ready": _state["piper_voice"] is not None,
        "whisper_ready": _state["whisper_model"] is not None,
        "hakim_stt_enabled": hakim_voice.enabled,
        "hakim_egyptian_tts_configured": hakim_voice.egyptian_tts_configured,
        "local_fallback_enabled": LOCAL_FALLBACK_ENABLED,
    }


@app.websocket("/stt-stream")
async def stt_stream(websocket: WebSocket) -> None:
    """Privately proxy the browser's realtime STT frames to Hakim."""
    supplied = websocket.headers.get("x-api-token", "")
    if not API_TOKEN or not secrets.compare_digest(supplied, API_TOKEN):
        await websocket.close(code=4401, reason="invalid service token")
        return
    if not hakim_voice.enabled:
        await websocket.close(code=1013, reason="Hakim STT is not configured")
        return

    await websocket.accept(subprotocol="mpa-hakim-stt-v1")
    api_key = hakim_voice.api_key
    upstream_url = "wss://api.tryhakim.ai/v1/audio/transcriptions/stream"
    try:
        async with websocket_connect(
            upstream_url,
            additional_headers={"Authorization": f"Bearer {api_key}"},
            open_timeout=10,
            ping_interval=20,
            ping_timeout=20,
            max_size=2 * 1024 * 1024,
        ) as upstream:
            async def browser_to_hakim() -> None:
                while True:
                    message = await websocket.receive()
                    if message.get("type") == "websocket.disconnect":
                        return
                    text_frame = message.get("text")
                    if isinstance(text_frame, str):
                        await upstream.send(text_frame)
                    elif message.get("bytes") is not None:
                        await websocket.close(code=1003, reason="JSON text frames required")
                        return

            async def hakim_to_browser() -> None:
                async for message in upstream:
                    if isinstance(message, str):
                        await websocket.send_text(message)
                    else:
                        await websocket.send_bytes(message)

            tasks = {
                asyncio.create_task(browser_to_hakim()),
                asyncio.create_task(hakim_to_browser()),
            }
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                error = task.exception()
                if error and not isinstance(error, WebSocketDisconnect):
                    raise error
    except WebSocketDisconnect:
        return
    except Exception as exc:
        LOGGER.warning("Hakim realtime STT bridge failed (%s)", exc)
        try:
            await websocket.send_json({
                "type": "error",
                "code": "upstream_unavailable",
                "message": "تعذر الاتصال بخدمة الصوت. جرّب تاني.",
            })
        except Exception:
            pass
        try:
            await websocket.close(code=1011, reason="voice upstream unavailable")
        except Exception:
            pass


@app.post("/transcribe")
async def transcribe(
    request: Request,
    x_api_token: str | None = Header(default=None, alias="X-Api-Token"),
) -> dict[str, object]:
    _require_token(x_api_token)
    _require_ready()
    data = await request.body()
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_TOO_LARGE, detail="audio too large")
    if len(data) < 1000:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="audio is empty")
    try:
        audio, duration = _decode_wav_to_16k(data)
    except (wave.Error, ValueError, EOFError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"invalid WAV audio: {exc}"
        ) from exc
    if len(audio) < TARGET_SAMPLE_RATE // 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="audio is too short")
    def _chain() -> dict[str, object]:
        try:
            hakim_text = hakim_voice.transcribe(data)
        except Exception as exc:
            LOGGER.warning("Hakim Arabic STT failed; trying configured fallback (%s)", exc)
            hakim_text = None
        if hakim_text:
            return {
                "text": hakim_text,
                "language": "ar",
                "language_probability": 1.0,
                "backend": "hakim-arab-v2",
            }
        try:
            gemini_text = _transcribe_gemini(data)
        except Exception as exc:  # fall back to the local Whisper model
            LOGGER.warning("Gemini STT failed (%s); falling back to Whisper", exc)
            gemini_text = None
        if gemini_text:
            return {
                "text": gemini_text,
                "language": "ar",
                "language_probability": 1.0,
                "backend": "gemini",
            }
        result = _run_transcribe(audio)
        result["backend"] = "whisper-small"
        return result

    async with _transcribe_lock:
        result = await asyncio.to_thread(_chain)
    result["duration_s"] = duration
    return result


@app.post("/synthesize")
async def synthesize(
    payload: SynthesizeRequest,
    x_api_token: str | None = Header(default=None, alias="X-Api-Token"),
) -> Response:
    _require_token(x_api_token)
    _require_ready()
    async with _synthesize_lock:
        audio = await asyncio.to_thread(_run_synthesize, payload.text)
    return Response(content=audio, media_type="audio/wav")
