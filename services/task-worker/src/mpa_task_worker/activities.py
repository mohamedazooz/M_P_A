import asyncio
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from temporalio import activity

from .config import get_settings


_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
_SHA = re.compile(r"^[0-9a-fA-F]{7,40}$")


class GitCommandError(RuntimeError):
    pass


async def _run_git_async(
    args: list[str],
    cwd: Path | None = None,
    *,
    timeout: int = 900,
    phase: str = "git",
    heartbeat_context: dict[str, Any] | None = None,
) -> str:
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    communication = asyncio.create_task(process.communicate())
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    try:
        while not communication.done():
            activity.heartbeat({**(heartbeat_context or {}), "phase": phase})
            remaining = deadline - loop.time()
            if remaining <= 0:
                process.kill()
                await process.wait()
                raise GitCommandError("Git command timed out during " + phase)
            try:
                await asyncio.wait_for(
                    asyncio.shield(communication),
                    timeout=min(15.0, remaining),
                )
            except asyncio.TimeoutError:
                continue
        stdout, stderr = await communication
    except asyncio.CancelledError:
        if process.returncode is None:
            process.kill()
        await process.wait()
        if not communication.done():
            try:
                await communication
            except Exception:
                pass
        raise

    if process.returncode != 0:
        message = stderr.decode("utf-8", errors="replace")[-1200:]
        raise GitCommandError("Git command failed during " + phase + ": " + message)
    return stdout.decode("utf-8", errors="replace").strip()


def _validate_github_url(repository_url: str) -> None:
    parsed = urlsplit(repository_url)
    parts = parsed.path.strip("/").split("/")
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or len(parts) != 2
        or not all(parts)
    ):
        raise ValueError("Only HTTPS GitHub repository URLs are supported by this worker.")


async def _ensure_repository(
    payload: dict[str, Any],
    requested_base: str | None = None,
    heartbeat_context: dict[str, Any] | None = None,
) -> tuple[Path, str]:
    settings = get_settings()
    slug = str(payload["project_slug"])
    repository_url = str(payload["repository_url"])
    default_branch = str(payload.get("default_branch") or "main")
    if not _SLUG.fullmatch(slug):
        raise ValueError("Invalid project slug.")
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", default_branch) or ".." in default_branch:
        raise ValueError("Invalid default branch name.")
    _validate_github_url(repository_url)
    await _run_git_async(
        ["check-ref-format", "--branch", default_branch],
        timeout=30,
        phase="validate_default_branch",
        heartbeat_context=heartbeat_context,
    )

    root = settings.projects_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    repo_path = (root / slug).resolve()
    if root not in repo_path.parents:
        raise ValueError("Project path escaped the configured projects root.")

    if not (repo_path / ".git").exists():
        if repo_path.exists() and any(repo_path.iterdir()):
            raise ValueError("Project directory exists but is not a Git repository.")
        repo_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            await _run_git_async(
                [
                    "clone",
                    "--filter=blob:none",
                    "--single-branch",
                    "--branch",
                    default_branch,
                    repository_url,
                    str(repo_path),
                ],
                timeout=1800,
                phase="cloning_repository",
                heartbeat_context=heartbeat_context,
            )
        except GitCommandError as exc:
            raise RuntimeError(
                "Unable to clone the GitHub repository. It may be private; configure a GitHub App installation-token broker."
            ) from exc
    else:
        remote = await _run_git_async(
            ["remote", "get-url", "origin"],
            repo_path,
            phase="checking_repository_origin",
            heartbeat_context=heartbeat_context,
        )
        normalize = lambda value: value.rstrip("/").removesuffix(".git").lower()
        if normalize(remote) != normalize(repository_url):
            raise ValueError("The existing project clone has a different origin URL.")
        await _run_git_async(
            ["fetch", "--prune", "origin", default_branch],
            repo_path,
            timeout=900,
            phase="fetching_repository",
            heartbeat_context=heartbeat_context,
        )

    base_commit = requested_base or payload.get("base_commit")
    if base_commit:
        base_commit = str(base_commit)
        if not _SHA.fullmatch(base_commit):
            raise ValueError("Invalid base commit.")
        try:
            await _run_git_async(
                ["cat-file", "-e", base_commit + "^{commit}"],
                repo_path,
                timeout=30,
                phase="checking_base_commit",
                heartbeat_context=heartbeat_context,
            )
        except GitCommandError:
            await _run_git_async(
                ["fetch", "origin", base_commit],
                repo_path,
                timeout=900,
                phase="fetching_base_commit",
                heartbeat_context=heartbeat_context,
            )
            base_commit = await _run_git_async(
                ["rev-parse", "FETCH_HEAD"],
                repo_path,
                phase="resolving_base_commit",
                heartbeat_context=heartbeat_context,
            )
    else:
        base_commit = await _run_git_async(
            ["rev-parse", "origin/" + default_branch],
            repo_path,
            phase="resolving_default_branch",
            heartbeat_context=heartbeat_context,
        )
    return repo_path, str(base_commit)


async def _await_with_heartbeats(
    awaitable: Any,
    heartbeat_context: dict[str, Any],
    phase: str,
) -> Any:
    task = asyncio.create_task(awaitable)
    try:
        while not task.done():
            activity.heartbeat({**heartbeat_context, "phase": phase})
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=15.0)
            except asyncio.TimeoutError:
                continue
        return await task
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise


class OpenHandsClient:
    def __init__(self) -> None:
        settings = get_settings()
        key = settings.openhands_agent_server_key.get_secret_value()
        if not key:
            raise RuntimeError("OpenHands Agent Server API key is not configured.")
        self.base_url = settings.openhands_agent_server_url.rstrip("/")
        self.headers = {"X-Session-API-Key": key}

    async def request(
        self,
        method: str,
        path: str,
        *,
        timeout: float = 120.0,
        **kwargs: Any,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                method,
                self.base_url + path,
                headers=self.headers,
                **kwargs,
            )
            response.raise_for_status()
            if not response.content:
                return {}
            result = response.json()
            if not isinstance(result, dict):
                raise RuntimeError("OpenHands returned an invalid JSON object.")
            return result

    async def start_conversation(
        self,
        payload: dict[str, Any],
        repo_path: Path,
        base_commit: str,
    ) -> str:
        settings = get_settings()
        llm_key = settings.openhands_llm_api_key.get_secret_value()
        if not llm_key:
            raise RuntimeError("OpenHands LLM API key is not configured.")
        llm: dict[str, Any] = {
            "model": settings.openhands_llm_model,
            "api_key": llm_key,
        }
        if settings.openhands_llm_base_url:
            llm["base_url"] = settings.openhands_llm_base_url

        prompt = (
            str(payload["prompt"])
            + "\n\nExecution constraints: Work only in this isolated Git worktree. "
            "Do not push, merge, change Git remotes, or attempt to access host credentials. "
            "Do not modify files outside the project workspace. Run the relevant tests and "
            "report the exact commands and results. Never claim a test passed unless it ran."
        )
        body = {
            "workspace": {"working_dir": str(repo_path)},
            "agent_settings": {
                "agent_kind": "openhands",
                "agent": "CodeActAgent",
                "llm": llm,
                "tools": [
                    {"name": "TerminalTool", "params": {"working_dir": "/workspace"}},
                    {"name": "FileEditorTool", "params": {"working_dir": "/workspace"}},
                    {"name": "TaskTrackerTool", "params": {}},
                ],
            },
            "initial_message": {
                "role": "user",
                "content": [{"type": "text", "text": prompt}],
            },
            "worktree": True,
            "worktree_options": {"base": "ref", "ref": base_commit},
            "conversation_runtime": "docker",
            "max_iterations": 80,
            "stuck_detection": True,
            "tags": {
                "mpataskid": str(payload["task_id"]),
                "mpaprojectslug": str(payload["project_slug"]),
            },
        }
        result = await self.request(
            "POST",
            "/api/conversations",
            json=body,
            timeout=300.0,
        )
        conversation_id = result.get("id") or result.get("conversation_id")
        if not isinstance(conversation_id, str):
            raise RuntimeError("OpenHands did not return a conversation ID.")
        return conversation_id

    async def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        return await self.request("GET", "/api/conversations/" + conversation_id)

    async def run_conversation(self, conversation_id: str) -> None:
        await self.request("POST", "/api/conversations/" + conversation_id + "/run")

    async def interrupt_conversation(self, conversation_id: str) -> None:
        await self.request("POST", "/api/conversations/" + conversation_id + "/interrupt")

    async def final_response(self, conversation_id: str) -> str:
        result = await self.request(
            "GET",
            "/api/conversations/" + conversation_id + "/agent_final_response",
        )
        return str(result.get("response") or "")

    async def git_diff(self, conversation_id: str) -> dict[str, Any]:
        return await self.request(
            "GET",
            "/api/conversations/" + conversation_id + "/git/diff",
            params={"path": "/workspace", "ref": "HEAD"},
            timeout=180.0,
        )

    async def git_changes(self, conversation_id: str) -> list[Any]:
        result = await self.request(
            "GET",
            "/api/conversations/" + conversation_id + "/git/changes",
            params={"path": "/workspace", "ref": "HEAD"},
            timeout=180.0,
        )
        return result if isinstance(result, list) else []


async def _report_event(task_id: str, event_type: str, payload: dict[str, Any]) -> None:
    settings = get_settings()
    token = settings.api_token.get_secret_value()
    if not token:
        raise RuntimeError("M_P_A service token is not configured.")
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            settings.control_plane_url.rstrip("/")
            + "/internal/tasks/"
            + str(UUID(task_id))
            + "/events",
            headers={"Authorization": "Bearer " + token},
            json={"event_type": event_type, "payload": payload},
        )
        response.raise_for_status()


@activity.defn(name="execute_coding_task")
async def execute_coding_task(payload: dict[str, Any]) -> dict[str, Any]:
    task_id = str(payload["task_id"])
    project_slug = str(payload["project_slug"])
    client: OpenHandsClient | None = None
    conversation_id: str | None = None
    heartbeat_details = activity.info().heartbeat_details
    prior = heartbeat_details[0] if heartbeat_details and isinstance(heartbeat_details[0], dict) else {}
    heartbeat_context = {
        key: prior[key]
        for key in ("conversation_id", "base_commit")
        if prior.get(key)
    }
    try:
        activity.heartbeat({**heartbeat_context, "phase": "preparing_repository"})
        await _report_event(
            task_id,
            "task.started",
            {"project_slug": project_slug, "workflow": "temporal"},
        )
        await _report_event(
            task_id,
            "task.progress",
            {"phase": "preparing_repository", "project_slug": project_slug},
        )

        requested_base = str(prior["base_commit"]) if prior.get("base_commit") else None
        repo_path, base_commit = await _ensure_repository(payload, requested_base, heartbeat_context)
        heartbeat_context["base_commit"] = base_commit
        client = OpenHandsClient()

        conversation_id = prior.get("conversation_id")
        status_value = ""
        if conversation_id:
            try:
                info = await client.get_conversation(str(conversation_id))
                status_value = str(info.get("execution_status") or "").lower()
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 404:
                    raise
                conversation_id = None

        if not conversation_id:
            conversation_id = await _await_with_heartbeats(
                client.start_conversation(payload, repo_path, base_commit),
                heartbeat_context,
                "creating_openhands_conversation",
            )
            heartbeat_context["conversation_id"] = conversation_id
            activity.heartbeat({**heartbeat_context, "phase": "conversation_created"})
            await _report_event(
                task_id,
                "task.progress",
                {
                    "phase": "conversation_created",
                    "conversation_id": conversation_id,
                    "base_commit": base_commit,
                },
            )
            status_value = "idle"

        if status_value in {"idle", "paused"}:
            await _await_with_heartbeats(
                client.run_conversation(str(conversation_id)),
                heartbeat_context,
                "starting_openhands_conversation",
            )

        while True:
            info = await client.get_conversation(str(conversation_id))
            status_value = str(info.get("execution_status") or "").lower()
            activity.heartbeat(
                {
                    **heartbeat_context,
                    "phase": "agent_" + (status_value or "unknown"),
                    "conversation_id": str(conversation_id),
                    "base_commit": base_commit,
                }
            )
            if status_value in {"finished", "error", "stuck"}:
                break
            if status_value == "waiting_for_confirmation":
                await _report_event(
                    task_id,
                    "task.awaiting_approval",
                    {"conversation_id": str(conversation_id)},
                )
                raise RuntimeError(
                    "OpenHands requested confirmation, but the approval bridge is not enabled yet."
                )
            await asyncio.sleep(get_settings().poll_interval_seconds)

        final_text = await client.final_response(str(conversation_id))
        if status_value != "finished":
            raise RuntimeError(
                "OpenHands ended with execution status "
                + status_value
                + ". Final response: "
                + final_text[:1200]
            )

        diff = await client.git_diff(str(conversation_id))
        changes = await client.git_changes(str(conversation_id))
        settings = get_settings()
        artifact_dir = settings.artifacts_root / project_slug
        artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = artifact_dir / (task_id + ".json")
        artifact = {
            "task_id": task_id,
            "project_slug": project_slug,
            "repository_url": payload["repository_url"],
            "base_commit": base_commit,
            "conversation_id": str(conversation_id),
            "final_response": final_text,
            "git_diff": diff,
            "git_changes": changes,
        }
        await asyncio.to_thread(
            artifact_path.write_text,
            json.dumps(artifact, indent=2, ensure_ascii=False, default=str),
            "utf-8",
        )

        result = {
            "summary": final_text[:8000],
            "conversation_id": str(conversation_id),
            "base_commit": base_commit,
            "artifact_path": str(artifact_path),
            "changed_files": len(changes),
            "status": "finished",
            "push_performed": False,
            "merge_performed": False,
        }
        await _report_event(task_id, "task.completed", result)
        return result
    except asyncio.CancelledError:
        if client and conversation_id:
            try:
                await client.interrupt_conversation(str(conversation_id))
            except Exception:
                pass
        try:
            await _report_event(
                task_id,
                "task.cancelled",
                {"conversation_id": str(conversation_id) if conversation_id else None},
            )
        except Exception:
            pass
        raise


@activity.defn(name="report_task_cancelled")
async def report_task_cancelled(payload: dict[str, Any]) -> None:
    await _report_event(
        str(payload["task_id"]),
        "task.cancelled",
        {"message": "Task cancellation was confirmed by the worker."},
    )


@activity.defn(name="report_task_failed")
async def report_task_failed(payload: dict[str, Any]) -> None:
    await _report_event(
        str(payload["task_id"]),
        "task.failed",
        {
            "code": "coding_worker_failed",
            "message": str(payload.get("message") or "The coding worker failed."),
        },
    )
