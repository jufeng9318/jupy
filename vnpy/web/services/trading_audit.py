"""
Trading operation audit log of the web service.

Every trading action records the operator, the action, the gateway and
the order summary into an append only jsonl file under the data root.
Credentials of the gateway connection are never written to the log.
"""

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


AUDIT_DIR_NAME: str = "audit"
AUDIT_FILENAME: str = "trading.jsonl"
DEFAULT_LIMIT: int = 100
MAX_LIMIT: int = 500

_lock: threading.Lock = threading.Lock()


def get_audit_path() -> Path:
    """
    Return the path of the trading audit log.
    """
    from ..core.paths import get_data_root

    directory: Path = get_data_root().joinpath(AUDIT_DIR_NAME)
    directory.mkdir(parents=True, exist_ok=True)
    return directory.joinpath(AUDIT_FILENAME)


def record_event(
    user_id: str,
    action: str,
    success: bool = True,
    gateway_name: str = "",
    detail: dict[str, Any] | None = None,
    error: str = ""
) -> dict[str, Any]:
    """
    Append one trading operation to the audit log.
    """
    entry: dict[str, Any] = {
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "user_id": user_id,
        "action": action,
        "success": success,
        "gateway_name": gateway_name,
        "detail": detail or {},
        "error": error,
    }

    line: str = json.dumps(entry, ensure_ascii=False, default=str)

    with _lock:
        with open(get_audit_path(), mode="a", encoding="UTF-8") as f:
            f.write(line + "\n")

    return entry


def list_events(limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
    """
    Return the latest trading operations in reverse chronological order.
    """
    count: int = max(1, min(int(limit), MAX_LIMIT))
    path: Path = get_audit_path()

    if not path.exists():
        return []

    with _lock:
        with open(path, encoding="UTF-8") as f:
            lines: list[str] = f.readlines()

    events: list[dict[str, Any]] = []

    for line in reversed(lines):
        text: str = line.strip()

        if not text:
            continue

        try:
            events.append(json.loads(text))
        except json.JSONDecodeError:
            continue

        if len(events) >= count:
            break

    return events
