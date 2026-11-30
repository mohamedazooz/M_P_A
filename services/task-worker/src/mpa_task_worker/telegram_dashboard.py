"""Telegram operations dashboard for the M_P_A software factory.

Read-only by default: renders the task board and system status as a pinned
message, and offers inline cancel buttons for running tasks. Deny-by-default:
only Telegram user IDs listed in TELEGRAM_ALLOWED_USERS are served.

Run inside the task-worker image:
    python -m mpa_task_worker.telegram_dashboard
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import signal
from typing import Any

import httpx

from .config import get_settings

TERMINAL_STATUSES = {"completed", "failed", "cancelled", "tests_failed", "dispatch_failed"}
ACTIVE_STATUSES = {"queued", "dispatching", "running", "streaming"}

STATUS_ICONS = {
    "queued": "⏳",
    "dispatching": "🚚",
    "running": "🏃",
    "streaming": "📡",
    "completed": "✅",
    "tests_passed": "🧪",
    "failed": "❌",
    "tests_failed": "🧪❌",
    "cancelled": "🛑",
    "dispatch_failed": "⚠️",
}


def format_task_board(tasks: list[dict[str, Any]], limit: int = 8) -> str:
    lines = ["🏭 M_P_A Task Board", ""]
    if not tasks:
        lines.append("No tasks yet. Send a prompt to start one.")
    for task in tasks[:limit]:
        icon = STATUS_ICONS.get(task.get("status", ""), "•")
        slug = task.get("project_slug", "?")
        task_id = str(task.get("id", ""))[:8]
        created = str(task.get("created_at", ""))[:16].replace("T", " ")
        lines.append(f"{icon} {slug} · {task_id} · {created}")
    remaining = len(tasks) - min(len(tasks), limit)
    if remaining > 0:
        lines.append(f"…and {remaining} more")
    return "\n".join(lines)


def format_system_status(status_payload: dict[str, Any]) -> str:
    services = status_payload.get("services", {})
    overall = status_payload.get("overall", "unknown")
    icon = "🟢" if overall == "healthy" else "🟡"
    lines = [f"{icon} M_P_A {overall}", ""]
    for name, value in sorted(services.items()):
        marker = "✅" if value == "ok" else "❌" if value in {"unavailable", "degraded"} else "•"
        lines.append(f"{marker} {name}: {value}")
    inference = status_payload.get("inference", {})
    if inference:
        lines.append("")
        lines.append(f"🧠 {inference.get('model', '?')} ready={inference.get('ready')}")
    return "\n".join(lines)


def cancel_buttons(tasks: list[dict[str, Any]]) -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    for task in tasks:
        if task.get("status") in ACTIVE_STATUSES:
            task_id = str(task.get("id", ""))
            slug = task.get("project_slug", "?")
            rows.append([
                {
                    "text": f"🛑 Cancel {slug} {task_id[:8]}",
                    "callback_data": "cancel:" + task_id,
                }
            ])
    return rows


def parse_cancel_callback(data: str) -> str | None:
    if not data.startswith("cancel:"):
        return None
    task_id = data[len("cancel:"):]
    if len(task_id) != 36 or task_id.count("-") != 4:
        return None
    return task_id


def allowed_user_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if chunk.isdigit():
            ids.add(int(chunk))
    return ids


class TelegramDashboard:
    def __init__(self) -> None:
        settings = get_settings()
        self.bot_token = (
            settings.telegram_dashboard_bot_token.get_secret_value()
            or settings.telegram_bot_token.get_secret_value()
        )
        self.allowed = allowed_user_ids(settings.telegram_allowed_users)
        self.control_plane_url = settings.control_plane_url.rstrip("/")
        self.api_token = settings.api_token.get_secret_value()
        self.refresh_seconds = settings.telegram_dashboard_refresh_seconds
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(35.0))
        self.pinned_chat_id: int | None = None
        self.pinned_message_id: int | None = None

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": "Bearer " + self.api_token}

    async def _telegram(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.client.post(
            f"https://api.telegram.org/bot{self.bot_token}/{method}",
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {json.dumps(body)[:200]}")
        return body

    async def _control_plane(self, method: str, path: str) -> Any:
        response = await self.client.request(
            method,
            self.control_plane_url + path,
            headers=self._auth_headers(),
        )
        response.raise_for_status()
        return response.json()

    async def _control_plane_post(self, path: str) -> Any:
        response = await self.client.post(
            self.control_plane_url + path,
            headers=self._auth_headers(),
            json={},
        )
        response.raise_for_status()
        return response.json() if response.content else {}

    async def render_board(self) -> tuple[str, list[list[dict[str, str]]]]:
        status_payload = await self._control_plane("GET", "/v1/system/status")
        tasks = await self._control_plane("GET", "/v1/tasks?limit=30")
        text = format_system_status(status_payload) + "\n\n" + format_task_board(tasks)
        return text, cancel_buttons(tasks)

    async def upsert_pinned_board(self, chat_id: int) -> None:
        text, buttons = await self.render_board()
        if self.pinned_chat_id == chat_id and self.pinned_message_id is not None:
            try:
                await self._telegram("editMessageText", {
                    "chat_id": chat_id,
                    "message_id": self.pinned_message_id,
                    "text": text,
                    "reply_markup": {"inline_keyboard": buttons},
                })
                return
            except (httpx.HTTPError, RuntimeError):
                pass
        sent = await self._telegram("sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "reply_markup": {"inline_keyboard": buttons},
        })
        self.pinned_chat_id = chat_id
        self.pinned_message_id = sent["result"]["message_id"]
        with contextlib.suppress(httpx.HTTPError, RuntimeError):
            await self._telegram("pinChatMessage", {
                "chat_id": chat_id,
                "message_id": self.pinned_message_id,
                "disable_notification": True,
            })

    async def handle_update(self, update: dict[str, Any]) -> None:
        message = update.get("message")
        callback = update.get("callback_query")
        if message is None and callback is None:
            return

        sender = (message or {}).get("from") or callback.get("from") or {}
        sender_id = sender.get("id")
        chat_id = (message or {}).get("chat", {}).get("id") or callback.get("message", {}).get("chat", {}).get("id")
        if chat_id is None:
            return
        if sender_id is None or sender_id not in self.allowed:
            await self._telegram("sendMessage", {
                "chat_id": chat_id,
                "text": "⛔ Not authorized. Your Telegram user ID is not in TELEGRAM_ALLOWED_USERS.",
            })
            return

        if callback is not None:
            task_id = parse_cancel_callback(str(callback.get("data", "")))
            if task_id is None:
                await self._telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Invalid cancel request."})
                return
            try:
                await self._control_plane_post(f"/v1/tasks/{task_id}/cancel")
                feedback = "🛑 Cancellation requested for " + task_id[:8]
            except httpx.HTTPError:
                feedback = "❌ Control plane rejected the cancel request."
            await self._telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": feedback})
            await self.upsert_pinned_board(chat_id)
            return

        command = str(message.get("text", "")).strip().split()
        if command and command[0] in {"/status", "/start"}:
            await self.upsert_pinned_board(chat_id)
        elif command and command[0] == "/tasks":
            tasks = await self._control_plane("GET", "/v1/tasks?limit=30")
            await self._telegram("sendMessage", {"chat_id": chat_id, "text": format_task_board(tasks, limit=30)})
        elif command and command[0] == "/cancel" and len(command) == 2:
            target = command[1]
            tasks = await self._control_plane("GET", "/v1/tasks?limit=100")
            match = next((t for t in tasks if str(t.get("id", "")).startswith(target)), None)
            if match is None:
                await self._telegram("sendMessage", {"chat_id": chat_id, "text": f"No task matching {target}"})
            else:
                await self._control_plane_post("/v1/tasks/" + str(match["id"]) + "/cancel")
                await self._telegram("sendMessage", {"chat_id": chat_id, "text": "🛑 Cancellation requested for " + str(match["id"])[:8]})
        elif command:
            await self._telegram("sendMessage", {
                "chat_id": chat_id,
                "text": "Commands: /status — board + cancel buttons, /tasks — recent tasks, /cancel <id-prefix>",
            })

    async def run(self) -> None:
        if not self.bot_token:
            raise RuntimeError(
                "TELEGRAM_DASHBOARD_BOT_TOKEN is not configured; a dedicated bot is"
                " required when the Hermes gateway polls the same token"
            )
        if not self.allowed:
            raise RuntimeError("TELEGRAM_ALLOWED_USERS is empty; deny-by-default blocks every user")
        offset = 0
        refresh_at = 0.0
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop.set)
        while not stop.is_set():
            now = loop.time()
            try:
                if self.pinned_chat_id is not None and now >= refresh_at:
                    with contextlib.suppress(httpx.HTTPError, RuntimeError):
                        await self.upsert_pinned_board(self.pinned_chat_id)
                    refresh_at = now + self.refresh_seconds
                body = await self._telegram("getUpdates", {
                    "offset": offset + 1,
                    "timeout": 25,
                    "allowed_updates": ["message", "callback_query"],
                })
                for update in body.get("result", []):
                    offset = max(offset, int(update.get("update_id", 0)))
                    with contextlib.suppress(httpx.HTTPError, RuntimeError, KeyError):
                        await self.handle_update(update)
            except httpx.HTTPError:
                await asyncio.sleep(5.0)
        await self.client.aclose()


def main() -> None:
    asyncio.run(TelegramDashboard().run())


if __name__ == "__main__":
    main()
