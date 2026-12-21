"""
Session archive of the AI assistant.

Every session owns an immutable directory holding the messages, the tool
calls and the generated code hashes::

    <user_root>/ai_sessions/<session_id>/
    ├── meta.json          # session description and state
    ├── messages.jsonl     # the conversation with the model
    ├── tools.jsonl        # the tool calls and their results
    ├── code_hashes.json   # the hashes of the generated source code
    └── proposals/         # the source code waiting for an approval

The archive is the audit trail of the assistant, so it is written with
the same atomic write strategy as the backtest recorder.
"""

import os
import re
import json
import time
import uuid
import shutil
import threading
from pathlib import Path
from typing import Any

from vnpy.trader.locale import _


SESSION_FILENAME: str = "meta.json"
MESSAGES_FILENAME: str = "messages.jsonl"
TOOLS_FILENAME: str = "tools.jsonl"
CODE_HASHES_FILENAME: str = "code_hashes.json"
PROPOSALS_DIRNAME: str = "proposals"

# The states of a session
SESSION_STATUS_ACTIVE: str = "active"
SESSION_STATUS_FINISHED: str = "finished"
SESSION_STATUS_INTERRUPTED: str = "interrupted"

# The session id enters the file path, so it is restricted to the
# characters that can never escape the session root
SESSION_ID_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_-]+$")


def validate_session_id(session_id: str) -> str:
    """
    Validate a session id and return it unchanged.

    The id is used as a directory name, so path separators and parent
    references are rejected.
    """
    if not session_id or not SESSION_ID_PATTERN.match(session_id):
        raise ValueError(_("非法的会话编号"))

    return session_id


def write_json(path: Path, data: Any) -> None:
    """
    Write a json document atomically.

    The content is written into a temporary file first and then moved
    into place, so that a crash never leaves a truncated document behind.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    temp_path: Path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")

    try:
        with open(temp_path, mode="w+", encoding="UTF-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False, default=str)

        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


def append_jsonl(path: Path, entry: dict[str, Any]) -> None:
    """
    Append a single entry into a json lines file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, mode="a", encoding="UTF-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """
    Read a json lines file, skipping the broken lines.
    """
    if not path.exists():
        return []

    entries: list[dict[str, Any]] = []

    with open(path, encoding="UTF-8") as f:
        for line in f:
            line = line.strip()

            if not line:
                continue

            try:
                data: Any = json.loads(line)
            except json.JSONDecodeError:
                continue

            if isinstance(data, dict):
                entries.append(data)

    return entries


class SessionArchive:
    """
    The archive of a single AI session.
    """

    def __init__(self, base_path: Path, session_id: str = "") -> None:
        """
        Constructor.
        """
        if session_id:
            self.session_id: str = validate_session_id(session_id)
        else:
            self.session_id = uuid.uuid4().hex

        self.base_path: Path = Path(base_path)
        self.path: Path = self.base_path.joinpath(self.session_id)
        self.path.mkdir(parents=True, exist_ok=True)
        self.proposals_path: Path = self.path.joinpath(PROPOSALS_DIRNAME)
        self.proposals_path.mkdir(parents=True, exist_ok=True)

        self._lock: threading.Lock = threading.Lock()

    @property
    def meta_path(self) -> Path:
        """
        Path of the session meta file.
        """
        return self.path.joinpath(SESSION_FILENAME)

    @property
    def messages_path(self) -> Path:
        """
        Path of the session message file.
        """
        return self.path.joinpath(MESSAGES_FILENAME)

    @property
    def tools_path(self) -> Path:
        """
        Path of the session tool call file.
        """
        return self.path.joinpath(TOOLS_FILENAME)

    @property
    def code_hashes_path(self) -> Path:
        """
        Path of the session code hash file.
        """
        return self.path.joinpath(CODE_HASHES_FILENAME)

    def save_meta(self, meta: dict[str, Any]) -> None:
        """
        Save the meta of the session.
        """
        with self._lock:
            write_json(self.meta_path, meta)

    def load_meta(self) -> dict[str, Any]:
        """
        Load the meta of the session.
        """
        if not self.meta_path.exists():
            return {}

        try:
            with open(self.meta_path, encoding="UTF-8") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

        return data if isinstance(data, dict) else {}

    def append_message(self, message: dict[str, Any]) -> None:
        """
        Append a message into the session archive.
        """
        entry: dict[str, Any] = dict(message)
        entry.setdefault("ts", time.time())

        with self._lock:
            append_jsonl(self.messages_path, entry)

    def load_messages(self) -> list[dict[str, Any]]:
        """
        Load the messages of the session.
        """
        return read_jsonl(self.messages_path)

    def append_tool_call(self, entry: dict[str, Any]) -> None:
        """
        Append a tool call into the session archive.
        """
        record: dict[str, Any] = dict(entry)
        record.setdefault("ts", time.time())

        with self._lock:
            append_jsonl(self.tools_path, record)

    def load_tool_calls(self) -> list[dict[str, Any]]:
        """
        Load the tool calls of the session.
        """
        return read_jsonl(self.tools_path)

    def record_code_hash(
        self,
        source: str,
        source_hash: str,
        kind: str = "generate",
        proposal_id: str = ""
    ) -> None:
        """
        Record the hash of a generated source code.
        """
        with self._lock:
            data: dict[str, Any] = {"hashes": []}

            if self.code_hashes_path.exists():
                try:
                    with open(self.code_hashes_path, encoding="UTF-8") as f:
                        loaded: Any = json.load(f)
                except (json.JSONDecodeError, OSError):
                    loaded = {}

                if isinstance(loaded, dict) and isinstance(loaded.get("hashes"), list):
                    data = loaded

            hashes: list[dict[str, Any]] = data["hashes"]
            hashes.append({
                "source_hash": source_hash,
                "kind": kind,
                "proposal_id": proposal_id,
                "length": len(source),
                "ts": time.time(),
            })

            write_json(self.code_hashes_path, data)

    def load_code_hashes(self) -> dict[str, Any]:
        """
        Load the recorded code hashes of the session.
        """
        if not self.code_hashes_path.exists():
            return {}

        try:
            with open(self.code_hashes_path, encoding="UTF-8") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

        return data if isinstance(data, dict) else {}


def create_session(
    base_path: Path,
    user_id: str,
    title: str = "",
    client: str = "web",
    model: str = ""
) -> SessionArchive:
    """
    Create a new session archive.
    """
    archive: SessionArchive = SessionArchive(Path(base_path))

    meta: dict[str, Any] = {
        "session_id": archive.session_id,
        "user_id": user_id,
        "title": title or "新会话",
        "client": client,
        "model": model,
        "status": SESSION_STATUS_ACTIVE,
        "created_at": time.time(),
        "steps": 0,
    }
    archive.save_meta(meta)

    return archive


def list_sessions(base_path: Path) -> list[dict[str, Any]]:
    """
    List the sessions of a user, newest first.
    """
    root: Path = Path(base_path)

    if not root.exists():
        return []

    sessions: list[dict[str, Any]] = []

    for item in root.iterdir():
        if not item.is_dir():
            continue

        archive: SessionArchive = SessionArchive(root, item.name)
        meta: dict[str, Any] = archive.load_meta()
        meta.setdefault("session_id", item.name)
        sessions.append(meta)

    return sorted(sessions, key=lambda meta: meta.get("created_at", 0), reverse=True)


def load_session(base_path: Path, session_id: str) -> SessionArchive:
    """
    Load the archive of a specific session.
    """
    return SessionArchive(Path(base_path), session_id)


def mark_interrupted_sessions(base_path: Path) -> int:
    """
    Mark the sessions left active by a previous service as interrupted.

    An active session can only be left behind by a process that died
    without finalizing it, for example after a service restart.
    """
    root: Path = Path(base_path)

    if not root.exists():
        return 0

    count: int = 0
    error: str = str(_("服务重启，该会话已被中断"))

    for item in root.iterdir():
        if not item.is_dir():
            continue

        archive: SessionArchive = SessionArchive(root, item.name)
        meta: dict[str, Any] = archive.load_meta()

        if meta.get("status") != SESSION_STATUS_ACTIVE:
            continue

        meta["status"] = SESSION_STATUS_INTERRUPTED
        meta["error"] = error
        meta["end_time"] = time.time()
        archive.save_meta(meta)
        count += 1

    return count


def delete_session(base_path: Path, session_id: str) -> None:
    """
    Delete a session and its archive.
    """
    validate_session_id(session_id)
    path: Path = Path(base_path).joinpath(session_id)

    if path.exists():
        shutil.rmtree(path)
