import asyncio
from pathlib import Path
from types import SimpleNamespace

import mpa_task_worker.activities as activities


def test_test_suite_skipped_without_command(monkeypatch) -> None:
    settings = SimpleNamespace(test_command="", test_timeout_seconds=900)
    monkeypatch.setattr(activities, "get_settings", lambda: settings)

    result = asyncio.run(
        activities.run_repository_test_suite("/tmp/nonexistent-repo")
    )

    assert result["status"] == "skipped"
    assert "not configured" in result["reason"]


def test_test_suite_fails_closed_on_command_failure(monkeypatch) -> None:
    settings = SimpleNamespace(test_command="pytest -q", test_timeout_seconds=900)
    monkeypatch.setattr(activities, "get_settings", lambda: settings)

    async def fake_run(command: str, cwd: Path, *, timeout: int, phase: str) -> str:
        raise activities.TestCommandError(
            "Test command exited with code 1 during " + phase + ": 2 failed"
        )

    monkeypatch.setattr(activities, "_run_shell_command_async", fake_run)

    result = asyncio.run(
        activities.run_repository_test_suite("/tmp/synthetic-repo")
    )

    assert result["status"] == "failed"
    assert "2 failed" in result["output_tail"]
    assert result["command"] == "pytest -q"


def test_test_suite_passes_and_truncates_output(monkeypatch) -> None:
    settings = SimpleNamespace(test_command="pytest -q", test_timeout_seconds=900)
    monkeypatch.setattr(activities, "get_settings", lambda: settings)

    async def fake_run(command: str, cwd: Path, *, timeout: int, phase: str) -> str:
        return "x" * 5000 + " all tests passed"

    monkeypatch.setattr(activities, "_run_shell_command_async", fake_run)

    result = asyncio.run(
        activities.run_repository_test_suite("/tmp/synthetic-repo")
    )

    assert result["status"] == "passed"
    assert len(result["output_tail"]) <= 2000
    assert result["output_tail"].endswith("all tests passed")
