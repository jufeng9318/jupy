"""
Proposal gate of the AI assistant.

The generated source code never enters the strategy directory directly.
It is written into a staging folder inside the session archive and stays
there until a human approves it. Only the approval path calls the
existing strategy services, which check the source code again.

The AST guard of the web service stays the only judge of whether a piece
of code is safe, so the gate never accepts a source the guard rejects.
"""

import re
import hashlib
import difflib
from datetime import datetime
from pathlib import Path
from typing import Any

from vnpy.web.security.ast_guard import (
    SafetyError,
    Violation,
    check_strategy_source,
)


PROPOSAL_KIND_CREATE: str = "create_strategy"
PROPOSAL_KIND_UPDATE: str = "update_source"

PROPOSAL_STATUS_PENDING: str = "pending"
PROPOSAL_STATUS_APPROVED: str = "approved"
PROPOSAL_STATUS_REJECTED: str = "rejected"

PROPOSAL_FILENAME: str = "proposal.json"
PROPOSAL_SOURCE_FILENAME: str = "source.py"

# The proposal id is used as a directory name, so it is restricted to
# the characters that can never escape the proposals directory
PROPOSAL_ID_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_-]+$")


class ProposalError(Exception):
    """
    Raised when a proposal cannot be created or processed.
    """


def hash_source(source: str) -> str:
    """
    Return the hash of a source code.
    """
    return hashlib.sha1(source.encode("utf-8")).hexdigest()


def build_diff(old_source: str, new_source: str) -> str:
    """
    Build the unified diff between two versions of a source code.
    """
    diff: list[str] = list(difflib.unified_diff(
        old_source.splitlines(keepends=True),
        new_source.splitlines(keepends=True),
        fromfile="current",
        tofile="proposed",
        n=3
    ))

    return "".join(diff)


def summarize_diff(old_source: str, new_source: str) -> dict[str, Any]:
    """
    Summarize the difference between two versions of a source code.
    """
    diff: str = build_diff(old_source, new_source)

    added: int = 0
    removed: int = 0

    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1

    return {
        "added_lines": added,
        "removed_lines": removed,
        "diff": diff,
    }


def format_violations(violations: list[Violation]) -> list[dict[str, Any]]:
    """
    Convert the violations of the AST guard into a serializable form.
    """
    return [
        {
            "line": violation.line,
            "column": violation.column,
            "rule": violation.rule,
            "message": violation.message,
        }
        for violation in violations
    ]


def create_proposal(
    proposals_path: Path,
    session_id: str,
    kind: str,
    target_name: str,
    source: str,
    old_source: str = ""
) -> dict[str, Any]:
    """
    Create a proposal holding a generated source code.

    The source code is checked by the AST guard before it is written, so
    an unsafe proposal never reaches the disk.
    """
    violations: list[Violation] = check_strategy_source(source, f"{target_name}.py")

    if violations:
        raise SafetyError(violations)

    if kind == PROPOSAL_KIND_UPDATE and not old_source:
        raise ProposalError("修改已有策略时缺少原始源码，无法生成差异")

    proposal_id: str = hash_source(source)[:12]
    folder: Path = Path(proposals_path).joinpath(proposal_id)

    if folder.exists():
        raise ProposalError(f"提案{proposal_id}已存在，内容未发生变化")

    folder.mkdir(parents=True)

    source_path: Path = folder.joinpath(PROPOSAL_SOURCE_FILENAME)
    with open(source_path, mode="w+", encoding="UTF-8") as f:
        f.write(source)

    proposal: dict[str, Any] = {
        "proposal_id": proposal_id,
        "session_id": session_id,
        "kind": kind,
        "target_name": target_name,
        "source": source,
        "source_hash": hash_source(source),
        "ast_ok": True,
        "violations": [],
        "diff": summarize_diff(old_source, source),
        "status": PROPOSAL_STATUS_PENDING,
        "created_at": datetime.now().isoformat(),
    }

    from .session import write_json

    write_json(folder.joinpath(PROPOSAL_FILENAME), proposal)

    return proposal


def load_proposal(proposals_path: Path, proposal_id: str) -> dict[str, Any] | None:
    """
    Load a proposal of a session.
    """
    if not PROPOSAL_ID_PATTERN.match(proposal_id):
        return None

    path: Path = Path(proposals_path).joinpath(proposal_id).joinpath(PROPOSAL_FILENAME)

    if not path.exists():
        return None

    import json

    try:
        with open(path, encoding="UTF-8") as f:
            data: Any = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None

    return data if isinstance(data, dict) else None


def list_proposals(proposals_path: Path) -> list[dict[str, Any]]:
    """
    List the proposals of a session, newest first.
    """
    root: Path = Path(proposals_path)

    if not root.exists():
        return []

    proposals: list[dict[str, Any]] = []

    for folder in root.iterdir():
        if not folder.is_dir():
            continue

        proposal: dict[str, Any] | None = load_proposal(root, folder.name)

        if proposal:
            proposals.append(proposal)

    return sorted(proposals, key=lambda p: p.get("created_at", ""), reverse=True)


def update_proposal(proposals_path: Path, proposal: dict[str, Any]) -> None:
    """
    Save the updated state of a proposal.
    """
    from .session import write_json

    path: Path = Path(proposals_path).joinpath(
        str(proposal["proposal_id"])
    ).joinpath(PROPOSAL_FILENAME)
    write_json(path, proposal)


def reject_proposal(proposals_path: Path, proposal: dict[str, Any], reason: str) -> dict[str, Any]:
    """
    Reject a proposal and remove its staged source code.
    """
    proposal = dict(proposal)
    proposal["status"] = PROPOSAL_STATUS_REJECTED
    proposal["reject_reason"] = reason
    proposal["rejected_at"] = datetime.now().isoformat()

    update_proposal(proposals_path, proposal)

    folder: Path = Path(proposals_path).joinpath(str(proposal["proposal_id"]))
    source_path: Path = folder.joinpath(PROPOSAL_SOURCE_FILENAME)

    if source_path.exists():
        source_path.unlink()

    return proposal


def read_proposal_source(proposals_path: Path, proposal_id: str) -> str:
    """
    Read the source code staged by a proposal.
    """
    if not PROPOSAL_ID_PATTERN.match(proposal_id):
        raise ProposalError(f"非法的提案编号：{proposal_id}")

    path: Path = Path(proposals_path).joinpath(
        proposal_id
    ).joinpath(PROPOSAL_SOURCE_FILENAME)

    if not path.exists():
        raise ProposalError(f"找不到提案{proposal_id}的源码")

    with open(path, encoding="UTF-8") as f:
        return f.read()
