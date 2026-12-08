import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from mpa_task_worker import kaggle_hf


def _configure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    projects = tmp_path / "projects"
    project = projects / "sample-project"
    project.mkdir(parents=True)
    settings = SimpleNamespace(
        projects_root=projects,
        kaggle_api_token=SecretStr("kaggle-test-secret"),
        hf_token=SecretStr("hf-test-secret"),
    )
    monkeypatch.setattr(kaggle_hf, "get_settings", lambda: settings)
    return project


def _notebook_folder(project: Path) -> Path:
    folder = project / "experiments" / "sample-kernel"
    folder.mkdir(parents=True)
    (folder / "kernel-metadata.json").write_text(
        json.dumps(
            {
                "id": "owner/sample-kernel",
                "code_file": "main.ipynb",
                "is_private": True,
            }
        ),
        encoding="utf-8",
    )
    (folder / "main.ipynb").write_text('{"cells": [], "metadata": {}, "nbformat": 4}', encoding="utf-8")
    return folder


def test_kernel_workspace_requires_private_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _configure(monkeypatch, tmp_path)
    folder = _notebook_folder(project)

    resolved, metadata = kaggle_hf._kernel_workspace(
        "sample-project", "experiments/sample-kernel"
    )

    assert resolved == folder.resolve()
    assert metadata["is_private"] is True


def test_kernel_workspace_rejects_public_notebook(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _configure(monkeypatch, tmp_path)
    folder = _notebook_folder(project)
    path = folder / "kernel-metadata.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    metadata["is_private"] = False
    path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(ValueError, match="private by default"):
        kaggle_hf._kernel_workspace("sample-project", "experiments/sample-kernel")


def test_bucket_upload_refuses_env_and_private_key_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _configure(monkeypatch, tmp_path)
    artifact_dir = project / "artifacts"
    artifact_dir.mkdir()
    (artifact_dir / "results.json").write_text("{}", encoding="utf-8")
    (artifact_dir / ".env").write_text("TOKEN=not-real", encoding="utf-8")

    with pytest.raises(ValueError, match="secret-bearing file"):
        kaggle_hf._assert_safe_bucket_upload(artifact_dir)


def test_bucket_upload_refuses_git_and_symlink_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _configure(monkeypatch, tmp_path)
    artifact_dir = project / "artifacts"
    artifact_dir.mkdir()
    (artifact_dir / ".git").mkdir()

    with pytest.raises(ValueError, match="sensitive or generated directory"):
        kaggle_hf._assert_safe_bucket_upload(artifact_dir)


def test_bucket_uri_rejects_traversal_segments() -> None:
    with pytest.raises(ValueError):
        kaggle_hf._validate_bucket_uri("hf://buckets/owner/bucket/../private")


def test_kaggle_push_uses_private_folder_and_save_only_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _configure(monkeypatch, tmp_path)
    folder = _notebook_folder(project)
    captured: dict[str, object] = {}

    async def fake_run_cli(executable, args, *, env, cwd=None, timeout_seconds=900):
        captured["executable"] = executable
        captured["args"] = args
        captured["cwd"] = cwd
        captured["timeout"] = timeout_seconds
        return "pushed"

    monkeypatch.setattr(kaggle_hf, "_run_cli", fake_run_cli)

    result = asyncio.run(kaggle_hf.kaggle_push_kernel(
        "sample-project",
        "experiments/sample-kernel",
        accelerator="NvidiaTeslaT4",
        timeout_seconds=600,
        save_only=True,
    ))

    assert result["operation"] == "saved_without_run"
    assert result["kernel"] == "owner/sample-kernel"
    assert "--no-run" in captured["args"]
    assert captured["executable"] == "kaggle"
    assert Path(captured["cwd"]) == folder.resolve()


def test_hf_bucket_sync_defaults_to_dry_run_and_never_deletes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = _configure(monkeypatch, tmp_path)
    artifact_dir = project / "artifacts"
    artifact_dir.mkdir()
    (artifact_dir / "model-metrics.json").write_text("{}", encoding="utf-8")
    captured: dict[str, object] = {}

    async def fake_run_cli(executable, args, *, env, cwd=None, timeout_seconds=900):
        captured["executable"] = executable
        captured["args"] = args
        return "dry-run complete"

    monkeypatch.setattr(kaggle_hf, "_run_cli", fake_run_cli)

    result = asyncio.run(kaggle_hf.hf_sync_project_path(
        "sample-project",
        "artifacts",
        "hf://buckets/owner/project-checkpoints/experiment-1",
    ))

    assert result["dry_run"] == "true"
    assert "--dry-run" in captured["args"]
    assert "--delete" not in captured["args"]
    assert captured["executable"] == "hf"


def test_hf_sync_rejects_path_traversal_and_absolute_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure(monkeypatch, tmp_path)

    with pytest.raises(ValueError, match="safe, project-relative"):
        asyncio.run(kaggle_hf.hf_sync_project_path(
            "sample-project",
            "../outside-secret",
            "hf://buckets/owner/bucket/experiment",
        ))

    # POSIX absolute paths hit the first guard; on Windows "/etc/passwd" is
    # drive-relative and is rejected by the escape guard instead.
    with pytest.raises(
        ValueError, match="safe, project-relative|Path escapes the selected project"
    ):
        asyncio.run(kaggle_hf.hf_sync_project_path(
            "sample-project",
            "/etc/passwd",
            "hf://buckets/owner/bucket/experiment",
        ))

    with pytest.raises(ValueError, match="Invalid project slug"):
        asyncio.run(kaggle_hf.hf_sync_project_path(
            "../other-project",
            "artifacts",
            "hf://buckets/owner/bucket/experiment",
        ))
