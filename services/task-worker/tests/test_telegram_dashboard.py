from mpa_task_worker.telegram_dashboard import (
    allowed_user_ids,
    cancel_buttons,
    format_system_status,
    format_task_board,
    parse_cancel_callback,
)


def _task(task_id: str, status: str, slug: str = "sample-project") -> dict:
    return {"id": task_id, "status": status, "project_slug": slug, "created_at": "2025-01-01T10:00:00Z"}


def test_format_task_board_lists_and_truncates():
    tasks = [_task("00000000-0000-4000-8000-00000000000%d" % i, "running") for i in range(10)]
    text = format_task_board(tasks, limit=8)
    assert text.startswith("🏭")
    assert sum(1 for line in text.splitlines() if "·" in line) == 8
    assert "…and 2 more" in text


def test_format_task_board_empty():
    assert "No tasks yet" in format_task_board([])


def test_format_system_status_marks_unhealthy_services():
    text = format_system_status({
        "overall": "degraded",
        "services": {"postgresql": "ok", "openhands": "unavailable"},
        "inference": {"model": "particle-1:free", "ready": True},
    })
    assert "🟡" in text
    assert "❌ openhands: unavailable" in text
    assert "✅ postgresql: ok" in text
    assert "particle-1:free" in text


def test_cancel_buttons_only_for_active_tasks():
    tasks = [
        _task("00000000-0000-4000-8000-000000000001", "completed"),
        _task("00000000-0000-4000-8000-000000000002", "running", slug="other"),
    ]
    rows = cancel_buttons(tasks)
    assert len(rows) == 1
    assert rows[0][0]["callback_data"] == "cancel:00000000-0000-4000-8000-000000000002"
    assert "other" in rows[0][0]["text"]


def test_parse_cancel_callback_validates_shape():
    assert parse_cancel_callback("cancel:not-a-uuid") is None
    assert parse_cancel_callback("unrelated") is None
    assert parse_cancel_callback("cancel:00000000-0000-4000-8000-000000000001") == "00000000-0000-4000-8000-000000000001"


def test_allowed_user_ids_deny_by_default():
    assert allowed_user_ids("") == set()
    assert allowed_user_ids("garbage,, x") == set()
    assert allowed_user_ids("111, 222,notanumber") == {111, 222}
