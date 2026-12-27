"""
Customer support service of the web platform.

The support explains how to use the platform and can inspect the read-only
state of the current user through the shared tool layer. When the user has
not configured a model service, the built-in FAQ answers the common
questions directly, so the panel stays useful in a bare deployment.
"""

import time
from typing import Any

from vnpy.ai.agent import Agent
from vnpy.ai.config import AiConfig
from vnpy.ai.llm import LlmClient
from vnpy.ai.session import (
    SESSION_STATUS_ACTIVE,
    SessionArchive,
    create_session,
    load_session,
    validate_session_id,
)
from vnpy.ai.support import (
    QUICK_QUESTIONS,
    SupportTopic,
    answer_from_faq,
    build_support_prompt,
    default_help_text,
    match_topic,
    suggestions_for,
)
from vnpy.ai.tools.registry import ToolContext, get_registry

from ...core.paths import get_user_support_path
from . import ai_service


SESSION_KIND_SUPPORT: str = "support"

MODEL_CONFIG_SUGGESTION: dict[str, str] = {
    "label": "配置 AI 模型",
    "path": "/ai",
}


def get_status(user_id: str) -> dict[str, Any]:
    """
    Return the status and the quick questions of the customer support.
    """
    config: AiConfig = ai_service.get_config(user_id)

    return {
        "available": True,
        "configured": config.configured,
        "model": config.model if config.configured else "",
        "message": (
            ""
            if config.configured
            else "尚未配置模型服务，当前使用内置常见问题解答；配置模型后可进行 AI 对话"
        ),
        "quick_questions": [dict(item) for item in QUICK_QUESTIONS],
    }


def _load_or_create_session(
    user_id: str,
    session_id: str,
    title: str,
    model: str
) -> SessionArchive:
    """
    Load the support session of the user or create a new one.
    """
    base_path = get_user_support_path(user_id)

    if session_id:
        validate_session_id(session_id)
        meta_path = base_path.joinpath(session_id, "meta.json")

        if not meta_path.exists():
            raise KeyError("找不到该会话")

        return load_session(base_path, session_id)

    archive: SessionArchive = create_session(
        base_path,
        user_id,
        title=title,
        client="support",
        model=model,
    )
    meta: dict[str, Any] = archive.load_meta()
    meta["kind"] = SESSION_KIND_SUPPORT
    archive.save_meta(meta)

    return archive


async def chat(
    user_id: str,
    message: str,
    session_id: str = "",
    page: str = "",
    context: str = ""
) -> dict[str, Any]:
    """
    Answer one question of the user, without changing any platform state.
    """
    text: str = message.strip()

    if not text:
        raise ValueError("请输入要咨询的问题")

    config: AiConfig = ai_service.get_config(user_id)
    archive: SessionArchive = _load_or_create_session(
        user_id,
        session_id,
        text[:30],
        config.model if config.configured else "",
    )

    if not archive.load_meta():
        raise KeyError("找不到该会话")

    history: list[dict[str, Any]] = [
        entry for entry in archive.load_messages()
        if entry.get("role") in {"user", "assistant"}
    ]
    user_message: dict[str, Any] = {"role": "user", "content": text}
    archive.append_message(user_message)
    history.append(user_message)

    if not config.configured:
        return _answer_from_faq(archive, text)

    client: LlmClient = LlmClient(config)
    tool_context: ToolContext = ToolContext(
        user_id=user_id,
        session_id=archive.session_id,
        client="support",
    )
    agent: Agent = Agent(
        client=client,
        registry=get_registry(),
        context=tool_context,
        allow_write=False,
        max_steps=config.max_steps,
        system_prompt=build_support_prompt(page=page, context=context),
        token_budget=config.token_budget,
    )

    result = await agent.run(history)

    answer: str = result.content
    source: str = "llm"
    warning: str = ""
    topic: SupportTopic | None = match_topic(text)

    if result.reason == "model_error":
        fallback: dict[str, Any] | None = answer_from_faq(text)
        answer = fallback["answer"] if fallback else default_help_text()
        suggestions: list[dict[str, str]] = (
            list(fallback["suggestions"])
            if fallback
            else [dict(MODEL_CONFIG_SUGGESTION)]
        )
        topic_id: str = str(fallback["id"]) if fallback else ""
        source = "faq"
        warning = result.error or "模型服务调用失败"
    else:
        suggestions = suggestions_for(text)
        topic_id = topic.id if topic is not None else ""

    archive.append_message({
        "role": "assistant",
        "content": answer,
        "reason": "faq" if source == "faq" else result.reason,
    })

    for call in result.tool_calls:
        archive.append_tool_call(call)

    meta: dict[str, Any] = archive.load_meta()
    meta["steps"] = result.steps
    meta["status"] = SESSION_STATUS_ACTIVE
    meta["last_message_at"] = time.time()
    meta["model"] = config.model
    archive.save_meta(meta)

    return {
        "session_id": archive.session_id,
        "answer": answer,
        "source": source,
        "topic_id": topic_id,
        "suggestions": suggestions,
        "tool_calls": result.tool_calls,
        "reason": result.reason,
        "steps": result.steps,
        "usage": result.usage,
        "warning": warning,
    }


def _answer_from_faq(archive: SessionArchive, text: str) -> dict[str, Any]:
    """
    Answer a question with the built-in FAQ and archive the turn.
    """
    fallback: dict[str, Any] | None = answer_from_faq(text)

    if fallback is not None:
        answer: str = str(fallback["answer"])
        suggestions: list[dict[str, str]] = list(fallback["suggestions"])
        topic_id: str = str(fallback["id"])
    else:
        answer = default_help_text()
        suggestions = [dict(MODEL_CONFIG_SUGGESTION)]
        topic_id = ""

    archive.append_message({
        "role": "assistant",
        "content": answer,
        "reason": "faq",
    })

    meta: dict[str, Any] = archive.load_meta()
    meta["steps"] = 0
    meta["status"] = SESSION_STATUS_ACTIVE
    meta["last_message_at"] = time.time()
    archive.save_meta(meta)

    return {
        "session_id": archive.session_id,
        "answer": answer,
        "source": "faq",
        "topic_id": topic_id,
        "suggestions": suggestions,
        "tool_calls": [],
        "reason": "faq",
        "steps": 0,
        "usage": {},
        "warning": "",
    }
