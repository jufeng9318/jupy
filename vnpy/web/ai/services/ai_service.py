"""
Business services of the AI assistant exposed to the web frontend.

The service owns the sessions, drives the agent loop and processes the
approvals of the proposals. The write path always goes through the
existing strategy services, so the safety rules of the platform are
applied exactly once and in a single place.
"""

from pathlib import Path
from typing import Any

from vnpy.ai.audit import load_audit, record_approval, record_rejection
from vnpy.ai.config import AiConfig, load_ai_config, save_ai_config
from vnpy.ai.llm import LlmClient
from vnpy.ai.proposal import (
    PROPOSAL_KIND_CREATE,
    PROPOSAL_KIND_UPDATE,
    PROPOSAL_STATUS_APPROVED,
    PROPOSAL_STATUS_PENDING,
    list_proposals,
    load_proposal,
    reject_proposal as ai_reject_proposal,
)
from vnpy.ai.prompts import build_system_prompt
from vnpy.ai.session import (
    SESSION_STATUS_ACTIVE,
    SessionArchive,
    create_session,
    list_sessions,
    load_session,
    mark_interrupted_sessions,
    validate_session_id,
)
from vnpy.ai.tools.registry import ToolContext, get_registry

from ...core.paths import get_user_ai_path, get_user_root
from ...security.ast_guard import SafetyError


class AiUnavailable(Exception):
    """
    Raised when the AI assistant is not usable.
    """


def get_config(user_id: str) -> AiConfig:
    """
    Return the configuration of the model service of a user.
    """
    return load_ai_config(get_user_root(user_id))


def save_config(user_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """
    Save the configuration of the model service of a user.
    """
    current: AiConfig = get_config(user_id)

    base_url: str = str(data.get("base_url", current.base_url) or current.base_url)
    model: str = str(data.get("model", current.model) or current.model)
    timeout: int = int(data.get("timeout", current.timeout) or current.timeout)
    max_steps: int = int(data.get("max_steps", current.max_steps) or current.max_steps)
    temperature: float = float(
        data.get("temperature", current.temperature)
        if data.get("temperature") is not None
        else current.temperature
    )
    token_budget: int = int(
        data.get("token_budget", 0) or current.token_budget
    )
    api_key: str = str(data.get("api_key", "") or "")

    config: AiConfig = AiConfig(
        base_url=base_url,
        api_key=api_key or current.api_key,
        model=model,
        timeout=timeout,
        max_steps=max_steps,
        temperature=temperature,
        token_budget=token_budget,
    )
    save_ai_config(get_user_root(user_id), config)

    return config.safe_dict()


def list_tools(user_id: str) -> list[dict[str, Any]]:
    """
    Return the tools available to the AI assistant.
    """
    return get_registry().list_dicts(None)


def new_session(
    user_id: str,
    title: str = "",
    allow_write: bool = False
) -> dict[str, Any]:
    """
    Create a new AI session.
    """
    config: AiConfig = get_config(user_id)

    archive: SessionArchive = create_session(
        get_user_ai_path(user_id),
        user_id,
        title=title,
        client="web",
        model=config.model,
    )

    meta: dict[str, Any] = archive.load_meta()
    meta["allow_write"] = allow_write
    archive.save_meta(meta)

    return meta


def get_sessions(user_id: str) -> list[dict[str, Any]]:
    """
    List the sessions of a user.
    """
    return list_sessions(get_user_ai_path(user_id))


def _ensure_session_exists(user_id: str, session_id: str) -> None:
    """
    Raise when the session does not belong to the user.
    """
    validate_session_id(session_id)
    meta_path: Path = get_user_ai_path(user_id).joinpath(session_id, "meta.json")

    if not meta_path.exists():
        raise KeyError("找不到该会话")


def get_session(user_id: str, session_id: str) -> dict[str, Any]:
    """
    Return a single session with its messages.
    """
    _ensure_session_exists(user_id, session_id)
    archive: SessionArchive = load_session(get_user_ai_path(user_id), session_id)
    meta: dict[str, Any] = archive.load_meta()

    if not meta:
        raise KeyError("找不到该会话")

    meta["messages"] = archive.load_messages()
    meta["tool_calls"] = archive.load_tool_calls()

    return meta


def delete_session(user_id: str, session_id: str) -> None:
    """
    Delete a session of a user.
    """
    from vnpy.ai.session import delete_session as ai_delete_session

    _ensure_session_exists(user_id, session_id)
    ai_delete_session(get_user_ai_path(user_id), session_id)


async def chat(
    user_id: str,
    session_id: str,
    content: str,
    allow_write: bool = False,
    context: str = "",
    on_event: Any = None
) -> dict[str, Any]:
    """
    Run one turn of the conversation.
    """
    from vnpy.ai.agent import Agent

    config: AiConfig = get_config(user_id)

    if not config.configured:
        raise AiUnavailable(
            "尚未配置模型服务，请先在AI设置中填写接口地址、密钥和模型名称"
        )

    _ensure_session_exists(user_id, session_id)
    archive: SessionArchive = load_session(get_user_ai_path(user_id), session_id)
    meta: dict[str, Any] = archive.load_meta()

    if not meta:
        raise KeyError("找不到该会话")

    history: list[dict[str, Any]] = [
        entry for entry in archive.load_messages()
        if entry.get("role") in {"user", "assistant"}
    ]

    user_message: dict[str, Any] = {"role": "user", "content": content}
    archive.append_message(user_message)
    history.append(user_message)

    client: LlmClient = LlmClient(config)
    tool_context: ToolContext = ToolContext(
        user_id=user_id,
        session_id=session_id,
        client="web",
    )

    agent: Agent = Agent(
        client=client,
        registry=get_registry(),
        context=tool_context,
        allow_write=allow_write,
        max_steps=config.max_steps,
        system_prompt=build_system_prompt(context),
        token_budget=config.token_budget,
    )

    result = await agent.run(history, on_event=on_event)

    archive.append_message({
        "role": "assistant",
        "content": result.content,
        "reason": result.reason,
    })

    for call in result.tool_calls:
        archive.append_tool_call(call)

    import time

    meta["steps"] = result.steps
    meta["allow_write"] = allow_write
    meta["status"] = SESSION_STATUS_ACTIVE
    meta["last_message_at"] = time.time()
    archive.save_meta(meta)

    return result.to_dict()


def get_proposals(user_id: str, session_id: str) -> list[dict[str, Any]]:
    """
    List the proposals of a session.
    """
    _ensure_session_exists(user_id, session_id)
    proposals_path: Path = get_user_ai_path(user_id).joinpath(session_id, "proposals")
    return list_proposals(proposals_path)


def approve_proposal(
    user_id: str,
    session_id: str,
    proposal_id: str
) -> dict[str, Any]:
    """
    Apply a proposal to the strategy registry.

    The existing strategy services are used, so the source code is
    checked by the AST guard again before it is written.
    """
    from vnpy.web.services import strategy_service
    from ...core.runtime import get_runtime

    validate_session_id(session_id)
    proposals_path: Path = get_user_ai_path(user_id).joinpath(session_id, "proposals")
    proposal: dict[str, Any] | None = load_proposal(proposals_path, proposal_id)

    if proposal is None:
        raise KeyError("找不到该提案")

    if proposal.get("status") != PROPOSAL_STATUS_PENDING:
        raise ValueError("该提案已被处理")

    source: str = str(proposal.get("source", ""))
    target_name: str = str(proposal.get("target_name", ""))
    kind: str = str(proposal.get("kind", ""))

    engine = get_runtime().get_strategy_engine(user_id)

    try:
        if kind == PROPOSAL_KIND_CREATE:
            strategy_service.create_strategy(engine, target_name, source)
        elif kind == PROPOSAL_KIND_UPDATE:
            strategy_service.write_source(engine, target_name, source)
        else:
            raise ValueError(f"未知的提案类型：{kind}")
    except SafetyError:
        raise
    except Exception as e:
        raise ValueError(f"应用提案失败：{e}") from e

    proposal["status"] = PROPOSAL_STATUS_APPROVED
    proposal["approved_at"] = _now_iso()

    from vnpy.ai.proposal import update_proposal

    update_proposal(proposals_path, proposal)

    record_approval(
        get_user_ai_path(user_id),
        user_id,
        session_id,
        source,
        [],
        proposal_id,
        target_name,
    )

    return proposal


def reject_proposal(
    user_id: str,
    session_id: str,
    proposal_id: str,
    reason: str = ""
) -> dict[str, Any]:
    """
    Reject a proposal and remove its staged source code.
    """
    validate_session_id(session_id)
    proposals_path: Path = get_user_ai_path(user_id).joinpath(session_id, "proposals")
    proposal: dict[str, Any] | None = load_proposal(proposals_path, proposal_id)

    if proposal is None:
        raise KeyError("找不到该提案")

    if proposal.get("status") != PROPOSAL_STATUS_PENDING:
        raise ValueError("该提案已被处理")

    updated: dict[str, Any] = ai_reject_proposal(
        proposals_path, proposal, reason or "用户拒绝"
    )

    record_rejection(
        get_user_ai_path(user_id),
        user_id,
        session_id,
        str(proposal.get("source", "")),
        proposal_id,
        str(proposal.get("target_name", "")),
        reason or "用户拒绝",
    )

    return updated


def get_audit(user_id: str, session_id: str = "") -> list[dict[str, Any]]:
    """
    Return the audit entries of a user.
    """
    return load_audit(get_user_ai_path(user_id), session_id)


def recover_sessions(user_id: str) -> int:
    """
    Mark the sessions left active by a previous service as interrupted.
    """
    return mark_interrupted_sessions(get_user_ai_path(user_id))


def _now_iso() -> str:
    """
    Return the current time in iso format.
    """
    from datetime import datetime

    return datetime.now().isoformat()
