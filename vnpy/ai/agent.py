"""
Agent loop of the AI assistant.

The loop drives the model with the tools of the registry. The model
requests a tool call, the loop executes it and feeds the result back, so
the model can correct itself before answering.

Two properties are enforced by the loop itself:

* the model only sees the tools it is allowed to use, so a session that
  did not enable the write proposals never even sees them;
* the loop stops after a bounded number of steps, so a confused model
  cannot burn the budget of the user.
"""

import asyncio
from typing import Any

from .errors import ModelError, ToolError
from .llm import (
    ROLE_ASSISTANT,
    ROLE_SYSTEM,
    ROLE_TOOL,
    ChatMessage,
    LlmClient,
)
from .prompts import build_system_prompt
from .tools.registry import Access, ToolContext, ToolRegistry


# The number of consecutive tool failures that stop the loop
MAX_CONSECUTIVE_FAILURES: int = 3

# The reason reported when the loop reaches its step limit
REASON_STEP_LIMIT: str = "step_limit"
REASON_COMPLETED: str = "completed"
REASON_TOOL_FAILURE: str = "tool_failure"
REASON_MODEL_ERROR: str = "model_error"
REASON_USER_CANCELLED: str = "user_cancelled"
REASON_TOKEN_BUDGET: str = "token_budget"


class AgentEvent:
    """
    A single event emitted during the agent loop.

    The events are streamed to the frontend, so that a long run shows
    its progress instead of appearing to hang.
    """

    def __init__(
        self,
        kind: str,
        payload: dict[str, Any]
    ) -> None:
        """
        Constructor.
        """
        self.kind: str = kind
        self.payload: dict[str, Any] = payload

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the event.
        """
        return {"kind": self.kind, "payload": self.payload}


class AgentResult:
    """
    The outcome of an agent loop.
    """

    def __init__(
        self,
        content: str,
        reason: str,
        steps: int,
        messages: list[ChatMessage],
        tool_calls: list[dict[str, Any]],
        usage: dict[str, Any],
        error: str = ""
    ) -> None:
        """
        Constructor.
        """
        self.content: str = content
        self.reason: str = reason
        self.steps: int = steps
        self.messages: list[ChatMessage] = messages
        self.tool_calls: list[dict[str, Any]] = tool_calls
        self.usage: dict[str, Any] = usage
        self.error: str = error

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the result.
        """
        return {
            "content": self.content,
            "reason": self.reason,
            "steps": self.steps,
            "tool_calls": self.tool_calls,
            "usage": self.usage,
            "error": self.error,
        }


class Agent:
    """
    The agent loop of the AI assistant.
    """

    def __init__(
        self,
        client: LlmClient,
        registry: ToolRegistry,
        context: ToolContext,
        allow_write: bool = False,
        max_steps: int = 12,
        system_prompt: str = "",
        token_budget: int = 0,
        on_event: Any = None
    ) -> None:
        """
        Constructor.
        """
        self.client: LlmClient = client
        self.registry: ToolRegistry = registry
        self.context: ToolContext = context
        self.allow_write: bool = allow_write
        self.max_steps: int = max_steps
        self.system_prompt: str = system_prompt or build_system_prompt()
        # Zero means no token limit, the step limit still bounds the loop
        self.token_budget: int = token_budget
        self.on_event: Any = on_event

    def build_messages(self, history: list[dict[str, Any]]) -> list[ChatMessage]:
        """
        Build the message list of a conversation.
        """
        messages: list[ChatMessage] = [
            ChatMessage(role=ROLE_SYSTEM, content=self.system_prompt)
        ]

        for item in history:
            messages.append(ChatMessage.from_dict(item))

        return messages

    def allowed_tools(self) -> list[dict[str, Any]]:
        """
        Return the declarations of the tools the model may call.
        """
        if self.allow_write:
            return self.registry.list_schemas(None)

        return self.registry.list_schemas(Access.READ)

    async def run(
        self,
        history: list[dict[str, Any]],
        on_event: Any = None
    ) -> AgentResult:
        """
        Run the agent loop until the model answers or the budget is used.

        The event callback is called for every tool call and for every
        model answer, so that the frontend can show the progress.
        """
        if on_event is None:
            on_event = self.on_event

        messages: list[ChatMessage] = self.build_messages(history)
        tools: list[dict[str, Any]] = self.allowed_tools()

        tool_calls: list[dict[str, Any]] = []
        usage: dict[str, Any] = {}
        failures: int = 0
        steps: int = 0
        content: str = ""

        while steps < self.max_steps:
            steps += 1

            try:
                result = await asyncio.to_thread(self.client.chat, messages, tools)
            except ModelError as e:
                if on_event:
                    on_event(AgentEvent("error", {"message": e.message}))

                return AgentResult(
                    content=content,
                    reason=REASON_MODEL_ERROR,
                    steps=steps,
                    messages=messages,
                    tool_calls=tool_calls,
                    usage=usage,
                    error=e.message,
                )

            usage = _merge_usage(usage, result.usage)
            content = result.content or content

            if self.token_budget and _total_tokens(usage) > self.token_budget:
                if on_event:
                    on_event(AgentEvent("error", {
                        "message": f"已达到单次会话的Token预算（{self.token_budget}）"
                    }))

                return AgentResult(
                    content=content,
                    reason=REASON_TOKEN_BUDGET,
                    steps=steps,
                    messages=messages,
                    tool_calls=tool_calls,
                    usage=usage,
                    error=f"已达到单次会话的Token预算（{self.token_budget}）",
                )

            if not result.tool_calls:
                if on_event:
                    on_event(AgentEvent("message", {"content": result.content}))

                return AgentResult(
                    content=content,
                    reason=REASON_COMPLETED,
                    steps=steps,
                    messages=messages,
                    tool_calls=tool_calls,
                    usage=usage,
                )

            messages.append(ChatMessage(
                role=ROLE_ASSISTANT,
                content=result.content,
                tool_calls=result.tool_calls,
            ))

            for call in result.tool_calls:
                outcome: dict[str, Any] = await self._invoke(call, on_event)

                tool_calls.append(outcome)

                if outcome.get("ok"):
                    failures = 0
                else:
                    failures += 1

                messages.append(ChatMessage(
                    role=ROLE_TOOL,
                    content=_format_tool_result(outcome),
                    tool_call_id=call.id,
                ))

            if failures >= MAX_CONSECUTIVE_FAILURES:
                return AgentResult(
                    content=content,
                    reason=REASON_TOOL_FAILURE,
                    steps=steps,
                    messages=messages,
                    tool_calls=tool_calls,
                    usage=usage,
                    error="连续的工具调用失败，已终止本次会话",
                )

        return AgentResult(
            content=content,
            reason=REASON_STEP_LIMIT,
            steps=steps,
            messages=messages,
            tool_calls=tool_calls,
            usage=usage,
            error=f"已达到最大执行步数（{self.max_steps}步）",
        )

    async def _invoke(self, call: Any, on_event: Any) -> dict[str, Any]:
        """
        Execute a single tool call and normalize its outcome.
        """
        if on_event:
            on_event(AgentEvent("tool_start", {
                "id": call.id,
                "name": call.name,
                "arguments": call.arguments,
            }))

        try:
            spec = self.registry.get(call.name)

            if spec.access == Access.WRITE and not self.allow_write:
                raise ToolError(
                    "forbidden",
                    f"当前会话未开启写入权限，禁止调用工具{call.name}",
                )

            result: dict[str, Any] = await self.registry.invoke(
                call.name, call.arguments, self.context
            )
            outcome: dict[str, Any] = {
                "id": call.id,
                "name": call.name,
                "arguments": call.arguments,
                "ok": True,
                "result": result,
            }
        except ToolError as e:
            outcome = {
                "id": call.id,
                "name": call.name,
                "arguments": call.arguments,
                "ok": False,
                "error": e.to_dict(),
            }

        if on_event:
            on_event(AgentEvent("tool_end", outcome))

        return outcome


def _merge_usage(
    total: dict[str, Any],
    current: dict[str, Any]
) -> dict[str, Any]:
    """
    Accumulate the token usage reported by each model response.
    """
    merged: dict[str, Any] = dict(total)

    for key, value in current.items():
        try:
            merged[key] = int(merged.get(key, 0) or 0) + int(value or 0)
        except (TypeError, ValueError):
            merged[key] = value

    return merged


def _total_tokens(usage: dict[str, Any]) -> int:
    """
    Return the total number of tokens reported by the model.
    """
    value: Any = usage.get("total_tokens", None)

    if value is None:
        value = int(usage.get("prompt_tokens", 0) or 0) + int(
            usage.get("completion_tokens", 0) or 0
        )

    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _format_tool_result(outcome: dict[str, Any]) -> str:
    """
    Format the result of a tool call for the model.
    """
    import json

    if outcome.get("ok"):
        payload: dict[str, Any] = {"ok": True, "result": outcome.get("result", {})}
    else:
        payload = {"ok": False, "error": outcome.get("error", {})}

    return json.dumps(payload, ensure_ascii=False, default=str)
