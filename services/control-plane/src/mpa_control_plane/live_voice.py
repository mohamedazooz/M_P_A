"""Server-side GPT-Live sideband connection for M_P_A.

The browser owns the WebRTC media connection. This module attaches the trusted
Control Plane to the same Live session and routes client delegations through
the existing Hermes gateway, preserving M_P_A project, memory and task policy.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from websockets.asyncio.client import connect as websocket_connect

LOGGER = logging.getLogger("mpa.live_voice")

TranscriptEntry = dict[str, Any]
BackendHandler = Callable[[str, str, str], Awaitable[str]]

_ACTIVE_TASKS: set[asyncio.Task[None]] = set()
_MAX_DELEGATIONS_PER_SESSION = 3
_MAX_TRANSCRIPT_ENTRIES = 160
_MAX_CONTEXT_CHARS = 6_000


class LiveSessionSupervisor:
    def __init__(self, session_id: str, api_key: str, backend_handler: BackendHandler) -> None:
        self.session_id = session_id
        self.api_key = api_key
        self.backend_handler = backend_handler
        self.transcript: deque[TranscriptEntry] = deque(maxlen=_MAX_TRANSCRIPT_ENTRIES)
        self.seen_event_ids: deque[str] = deque(maxlen=512)
        self.seen_event_set: set[str] = set()
        self.delegations: dict[str, asyncio.Task[None]] = {}
        self.send_lock = asyncio.Lock()
        self.connection: Any = None

    async def send(self, event_type: str, delegation_id: str, content: str) -> None:
        connection = self.connection
        if connection is None:
            return
        event = {
            "type": event_type,
            "event_id": str(uuid.uuid4()),
            "delegation_id": delegation_id,
            "content": content,
        }
        async with self.send_lock:
            await connection.send(json.dumps(event, ensure_ascii=False))

    def _deduplicate(self, event: dict[str, Any]) -> bool:
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            return False
        if event_id in self.seen_event_set:
            return True
        if len(self.seen_event_ids) == self.seen_event_ids.maxlen:
            expired = self.seen_event_ids[0]
            self.seen_event_set.discard(expired)
        self.seen_event_ids.append(event_id)
        self.seen_event_set.add(event_id)
        return False

    def _record_transcript(self, event: dict[str, Any]) -> None:
        event_type = event.get("type")
        if event_type not in {"session.input_transcript.delta", "session.output_transcript.delta"}:
            return
        delta = event.get("delta")
        if not isinstance(delta, str) or not delta:
            return
        self.transcript.append(
            {
                "role": "user" if event_type == "session.input_transcript.delta" else "assistant",
                "delta": delta,
                "start_ms": event.get("start_ms"),
                "end_ms": event.get("end_ms"),
            }
        )

    def _delegation_input(self, offset_ms: int | None) -> tuple[str, str]:
        entries = list(self.transcript)
        if offset_ms is not None:
            entries = [
                entry for entry in entries
                if not isinstance(entry.get("end_ms"), (int, float))
                or entry["end_ms"] <= offset_ms + 500
            ]

        latest_user_index = next(
            (index for index in range(len(entries) - 1, -1, -1) if entries[index]["role"] == "user"),
            None,
        )
        if latest_user_index is None:
            return "", ""

        previous_assistant_index = next(
            (
                index for index in range(latest_user_index - 1, -1, -1)
                if entries[index]["role"] == "assistant"
            ),
            -1,
        )
        current_turn = entries[previous_assistant_index + 1 : latest_user_index + 1]
        user_text = "".join(
            entry["delta"] for entry in current_turn if entry["role"] == "user"
        ).strip()

        context_lines = []
        for entry in entries[-48:]:
            label = "User" if entry["role"] == "user" else "Assistant"
            context_lines.append(f"{label}: {entry['delta']}")
        context = "\n".join(context_lines)[-_MAX_CONTEXT_CHARS:]
        return user_text, context

    async def _execute_delegation(self, delegation_id: str, user_text: str, context: str) -> None:
        try:
            # Suppress a generic spoken acknowledgement while the backend is working.
            await self.send("session.thinking.append", delegation_id, "جارٍ تنفيذ الطلب ومراجعة السياق والصلاحيات والنتائج.")
            work = asyncio.create_task(self.backend_handler(user_text, context, delegation_id))
            done, _ = await asyncio.wait({work}, timeout=18.0)
            if not done:
                await self.send(
                    "session.commentary.append",
                    delegation_id,
                    "بدأت تنفيذ طلبك ومراجعة السياق والأدوات المطلوبة.",
                )
            result = await work
            spoken_result = result.strip()[:1_400] or "انتهيت من معالجة الطلب، لكن لم يصلني ملخص قابل للعرض."
            await self.send("session.commentary.append", delegation_id, spoken_result)
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("GPT-Live delegation failed (session=%s)", self.session_id)
            try:
                await self.send(
                    "session.commentary.append",
                    delegation_id,
                    "واجهت مشكلة أثناء تنفيذ الطلب من خلال M_P_A. لم أعتبره مكتملًا؛ جرّب تاني أو راجع لوحة المهام.",
                )
            except Exception:
                LOGGER.debug("Could not report delegation failure to live session", exc_info=True)
        finally:
            self.delegations.pop(delegation_id, None)

    async def _handle_event(self, event: dict[str, Any]) -> bool:
        if self._deduplicate(event):
            return False

        self._record_transcript(event)
        event_type = event.get("type")
        if event_type == "session.delegation.created":
            delegation = event.get("delegation")
            if not isinstance(delegation, dict) or delegation.get("target") != "client":
                return False
            delegation_id = delegation.get("id")
            if not isinstance(delegation_id, str) or not delegation_id:
                LOGGER.warning("Ignoring GPT-Live delegation with no ID")
                return False
            if delegation_id in self.delegations:
                return False
            if len(self.delegations) >= _MAX_DELEGATIONS_PER_SESSION:
                await self.send(
                    "session.commentary.append",
                    delegation_id,
                    "عندي طلبات تنفيذ متزامنة بالفعل. خلّينا نكمل واحدًا تلو الآخر حتى لا تتداخل النتائج.",
                )
                return False

            offset = event.get("offset_ms")
            offset_ms = int(offset) if isinstance(offset, (int, float)) else None
            user_text, context = self._delegation_input(offset_ms)
            if not user_text:
                await self.send(
                    "session.commentary.append",
                    delegation_id,
                    "لم أستطع التقاط نص طلبك بوضوح من التفريغ الصوتي. ممكن تقوله مرة تانية؟",
                )
                return False

            task = asyncio.create_task(self._execute_delegation(delegation_id, user_text, context))
            self.delegations[delegation_id] = task
            return False

        if event_type in {"session.closed", "session.ended"}:
            return True
        return False

    async def run(self) -> None:
        url = f"wss://api.openai.com/v1/live/sessions/{self.session_id}/attach"
        try:
            async with websocket_connect(
                url,
                additional_headers={"Authorization": f"Bearer {self.api_key}"},
                open_timeout=10,
                ping_interval=20,
                ping_timeout=20,
                max_size=2 * 1024 * 1024,
            ) as connection:
                self.connection = connection
                async for raw_event in connection:
                    try:
                        event = json.loads(raw_event)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if isinstance(event, dict) and await self._handle_event(event):
                        break
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER.exception("GPT-Live sideband disconnected (session=%s)", self.session_id)
        finally:
            self.connection = None
            for task in list(self.delegations.values()):
                task.cancel()
            if self.delegations:
                await asyncio.gather(*self.delegations.values(), return_exceptions=True)
            self.delegations.clear()


def start_live_sideband(session_id: str, api_key: str, backend_handler: BackendHandler) -> asyncio.Task[None]:
    """Start and retain a sideband supervisor for the life of the request loop."""
    supervisor = LiveSessionSupervisor(session_id, api_key, backend_handler)
    task = asyncio.create_task(supervisor.run(), name=f"mpa-live-sideband-{session_id}")
    _ACTIVE_TASKS.add(task)
    task.add_done_callback(_ACTIVE_TASKS.discard)
    return task
