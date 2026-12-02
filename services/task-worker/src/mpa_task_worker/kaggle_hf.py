from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from .config import get_settings

_PROJECT_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
_KERNEL_REF = re.compile(r"^[A-Za-z0-9_-]{1,80}/[A-Za-z0-9_-]{1,100}(?:/[1-9][0-9]*)?$")
_BUCKET_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_BUCKET_URI = re.compile(
    r"^hf://buckets/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/"
    r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}(?:/[A-Za-z0-9_.-]+)*$"
)
_ALLOWED_ACCELERATORS = {
    "NvidiaTeslaT4", "NvidiaTeslaA100", "NvidiaL4", "NvidiaL4X1",
    "NvidiaH100", "NvidiaRtxPro6000", "TpuV5E8", "TpuV6E8",
}
_MAX_OUTPUT_CHARS = 8000
_SENSITIVE_DIR_NAMES = {
    ".git", ".ssh", ".secrets", "secrets", "credentials", "node_modules",
    ".venv", "venv", "__pycache__",
}
_SENSITIVE_FILE_NAMES = {
    ".env", ".npmrc", ".pypirc", ".netrc", "credentials",
    "id_rsa", "id_ed25519", "authorized_keys", "known_hosts",
}
_SENSITIVE_FILE_SUFFIXES = {
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore",
}


class ExternalToolError(RuntimeError):
    """A bounded external CLI operation failed."""


def _project_dir(project_slug: str) -> Path:
    if not _PROJECT_SLUG.fullmatch(project_slug):
        raise ValueError("Invalid project slug.")
    root = get_settings().projects_root.resolve()
    project = (root / project_slug).resolve()
    if not project.is_relative_to(root) or not project.is_dir():
        raise ValueError("The selected project directory does not exist.")
    return project


def _project_path(project_slug: str, relative_path: str, *, create_parent: bool = False) -> Path:
    project = _project_dir(project_slug)
    candidate = Path(relative_path)
    if candidate.is_absolute() or not relative_path.strip() or any(part in {"", ".", ".."} for part in candidate.parts):
        raise ValueError("Path must be a safe, project-relative path.")
    resolved = (project / candidate).resolve()
    if not resolved.is_relative_to(project):
        raise ValueError("Path escapes the selected project.")
    if create_parent:
        resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def _assert_safe_bucket_upload(root: Path) -> None:
    """Refuse to sync credentials, source-control internals, virtualenvs, or symlinks."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Bucket upload source must be a real project directory.")
    for current, directories, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(directories):
            child = current_path / name
            if name.lower() in _SENSITIVE_DIR_NAMES:
                raise ValueError(f"Bucket upload refuses sensitive or generated directory: {name}")
            if child.is_symlink():
                raise ValueError(f"Bucket upload refuses symlinked directory: {name}")
        for name in filenames:
            child = current_path / name
            lower = name.lower()
            if child.is_symlink():
                raise ValueError(f"Bucket upload refuses symlinked file: {name}")
            if (
                lower in _SENSITIVE_FILE_NAMES
                or (lower.startswith(".env.") and lower != ".env.example")
                or Path(lower).suffix in _SENSITIVE_FILE_SUFFIXES
            ):
                raise ValueError(f"Bucket upload refuses secret-bearing file: {name}")


def _safe_external_output(value: str, secret: str) -> str:
    text = value.replace(secret, "[REDACTED]") if secret else value
    return text[-_MAX_OUTPUT_CHARS:]


async def _run_cli(
    executable: str,
    args: list[str],
    *,
    env: dict[str, str],
    cwd: Path | None = None,
    timeout_seconds: int = 900,
) -> str:
    if not shutil.which(executable):
        raise ExternalToolError(f"{executable} CLI is not installed in the task-worker image.")
    if not 5 <= timeout_seconds <= 22000:
        raise ValueError("timeout_seconds must be between 5 and 22000.")
    try:
        process = await asyncio.create_subprocess_exec(
            executable,
            *args,
            cwd=str(cwd) if cwd else None,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), timeout=timeout_seconds)
    except asyncio.TimeoutError as exc:
        if "process" in locals() and process.returncode is None:
            process.kill()
            await process.wait()
        raise ExternalToolError(f"{executable} operation timed out after {timeout_seconds} seconds.") from exc
    except OSError as exc:
        raise ExternalToolError(f"Could not start {executable}: {type(exc).__name__}.") from exc

    output_text = output.decode("utf-8", errors="replace")
    for secret_name in ("KAGGLE_API_TOKEN", "HF_TOKEN"):
        output_text = _safe_external_output(output_text, env.get(secret_name, ""))
    text = output_text[-_MAX_OUTPUT_CHARS:]
    if process.returncode != 0:
        raise ExternalToolError(
            f"{executable} exited with code {process.returncode}: {text or 'No CLI output.'}"
        )
    return text


def _kaggle_env() -> dict[str, str]:
    token = get_settings().kaggle_api_token.get_secret_value().strip()
    if not token:
        raise RuntimeError("KAGGLE_API_TOKEN is not configured on the server.")
    env = os.environ.copy()
    env["KAGGLE_API_TOKEN"] = token
    env.pop("KAGGLE_KEY", None)
    return env


def _hf_env() -> dict[str, str]:
    token = get_settings().hf_token.get_secret_value().strip()
    if not token:
        raise RuntimeError("HF_TOKEN is not configured on the server.")
    env = os.environ.copy()
    env["HF_TOKEN"] = token
    return env


def _kernel_workspace(project_slug: str, notebook_path: str) -> tuple[Path, dict[str, Any]]:
    folder = _project_path(project_slug, notebook_path)
    if not folder.is_dir():
        raise ValueError("Notebook path must point to a directory inside the selected project.")
    _assert_safe_bucket_upload(folder)
    metadata_path = folder / "kernel-metadata.json"
    if not metadata_path.is_file():
        raise ValueError("Kaggle notebook folder must contain kernel-metadata.json.")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("Kaggle kernel-metadata.json is not valid JSON.") from exc
    if not isinstance(metadata, dict):
        raise ValueError("Kaggle kernel metadata must be a JSON object.")
    kernel_ref = metadata.get("id")
    if not isinstance(kernel_ref, str) or not _KERNEL_REF.fullmatch(kernel_ref):
        raise ValueError("kernel-metadata.json must contain a valid owner/kernel id.")
    if metadata.get("is_private") is not True:
        raise ValueError("Kaggle kernels must be private by default. Set is_private=true before publishing.")
    code_file = metadata.get("code_file")
    if not isinstance(code_file, str) or not code_file.strip():
        raise ValueError("kernel-metadata.json must declare code_file.")
    code_path = (folder / code_file).resolve()
    if not code_path.is_relative_to(folder) or not code_path.is_file():
        raise ValueError("Kaggle code_file must exist inside the notebook folder.")
    if code_path.suffix.lower() not in {".ipynb", ".py", ".r", ".jl", ".sql"}:
        raise ValueError("Unsupported Kaggle notebook/script file type.")
    if code_path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Kaggle notebook/script exceeds the 20 MiB safety limit.")
    return folder, metadata


async def kaggle_list_my_kernels(limit: int = 20) -> list[dict[str, str]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    output = await _run_cli(
        "kaggle",
        ["kernels", "list", "--mine", "--page-size", str(limit), "--csv"],
        env=_kaggle_env(),
        timeout_seconds=90,
    )
    return list(csv.DictReader(io.StringIO(output)))


async def kaggle_push_kernel(
    project_slug: str,
    notebook_path: str,
    accelerator: str | None = None,
    timeout_seconds: int = 3600,
    save_only: bool = False,
) -> dict[str, Any]:
    folder, metadata = _kernel_workspace(project_slug, notebook_path)
    if accelerator is not None and accelerator not in _ALLOWED_ACCELERATORS:
        raise ValueError("Unsupported Kaggle accelerator identifier.")
    if not 60 <= timeout_seconds <= 21600:
        raise ValueError("timeout_seconds must be between 60 and 21600.")
    args = ["kernels", "push", "--path", str(folder), "--timeout", str(timeout_seconds)]
    if accelerator:
        args.extend(["--accelerator", accelerator])
    if save_only:
        args.append("--no-run")
    output = await _run_cli(
        "kaggle",
        args,
        env=_kaggle_env(),
        cwd=folder,
        timeout_seconds=min(timeout_seconds + 120, 21720),
    )
    return {
        "kernel": metadata["id"],
        "operation": "saved_without_run" if save_only else "pushed_and_run",
        "output": output,
    }


async def kaggle_kernel_status(kernel_ref: str) -> dict[str, str]:
    if not _KERNEL_REF.fullmatch(kernel_ref):
        raise ValueError("Invalid Kaggle kernel reference.")
    output = await _run_cli(
        "kaggle", ["kernels", "status", kernel_ref],
        env=_kaggle_env(), timeout_seconds=90,
    )
    return {"kernel": kernel_ref, "status_output": output}


async def kaggle_kernel_logs(kernel_ref: str) -> dict[str, str]:
    if not _KERNEL_REF.fullmatch(kernel_ref):
        raise ValueError("Invalid Kaggle kernel reference.")
    output = await _run_cli(
        "kaggle", ["kernels", "logs", kernel_ref],
        env=_kaggle_env(), timeout_seconds=180,
    )
    return {"kernel": kernel_ref, "logs": output}


async def kaggle_kernel_output(
    project_slug: str,
    kernel_ref: str,
    destination_path: str,
) -> dict[str, str]:
    if not _KERNEL_REF.fullmatch(kernel_ref):
        raise ValueError("Invalid Kaggle kernel reference.")
    destination = _project_path(project_slug, destination_path, create_parent=True)
    destination.mkdir(parents=True, exist_ok=True)
    output = await _run_cli(
        "kaggle",
        ["kernels", "output", kernel_ref, "--path", str(destination)],
        env=_kaggle_env(),
        cwd=destination,
        timeout_seconds=1800,
    )
    return {"kernel": kernel_ref, "destination": destination_path, "output": output}


async def kaggle_kernel_pull(
    project_slug: str,
    kernel_ref: str,
    destination_path: str,
) -> dict[str, str]:
    if not _KERNEL_REF.fullmatch(kernel_ref):
        raise ValueError("Invalid Kaggle kernel reference.")
    destination = _project_path(project_slug, destination_path, create_parent=True)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Kaggle source destination must be empty; refusing to overwrite project files.")
    destination.mkdir(parents=True, exist_ok=True)
    output = await _run_cli(
        "kaggle",
        ["kernels", "pull", kernel_ref, "--path", str(destination), "--metadata"],
        env=_kaggle_env(),
        cwd=destination,
        timeout_seconds=300,
    )
    return {"kernel": kernel_ref, "destination": destination_path, "output": output}


def _validate_bucket_ref(bucket_ref: str) -> str:
    if not _BUCKET_REF.fullmatch(bucket_ref):
        raise ValueError("Bucket reference must be owner/bucket-name.")
    return bucket_ref


def _validate_bucket_uri(bucket_uri: str) -> str:
    if not _BUCKET_URI.fullmatch(bucket_uri):
        raise ValueError("Bucket URI must use hf://buckets/owner/name and a safe relative prefix.")
    parts = bucket_uri.split("/")[5:]
    if any(part in {".", ".."} for part in parts):
        raise ValueError("Bucket URI path cannot contain traversal segments.")
    return bucket_uri


async def hf_create_bucket(bucket_ref: str) -> dict[str, str]:
    bucket_ref = _validate_bucket_ref(bucket_ref)
    output = await _run_cli(
        "hf", ["buckets", "create", bucket_ref, "--private"],
        env=_hf_env(), timeout_seconds=180,
    )
    return {"bucket": bucket_ref, "visibility": "private", "output": output}


async def hf_list_bucket(bucket_ref: str, recursive: bool = True) -> dict[str, str]:
    bucket_ref = _validate_bucket_ref(bucket_ref)
    args = ["buckets", "list", bucket_ref, "-h"]
    if recursive:
        args.extend(["-R", "--tree"])
    output = await _run_cli("hf", args, env=_hf_env(), timeout_seconds=180)
    return {"bucket": bucket_ref, "listing": output}


async def hf_sync_project_path(
    project_slug: str,
    local_path: str,
    bucket_uri: str,
    direction: str = "upload",
    dry_run: bool = True,
) -> dict[str, str]:
    remote = _validate_bucket_uri(bucket_uri)
    local = _project_path(project_slug, local_path)
    if not local.exists():
        raise ValueError("Local project path does not exist.")
    if direction not in {"upload", "download"}:
        raise ValueError("direction must be upload or download.")
    if direction == "upload":
        _assert_safe_bucket_upload(local)
    if direction == "download":
        local.mkdir(parents=True, exist_ok=True)
    source, destination = (
        (str(local), remote) if direction == "upload" else (remote, str(local))
    )
    args = ["buckets", "sync", source, destination]
    if dry_run:
        args.append("--dry-run")
    # Deliberately do not expose --delete: bucket objects are mutable and unversioned.
    output = await _run_cli(
        "hf", args, env=_hf_env(), cwd=local if local.is_dir() else local.parent,
        timeout_seconds=1800,
    )
    return {
        "bucket_uri": remote,
        "local_path": local_path,
        "direction": direction,
        "dry_run": str(dry_run).lower(),
        "output": output,
    }


def external_integrations_status() -> dict[str, bool]:
    settings = get_settings()
    return {
        "kaggle_configured": bool(settings.kaggle_api_token.get_secret_value().strip()),
        "huggingface_configured": bool(settings.hf_token.get_secret_value().strip()),
        "kaggle_cli_installed": shutil.which("kaggle") is not None,
        "hf_cli_installed": shutil.which("hf") is not None,
    }
