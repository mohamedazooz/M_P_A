"""Outbound notification worker for the single M_P_A Telegram bot.

Hermes is the only inbound update consumer (polling or webhook). This worker
uses the same bot token only for outbound messages and menu configuration. It
must never call getUpdates, setWebhook, or deleteWebhook.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
from typing import Any
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import httpx

from .config import get_settings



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
        lines.extend(["", f"🧠 {inference.get('model', '?')} ready={inference.get('ready')}"])
    return "\n".join(lines)


def allowed_user_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if chunk.isdigit():
            ids.add(int(chunk))
    return ids


def is_alert_task(task: dict[str, Any]) -> bool:
    return task.get("status") in {"failed", "tests_failed", "dispatch_failed"}


def format_alert(task: dict[str, Any]) -> str:
    task_id = str(task.get("id", ""))[:8]
    slug = task.get("project_slug", "?")
    status = task.get("status", "?")
    created = str(task.get("created_at", ""))[:16].replace("T", " ")
    error = task.get("error") or task.get("result") or {}
    detail = ""
    if isinstance(error, dict):
        detail = str(error.get("message") or error.get("detail") or error.get("summary") or "")
    elif isinstance(error, str):
        detail = error
    detail = detail[:700]
    lines = [
        f"⚠️ مشكلة في المهمة — {slug} · {task_id}",
        f"الحالة: {status}",
        f"الوقت: {created}",
    ]
    if detail:
        lines.append("التفاصيل: " + detail)
    lines.append("افتح المهمة لمراجعة السجل واختيار الإجراء المناسب.")
    return "\n".join(lines)


def format_system_failure_alert(
    status_payload: dict[str, Any] | None = None,
    incidents: list[dict[str, Any]] | None = None,
    control_plane_error: str | None = None,
) -> str | None:
    """Format a failure-only alert explaining where, why, and what caused the fault."""
    lines: list[str] = []
    if control_plane_error:
        lines.extend([
            "🚨 عطل في النظام — control_plane",
            "المكان: control_plane (واجهة التحكم غير متاحة)",
            f"السبب: {control_plane_error[:500]}",
        ])
        return "\n".join(lines)

    payload = status_payload or {}
    services = payload.get("services", {})
    unhealthy = {name: val for name, val in sorted(services.items()) if val != "ok"}
    inference = payload.get("inference", {})
    inference_down = inference.get("ready") is False
    unresolved = [inc for inc in (incidents or []) if not inc.get("resolved")]

    if not unhealthy and not inference_down and not unresolved:
        return None

    lines.append("🚨 تنبيه عطل في M_P_A")
    if unhealthy:
        lines.append("")
        lines.append("📍 الخدمات المتعطلة (فين):")
        for name, val in unhealthy.items():
            reason = "الخدمة لا تستجيب أو متوقفة" if val == "unavailable" else "الخدمة تعمل بشكل متدهور (degraded)"
            lines.append(f"• {name}: {val} — {reason}")
    if inference_down:
        lines.append("")
        lines.append(f"🧠 مشكلة في النموذج (inference): model={inference.get('model')}, ready=False")
    if unresolved:
        lines.append("")
        lines.append("🔍 السبب والتفاصيل:")
        for inc in unresolved[:5]:
            title = str(inc.get("title", "عطل غير محدد"))
            category = str(inc.get("category", "system"))
            detail = str(inc.get("detail", "")).strip()
            action = str(inc.get("action_taken", "")).strip()
            lines.append(f"• [{category}] {title}")
            if detail:
                lines.append(f"  السبب: {detail[:400]}")
            if action:
                lines.append(f"  الإجراء المتخذ: {action[:200]}")

    return "\n".join(lines)


def task_deep_link(base_url: str, page: str = "runs", task_id: str | None = None) -> str:
    parts = urlsplit(base_url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["page"] = page
    if task_id:
        query["task_id"] = task_id
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def alert_buttons(
    task: dict[str, Any],
    web_ui_url: str,
    chat_id: int | str | None = None,
) -> list[list[dict[str, Any]]]:
    if not is_alert_task(task):
        return []
    target = task_deep_link(web_ui_url, "runs", str(task.get("id", "")))
    button: dict[str, Any] = {"text": "🌐 افتح المهمة في M_P_A"}
    # Telegram Web App inline buttons are supported in private chats only.
    # Groups and channels receive a normal HTTPS deep link.
    is_private_chat = isinstance(chat_id, int) and chat_id > 0
    if is_private_chat:
        button["web_app"] = {"url": target}
    else:
        button["url"] = target
    return [[button]]

class TelegramDashboard:
    """Outbound-only notifier; Hermes owns all inbound Telegram updates."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bot_token = settings.telegram_bot_token.get_secret_value()
        self.allowed = allowed_user_ids(settings.telegram_allowed_users)
        home = settings.telegram_home_channel.strip()
        if not home and len(self.allowed) == 1:
            home = str(next(iter(self.allowed)))
        self.home_chat_id: int | str | None = int(home) if home.lstrip("-").isdigit() else (home or None)
        self.control_plane_url = settings.control_plane_url.rstrip("/")
        self.api_token = settings.api_token.get_secret_value()
        self.refresh_seconds = settings.telegram_dashboard_refresh_seconds
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(35.0))
        self.pinned_chat_id: int | str | None = self.home_chat_id
        self.pinned_message_id: int | None = None
        self.web_ui_url = settings.web_ui_url or "http://127.0.0.1:8081"
        self.alerted_tasks: set[str] = set()
        self.last_failure_signature: str | None = None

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
            raise RuntimeError(f"Telegram {method} failed")
        return body

    async def _control_plane(self, method: str, path: str) -> Any:
        response = await self.client.request(
            method,
            self.control_plane_url + path,
            headers=self._auth_headers(),
        )
        response.raise_for_status()
        return response.json()

    async def render_board(self) -> tuple[str, list[list[dict[str, str]]], list[dict[str, Any]]]:
        status_payload = await self._control_plane("GET", "/v1/system/status")
        tasks = await self._control_plane("GET", "/v1/tasks?limit=30")
        text = format_system_status(status_payload) + "\n\n" + format_task_board(tasks)
        buttons = [[{"text": "🌐 افتح لوحة M_P_A", "url": self.web_ui_url}]]
        return text, buttons, tasks

    async def send_alert(self, chat_id: int | str, text: str, buttons: list[list[dict[str, str]]]) -> None:
        await self._telegram("sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "reply_markup": {"inline_keyboard": buttons},
            "disable_web_page_preview": True,
        })

    async def upsert_pinned_board(self, chat_id: int | str) -> None:
        """Check system health and tasks; send Telegram alerts ONLY on failures."""
        buttons = [[{"text": "🌐 افتح لوحة M_P_A", "url": self.web_ui_url}]]
        try:
            status_payload = await self._control_plane("GET", "/v1/system/status")
            tasks = await self._control_plane("GET", "/v1/tasks?limit=30")
            try:
                incidents = await self._control_plane("GET", "/v1/system/incidents?limit=20")
                if not isinstance(incidents, list):
                    incidents = []
            except (httpx.HTTPError, RuntimeError, ValueError):
                incidents = []
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:
            sig = f"cp:{type(exc).__name__}:{str(exc)[:120]}"
            if sig != self.last_failure_signature:
                alert_text = format_system_failure_alert(control_plane_error=f"{type(exc).__name__}: {exc}")
                if alert_text:
                    with contextlib.suppress(httpx.HTTPError, RuntimeError):
                        await self.send_alert(chat_id, alert_text, buttons)
                        self.last_failure_signature = sig
            return

        for task in tasks:
            task_id = str(task.get("id", ""))
            if is_alert_task(task) and task_id not in self.alerted_tasks:
                self.alerted_tasks.add(task_id)
                with contextlib.suppress(httpx.HTTPError, RuntimeError):
                    await self.send_alert(chat_id, format_alert(task), alert_buttons(task, self.web_ui_url, chat_id))

        services = status_payload.get("services", {})
        unhealthy = tuple(sorted((k, v) for k, v in services.items() if v != "ok"))
        inference_down = status_payload.get("inference", {}).get("ready") is False
        unresolved = [inc for inc in incidents if not inc.get("resolved")]
        if unhealthy or inference_down or unresolved:
            inc_keys = tuple(str(inc.get("id") or inc.get("title") or "") for inc in unresolved[:5])
            sig = f"sys:{unhealthy}|inf:{inference_down}|inc:{inc_keys}"
            if sig != self.last_failure_signature:
                alert_text = format_system_failure_alert(status_payload=status_payload, incidents=unresolved)
                if alert_text:
                    with contextlib.suppress(httpx.HTTPError, RuntimeError):
                        await self.send_alert(chat_id, alert_text, buttons)
                        self.last_failure_signature = sig
        else:
            self.last_failure_signature = None

    async def run(self) -> None:
        if not self.bot_token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is required for Telegram notifications")
        if not self.home_chat_id:
            raise RuntimeError(
                "Set TELEGRAM_HOME_CHANNEL to the private chat or group ID; "
                "a single TELEGRAM_ALLOWED_USERS entry can be used as a DM fallback."
            )
        if self.web_ui_url.startswith("https://"):
            with contextlib.suppress(httpx.HTTPError, RuntimeError):
                await self._telegram("setChatMenuButton", {
                    "menu_button": {
                        "type": "web_app",
                        "text": "M_P_A",
                        "web_app": {"url": self.web_ui_url},
                    }
                })

        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop.set)

        try:
            while not stop.is_set():
                try:
                    await self.upsert_pinned_board(self.home_chat_id)
                except (httpx.HTTPError, RuntimeError, KeyError, ValueError):
                    # Hermes remains independent; notifier reconnects on the next interval.
                    pass
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=self.refresh_seconds)
        finally:
            await self.client.aclose()


def main() -> None:
    asyncio.run(TelegramDashboard().run())


if __name__ == "__main__":
    main()
