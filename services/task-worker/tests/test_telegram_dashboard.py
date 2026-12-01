from mpa_task_worker.telegram_dashboard import (
    alert_buttons,
    allowed_user_ids,
    format_alert,
    format_system_status,
    format_task_board,
    is_alert_task,
    task_deep_link,
)


def _task(task_id: str, status: str, slug: str = "sample-project") -> dict:
    return {
        "id": task_id,
        "status": status,
        "project_slug": slug,
        "created_at": "2025-01-01T10:00:00Z",
    }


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


def test_allowed_user_ids_deny_by_default():
    assert allowed_user_ids("") == set()
    assert allowed_user_ids("garbage,, x") == set()
    assert allowed_user_ids("111, 222,notanumber") == {111, 222}


def test_is_alert_task_only_for_failure_statuses() -> None:
    assert is_alert_task({"status": "failed"})
    assert is_alert_task({"status": "tests_failed"})
    assert is_alert_task({"status": "dispatch_failed"})
    assert not is_alert_task({"status": "running"})
    assert not is_alert_task({"status": "completed"})
    assert not is_alert_task({"status": "cancelled"})


def test_format_alert_includes_task_context_and_diagnostic() -> None:
    task = _task("00000000-0000-4000-8000-000000000003", "tests_failed", slug="sample-project")
    task["error"] = {"message": "unit tests failed"}
    text = format_alert(task)
    assert "sample-project" in text
    assert "tests_failed" in text
    assert "unit tests failed" in text
    assert "اختر" not in text


def test_alert_buttons_open_the_mini_app_for_private_chats() -> None:
    task = _task("00000000-0000-4000-8000-000000000004", "failed")
    buttons = alert_buttons(task, "https://mpa.example.com/", chat_id=12345)
    button = buttons[0][0]
    assert button["web_app"]["url"].startswith("https://mpa.example.com/?")
    assert "task_id=00000000-0000-4000-8000-000000000004" in button["web_app"]["url"]
    assert "url" not in button


def test_alert_buttons_use_https_for_groups() -> None:
    task = _task("00000000-0000-4000-8000-000000000004", "failed")
    buttons = alert_buttons(task, "https://mpa.example.com/", chat_id=-10012345)
    button = buttons[0][0]
    assert button["url"].startswith("https://mpa.example.com/?")
    assert "web_app" not in button

def test_task_deep_link_preserves_existing_query():
    url = task_deep_link("https://mpa.example.com/agents/?theme=dark", "runs", "abc-123")
    assert "theme=dark" in url
    assert "page=runs" in url
    assert "task_id=abc-123" in url
