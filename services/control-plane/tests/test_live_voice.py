import asyncio
import json

import pytest

from mpa_control_plane.live_voice import LiveSessionSupervisor


class FakeSidebandConnection:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def send(self, message: str) -> None:
        self.messages.append(json.loads(message))


def add_transcript(supervisor: LiveSessionSupervisor, role: str, delta: str, start: int, end: int) -> None:
    event_type = (
        "session.input_transcript.delta"
        if role == "user"
        else "session.output_transcript.delta"
    )
    supervisor._record_transcript({
        "type": event_type,
        "event_id": f"{role}-{start}",
        "delta": delta,
        "start_ms": start,
        "end_ms": end,
    })


def test_delegation_input_selects_latest_user_turn_and_keeps_context() -> None:
    supervisor = LiveSessionSupervisor("live_test", "server-key", _unused_backend)

    add_transcript(supervisor, "user", "افتح ريبو سولانا", 100, 600)
    add_transcript(supervisor, "assistant", "هراجع آخر حالة للمشروع.", 700, 1200)
    add_transcript(supervisor, "user", "وشغّل ", 1300, 1550)
    add_transcript(supervisor, "user", "الاختبارات", 1550, 1900)

    user_text, context = supervisor._delegation_input(1950)

    assert user_text == "وشغّل الاختبارات"
    assert "افتح ريبو سولانا" in context
    assert "هراجع آخر حالة للمشروع." in context


def test_delegation_input_does_not_include_transcript_after_offset() -> None:
    supervisor = LiveSessionSupervisor("live_test", "server-key", _unused_backend)

    add_transcript(supervisor, "user", "افحص الملف", 100, 450)
    add_transcript(supervisor, "user", "لا تنفذ أي تعديل", 900, 1300)

    user_text, _ = supervisor._delegation_input(600)

    assert user_text == "افحص الملف"


@pytest.mark.asyncio
async def test_client_delegation_routes_verified_result_and_deduplicates_event() -> None:
    calls: list[tuple[str, str, str]] = []

    async def backend(user_text: str, context: str, delegation_id: str) -> str:
        calls.append((user_text, context, delegation_id))
        return "تم فحص المشروع والاختبارات نجحت."

    supervisor = LiveSessionSupervisor("live_test", "server-key", backend)
    connection = FakeSidebandConnection()
    supervisor.connection = connection
    add_transcript(supervisor, "user", "افحص مشروع M_P_A", 100, 650)

    event = {
        "type": "session.delegation.created",
        "event_id": "evt-1",
        "offset_ms": 700,
        "delegation": {
            "id": "del-1",
            "type": "delegation",
            "target": "client",
        },
    }

    assert await supervisor._handle_event(event) is False
    tasks = list(supervisor.delegations.values())
    assert len(tasks) == 1
    await asyncio.gather(*tasks)

    # Replayed sideband events must not start the same backend action twice.
    assert await supervisor._handle_event(event) is False
    assert len(calls) == 1
    assert calls[0][0] == "افحص مشروع M_P_A"
    assert calls[0][2] == "del-1"
    assert [message["type"] for message in connection.messages] == [
        "session.thinking.append",
        "session.commentary.append",
    ]
    assert all(message["delegation_id"] == "del-1" for message in connection.messages)
    assert connection.messages[1]["content"] == "تم فحص المشروع والاختبارات نجحت."


async def _unused_backend(user_text: str, context: str, delegation_id: str) -> str:
    raise AssertionError("The backend should not be called by these unit tests.")
