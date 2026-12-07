from mpa_task_worker.telegram_dashboard import (
    TelegramDashboard,
    alert_buttons,
    allowed_user_ids,
    format_alert,
    format_system_failure_alert,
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


def test_format_system_failure_alert_silent_when_healthy() -> None:
    assert format_system_failure_alert(
        status_payload={
            "overall": "healthy",
            "services": {"control_plane": "ok", "postgresql": "ok"},
            "inference": {"model": None, "ready": True},
        },
        incidents=[{"id": "1", "title": "old", "resolved": True}],
    ) is None


def test_format_system_failure_alert_includes_where_and_cause() -> None:
    text = format_system_failure_alert(
        status_payload={
            "overall": "degraded",
            "services": {"control_plane": "ok", "openhands": "unavailable"},
            "inference": {"model": "x", "ready": True},
        },
        incidents=[{
            "id": "inc-1",
            "category": "openhands",
            "title": "Container exited",
            "detail": "Out of memory",
            "action_taken": "Restarted",
            "resolved": False,
        }],
    )
    assert text is not None
    assert "openhands: unavailable" in text
    assert "Container exited" in text
    assert "Out of memory" in text


def test_upsert_pinned_board_silent_when_healthy_and_alerts_once_on_fault(monkeypatch) -> None:
    import asyncio

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_HOME_CHANNEL", "12345")
    monkeypatch.setenv("MPA_API_TOKEN", "api-token")
    from mpa_task_worker.config import get_settings
    get_settings.cache_clear()

    dash = TelegramDashboard()
    sent_messages: list[str] = []
    state = {"healthy": True}

    async def fake_cp(method: str, path: str):
        if path == "/v1/system/status":
            return {
                "overall": "healthy" if state["healthy"] else "degraded",
                "services": {
                    "control_plane": "ok",
                    "hermes": "ok" if state["healthy"] else "unavailable",
                },
                "inference": {"model": None, "ready": True},
            }
        if path.startswith("/v1/tasks"):
            return []
        if path.startswith("/v1/system/incidents"):
            return []
        return {}

    async def fake_send_alert(chat_id, text, buttons):
        sent_messages.append(text)

    dash._control_plane = fake_cp  # type: ignore[method-assign]
    dash.send_alert = fake_send_alert  # type: ignore[method-assign]

    async def run_checks():
        await dash.upsert_pinned_board(12345)
        await dash.upsert_pinned_board(12345)
        assert sent_messages == []

        state["healthy"] = False
        await dash.upsert_pinned_board(12345)
        await dash.upsert_pinned_board(12345)
        assert len(sent_messages) == 1
        assert "hermes: unavailable" in sent_messages[0]

    asyncio.run(run_checks())
    get_settings.cache_clear()
