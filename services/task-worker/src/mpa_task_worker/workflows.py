import asyncio
import json
from pathlib import Path
from typing import Any

from dbos import DBOS

from .activities import (
    OpenHandsClient,
    _ensure_repository,
    _report_event,
    publish_task_pull_request,
    run_independent_review,
    run_repository_test_suite,
    validate_test_gate,
)
from .config import get_settings


@DBOS.step(retries_allowed=True, interval_seconds=2, max_attempts=3, timeout_seconds=1800, preemptible=True)
async def prepare_repository(payload: dict[str, Any]) -> dict[str, str]:
    repo_path, base_commit = await _ensure_repository(payload)
    return {"repo_path": str(repo_path), "base_commit": base_commit}


@DBOS.step(retries_allowed=True, interval_seconds=1, max_attempts=5, timeout_seconds=30)
async def report_event(task_id: str, event_type: str, payload: dict[str, Any]) -> None:
    await _report_event(task_id, event_type, payload)


@DBOS.step(timeout_seconds=600)
async def create_openhands_conversation(
    payload: dict[str, Any], repo_path: str, base_commit: str
) -> str:
    # The task ID is also included in OpenHands tags for external reconciliation.
    async with OpenHandsClient() as client:
        return await client.start_conversation(payload, Path(repo_path), base_commit)


@DBOS.step(timeout_seconds=120, retries_allowed=True, max_attempts=3, interval_seconds=2)
async def start_openhands_conversation(conversation_id: str) -> str:
    async with OpenHandsClient() as client:
        info = await client.get_conversation(conversation_id)
        status = str(info.get("execution_status") or "").lower()
        if status in {"idle", "paused"}:
            await client.run_conversation(conversation_id)
            return "running"
        return status


@DBOS.step(preemptible=True, timeout_seconds=86400)
async def wait_for_openhands_conversation(conversation_id: str) -> str:
    async with OpenHandsClient() as client:
        while True:
            info = await client.get_conversation(conversation_id)
            status = str(info.get("execution_status") or "").lower()
            if status in {"finished", "error", "stuck"}:
                return status
            if status == "waiting_for_confirmation":
                raise RuntimeError(
                    "OpenHands requested confirmation, but the approval bridge is not enabled yet."
                )
            await asyncio.sleep(get_settings().poll_interval_seconds)


@DBOS.step(timeout_seconds=900, retries_allowed=True, max_attempts=3, interval_seconds=2)
async def collect_and_persist_artifact(
    payload: dict[str, Any], conversation_id: str, base_commit: str
) -> dict[str, Any]:
    async with OpenHandsClient() as client:
        final_text = await client.final_response(conversation_id)
        diff = await client.git_diff(conversation_id)
        changes = await client.git_changes(conversation_id)
    settings = get_settings()
    project_slug = str(payload["project_slug"])
    task_id = str(payload["task_id"])
    artifact_dir = settings.artifacts_root / project_slug
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = artifact_dir / (task_id + ".json")
    artifact = {
        "task_id": task_id,
        "project_slug": project_slug,
        "repository_url": payload["repository_url"],
        "base_commit": base_commit,
        "conversation_id": conversation_id,
        "final_response": final_text,
        "git_diff": diff,
        "git_changes": changes,
    }
    await asyncio.to_thread(
        artifact_path.write_text,
        # Compact JSON: full diffs can be large, and indentation doubles the
        # write cost and artifact size on a small VPS disk.
        json.dumps(artifact, ensure_ascii=False, default=str, separators=(",", ":")),
        "utf-8",
    )
    return {
        "summary": final_text[:8000],
        "conversation_id": conversation_id,
        "base_commit": base_commit,
        "artifact_path": str(artifact_path),
        "changed_files": len(changes),
        "status": "finished",
        "push_performed": False,
        "merge_performed": False,
    }


@DBOS.step(timeout_seconds=7200)
async def run_repository_tests(repo_path: str) -> dict[str, Any]:
    return await run_repository_test_suite(repo_path)


@DBOS.step(timeout_seconds=1200, retries_allowed=False)
async def review_coding_diff(
    payload: dict[str, Any],
    artifact_path: str,
    tests: dict[str, Any],
) -> dict[str, Any]:
    return await run_independent_review(payload, artifact_path, tests)

async def publish_github_pull_request(
    payload: dict[str, Any], conversation_id: str, summary: str, base_commit: str
) -> dict[str, Any]:
    return await publish_task_pull_request(
        payload, conversation_id, summary, base_commit
    )


@DBOS.workflow()
async def run_coding_task(payload: dict[str, Any]) -> dict[str, Any]:
    # DBOS creates the workflow/step spans when enable_otlp is active. Add only
    # opaque routing identifiers; never attach prompts, diffs, or source files.
    span = DBOS.span
    if span is not None:
        span.set_attribute("mpa.project.slug", str(payload.get("project_slug", "unknown")))
        span.set_attribute("mpa.task.id", str(payload.get("task_id", "unknown")))
    task_id = str(payload["task_id"])
    project_slug = str(payload["project_slug"])
    conversation_id: str | None = None
    try:
        await report_event(
            task_id,
            "task.started",
            {"project_slug": project_slug, "dispatcher": "dbos"},
        )
        await report_event(
            task_id,
            "task.progress",
            {"phase": "preparing_repository", "project_slug": project_slug},
        )
        prepared = await prepare_repository(payload)
        repo_path = prepared["repo_path"]
        base_commit = prepared["base_commit"]

        conversation_id = await create_openhands_conversation(
            payload, repo_path, base_commit
        )
        await report_event(
            task_id,
            "task.progress",
            {
                "phase": "conversation_created",
                "conversation_id": conversation_id,
                "base_commit": base_commit,
            },
        )
        await start_openhands_conversation(conversation_id)
        final_status = await wait_for_openhands_conversation(conversation_id)
        result = await collect_and_persist_artifact(
            payload, conversation_id, base_commit
        )
        if final_status != "finished":
            raise RuntimeError(
                "OpenHands ended with execution status "
                + final_status
                + ". Final response: "
                + str(result.get("summary") or "")[:1200]
            )
        tests = await run_repository_tests(repo_path)
        result["tests"] = {
            key: value for key, value in tests.items() if key != "output_tail"
        }
        try:
            validate_test_gate(
                tests,
                allow_unverified=get_settings().allow_unverified_pull_requests,
            )
        except Exception as exc:
            event_name = "task.tests_failed" if tests.get("status") == "failed" else "task.tests_skipped"
            await report_event(
                task_id,
                event_name,
                {"reason": str(exc)[:1000], "status": tests.get("status", "unknown")},
            )
            raise RuntimeError(str(exc)) from exc
        if tests["status"] == "passed":
            await report_event(
                task_id,
                "task.tests_passed",
                {"command": tests.get("command", "")},
            )
        elif tests["status"] == "skipped":
            await report_event(
                task_id,
                "task.tests_skipped_allowed",
                {"warning": "PR publication explicitly allowed without repository tests."},
            )

        # Independent model review is advisory; deterministic test failures
        # still block PR creation above, and reviewer outages do not erase work.
        review = await review_coding_diff(payload, str(result["artifact_path"]), tests)
        result["review"] = review
        if review.get("status") == "completed":
            await report_event(
                task_id,
                "task.review_completed",
                {
                    "run_id": review.get("run_id"),
                    "model": review.get("model"),
                    "provider": review.get("provider"),
                    "summary": str(review.get("summary") or "")[:8000],
                },
            )
        else:
            await report_event(
                task_id,
                "task.review_unavailable",
                {"reason": review.get("reason", "Independent review unavailable.")},
            )
        pull_request = await publish_github_pull_request(
            payload,
            conversation_id,
            str(result.get("summary") or ""),
            base_commit,
        )
        result["pull_request"] = pull_request
        if pull_request.get("status") == "created":
            await report_event(task_id, "task.pr_created", pull_request)
        elif pull_request.get("status") != "no_changes":
            await report_event(task_id, "task.pr_blocked", pull_request)
        await report_event(task_id, "task.completed", result)
        return result
    except BaseException as exc:
        if exc.__class__.__name__ == "DBOSWorkflowCancelledError":
            try:
                await _report_event(
                    task_id,
                    "task.cancelled",
                    {"conversation_id": conversation_id},
                )
            except Exception:
                pass
        elif isinstance(exc, Exception):
            try:
                await _report_event(
                    task_id,
                    "task.failed",
                    {
                        "code": "coding_worker_failed",
                        "message": str(exc)[:1000] or "The coding worker failed.",
                    },
                )
            except Exception:
                pass
        raise
