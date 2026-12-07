from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from uuid import uuid4

_MAX_INCIDENTS = 200
_LOCK = Lock()
_INCIDENTS: deque[dict[str, Any]] = deque(maxlen=_MAX_INCIDENTS)


def record_incident(
    *,
    category: str,
    severity: str,
    title: str,
    detail: str,
    action_taken: str = "",
    resolved: bool = False,
) -> dict[str, Any]:
    """Store a bounded recent-incident record for watchdog & dashboard visibility."""
    entry = {
        "id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "category": category.strip()[:64] or "system",
        "severity": severity.strip().lower()[:16] or "warning",
        "title": title.strip()[:200],
        "detail": detail.strip()[:1000],
        "action_taken": action_taken.strip()[:300],
        "resolved": bool(resolved),
    }
    with _LOCK:
        _INCIDENTS.appendleft(entry)
    return dict(entry)


def list_incidents(*, limit: int = 50) -> list[dict[str, Any]]:
    bounded = max(1, min(limit, _MAX_INCIDENTS))
    with _LOCK:
        return [dict(item) for item in list(_INCIDENTS)[:bounded]]


def clear_incidents() -> int:
    with _LOCK:
        count = len(_INCIDENTS)
        _INCIDENTS.clear()
        return count
