import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

import mpa_task_worker.activities as activities


def test_test_suite_skipped_without_command(monkeypatch) -> None:
    settings = SimpleNamespace(test_command="", test_timeout_seconds=900)
    monkeypatch.setattr(activities, "get_settings", lambda: settings)

    result = asyncio.run(
        activities.run_repository_test_suite("/tmp/nonexistent-repo")
    )

    assert result["status"] == "skipped"
    assert "not configured" in result["reason"]
    with pytest.raises(activities.TestCommandError, match="refusing to publish"):
        activities.validate_test_gate(result)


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
    activities.validate_test_gate(result)


def test_unverified_pr_requires_explicit_opt_in() -> None:
    skipped = {"status": "skipped", "reason": "no test command configured"}
    with pytest.raises(activities.TestCommandError, match="MPA_ALLOW_UNVERIFIED_PULL_REQUESTS"):
        activities.validate_test_gate(skipped)
    activities.validate_test_gate(skipped, allow_unverified=True)


def test_repository_test_environment_strips_provider_secrets(monkeypatch) -> None:
    secret_names = [
        "LANGSMITH_API_KEY",
        "ELEVENLABS_API_KEY",
        "ELEVENLABS_WEBHOOK_SECRET",
        "N8N_MCP_API_KEY",
        "LANGFUSE_SECRET_KEY",
        "TELEGRAM_BOT_TOKEN",
    ]
    for name in secret_names:
        monkeypatch.setenv(name, "synthetic-secret")
    monkeypatch.setenv("PATH", "safe-path")

    child_env = activities._sanitized_subprocess_env()

    assert child_env["PATH"] == "safe-path"
    assert all(name not in child_env for name in secret_names)
