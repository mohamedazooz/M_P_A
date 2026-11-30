#!/usr/bin/env python3
"""Command-line SDK for the M_P_A control plane.

Manage projects and durable coding tasks from a terminal or scripts.
Service token mode (scripting) and owner session mode (browser parity).

Examples:
    export MPA_BASE_URL=http://127.0.0.1:8080
    export MPA_API_TOKEN=<service token>

    python scripts/mpa_client.py status
    python scripts/mpa_client.py projects
    python scripts/mpa_client.py create-project --slug demo --name Demo \
        --repo https://github.com/owner/repo
    python scripts/mpa_client.py task --project demo \
        --prompt "Add a health endpoint" --wait
    python scripts/mpa_client.py task-events <task-id>
    python scripts/mpa_client.py cancel <task-id>
    python scripts/mpa_client.py memory --project demo --query "architecture"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from typing import Any

import httpx

TERMINAL_STATUSES = {
    "completed",
    "failed",
    "cancelled",
    "dispatch_failed",
    "tests_failed",
}


def client() -> httpx.AsyncClient:
    base_url = os.environ.get("MPA_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
    headers: dict[str, str] = {}
    token = os.environ.get("MPA_API_TOKEN", "")
    if token:
        headers["Authorization"] = "Bearer " + token
    return httpx.AsyncClient(base_url=base_url, headers=headers, timeout=30.0)


async def request(method: str, path: str, **kwargs: Any) -> httpx.Response:
    async with client() as http:
        response = await http.request(method, path, **kwargs)
        if response.status_code >= 400:
            detail = response.text[:400]
            raise SystemExit(f"HTTP {response.status_code} {path}: {detail}")
        return response


async def login(password: str) -> dict[str, str]:
    """Owner login; prints the session cookie name and CSRF token."""
    async with client() as http:
        response = await http.post("/v1/auth/login", json={"password": password})
        if response.status_code >= 400:
            raise SystemExit("Login failed: " + response.text[:400])
        return response.json()


async def start_task(project: str, prompt: str, base_commit: str | None) -> dict[str, Any]:
    payload: dict[str, Any] = {"project_slug": project, "prompt": prompt, "task_type": "coding"}
    if base_commit:
        payload["base_commit"] = base_commit
    response = await request(
        "POST",
        "/v1/tasks",
        json=payload,
        headers={"Idempotency-Key": "mpa-cli-" + uuid.uuid4().hex},
    )
    return response.json()


async def follow_task(task_id: str, timeout_seconds: int) -> dict[str, Any]:
    """Poll a task until it reaches a terminal status; print status transitions."""
    deadline = time.monotonic() + timeout_seconds
    last_status = ""
    while time.monotonic() < deadline:
        task = (await request("GET", "/v1/tasks/" + task_id)).json()
        status = str(task.get("status"))
        if status != last_status:
            print(f"[{time.strftime('%H:%M:%S')}] {status}")
            last_status = status
        if status in TERMINAL_STATUSES:
            pr = (task.get("result") or {}).get("pull_request") or {}
            if pr.get("url"):
                print("pull_request: " + str(pr["url"]))
            return task
        await asyncio.sleep(5)
    raise SystemExit("Timed out waiting for task " + task_id)


async def stream_events(task_id: str) -> None:
    async with client() as http:
        async with http.stream("GET", "/v1/tasks/" + task_id + "/events") as response:
            if response.status_code >= 400:
                raise SystemExit("Event stream unavailable: " + str(response.status_code))
            async for line in response.aiter_lines():
                if line.startswith(("event:", "data:")):
                    print(line[:2000])


def main() -> int:
    parser = argparse.ArgumentParser(description="M_P_A control-plane CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="System status")
    sub.add_parser("projects", help="List enabled projects")
    sub.add_parser("login", help="Owner login; reads MPA_OWNER_PASSWORD")
    create = sub.add_parser("create-project", help="Register a project")
    create.add_argument("--slug", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--repo", required=True, dest="repository_url")
    create.add_argument("--branch", default="main", dest="default_branch")
    task = sub.add_parser("task", help="Start a durable coding task")
    task.add_argument("--project", required=True)
    task.add_argument("--prompt", required=True)
    task.add_argument("--base-commit", default=None)
    task.add_argument("--wait", action="store_true", help="Follow to a terminal status")
    task.add_argument("--timeout", type=int, default=7200)
    sub.add_parser("tasks", help="List recent tasks")
    events = sub.add_parser("task-events", help="Stream task events once")
    events.add_argument("task_id")
    cancel = sub.add_parser("cancel", help="Request task cancellation")
    cancel.add_argument("task_id")
    memory = sub.add_parser("memory", help="Search project memory")
    memory.add_argument("--project", required=True)
    memory.add_argument("--query", default="")
    memory.add_argument("--limit", type=int, default=10)
    save = sub.add_parser("save-memory", help="Save a project memory entry")
    save.add_argument("--project", required=True)
    save.add_argument("--title", required=True)
    save.add_argument("--content", required=True)
    save.add_argument("--type", default="note", dest="memory_type")

    args = parser.parse_args()

    if args.command == "status":
        print(json.dumps(asyncio.run(request("GET", "/v1/system/status")).json(), indent=2))
    elif args.command == "projects":
        for project in asyncio.run(request("GET", "/v1/projects")).json():
            print(project["slug"], "-", project["name"], "-", project["repository_url"])
    elif args.command == "login":
        password = os.environ.get("MPA_OWNER_PASSWORD", "")
        if not password:
            raise SystemExit("Set MPA_OWNER_PASSWORD")
        result = asyncio.run(login(password))
        print("csrf_token:", result["csrf_token"])
        print("session_cookie: mpa_session (kept by the HTTP client that logged in)")
    elif args.command == "create-project":
        result = asyncio.run(
            request(
                "POST",
                "/v1/projects",
                json={
                    "slug": args.slug,
                    "name": args.name,
                    "repository_url": args.repository_url,
                    "default_branch": args.default_branch,
                },
            )
        ).json()
        print("created:", result["slug"])
    elif args.command == "task":
        created = asyncio.run(start_task(args.project, args.prompt, args.base_commit))
        print("task:", created["id"], "status:", created["status"])
        if args.wait:
            asyncio.run(follow_task(created["id"], args.timeout))
    elif args.command == "tasks":
        for task in asyncio.run(request("GET", "/v1/tasks")).json():
            print(task["id"], task["project_slug"], task["status"], task["updated_at"])
    elif args.command == "task-events":
        asyncio.run(stream_events(args.task_id))
    elif args.command == "cancel":
        result = asyncio.run(
            request("POST", "/v1/tasks/" + args.task_id + "/cancel")
        ).json()
        print(json.dumps(result))
    elif args.command == "memory":
        result = asyncio.run(
            request("GET", "/v1/projects/" + args.project + "/memory", params={"query": args.query, "limit": args.limit})
        ).json()
        for entry in result:
            print(entry["memory_type"], "|", entry["title"], "|", entry["content"][:160])
    elif args.command == "save-memory":
        result = asyncio.run(
            request(
                "POST",
                "/v1/projects/" + args.project + "/memory",
                json={"title": args.title, "content": args.content, "memory_type": args.memory_type, "tags": [], "confidence": 1.0},
            )
        ).json()
        print("saved:", result["id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
