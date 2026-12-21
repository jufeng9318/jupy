"""
Model client of the AI assistant.

The client speaks the OpenAI compatible chat completion protocol, so any
service exposing that protocol can be used, including a local
deployment. The tool calling loop is driven by the agent, this module only
performs the requests and normalizes the errors.
"""

import json
from typing import Any

import requests

from .config import AiConfig
from .errors import ModelError


# The message kinds exchanged with the model
ROLE_SYSTEM: str = "system"
ROLE_USER: str = "user"
ROLE_ASSISTANT: str = "assistant"
ROLE_TOOL: str = "tool"


class ToolCall:
    """
    A tool call requested by the model.
    """

    def __init__(self, id: str, name: str, arguments: dict[str, Any]) -> None:
        """
        Constructor.
        """
        self.id: str = id
        self.name: str = name
        self.arguments: dict[str, Any] = arguments

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the tool call.
        """
        return {
            "id": self.id,
            "name": self.name,
            "arguments": self.arguments,
        }


class ChatMessage:
    """
    A single message of the conversation.
    """

    def __init__(
        self,
        role: str,
        content: str = "",
        tool_calls: list[ToolCall] | None = None,
        tool_call_id: str = ""
    ) -> None:
        """
        Constructor.
        """
        self.role: str = role
        self.content: str = content
        self.tool_calls: list[ToolCall] = tool_calls or []
        self.tool_call_id: str = tool_call_id

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the message.
        """
        data: dict[str, Any] = {
            "role": self.role,
            "content": self.content,
        }

        if self.tool_calls:
            data["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, ensure_ascii=False),
                    },
                }
                for call in self.tool_calls
            ]

        if self.tool_call_id:
            data["tool_call_id"] = self.tool_call_id

        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChatMessage":
        """
        Rebuild a message from its serializable form.
        """
        calls: list[ToolCall] = []

        for item in data.get("tool_calls", []) or []:
            function: dict = item.get("function", {}) or {}
            raw_arguments: str = str(function.get("arguments", "{}"))

            try:
                arguments: Any = json.loads(raw_arguments)
            except json.JSONDecodeError:
                arguments = {}

            if not isinstance(arguments, dict):
                arguments = {}

            calls.append(ToolCall(
                id=str(item.get("id", "")),
                name=str(function.get("name", "")),
                arguments=arguments,
            ))

        return cls(
            role=str(data.get("role", ROLE_USER)),
            content=str(data.get("content", "")),
            tool_calls=calls,
            tool_call_id=str(data.get("tool_call_id", "")),
        )


class ChatResult:
    """
    The result of a chat completion.
    """

    def __init__(
        self,
        content: str,
        tool_calls: list[ToolCall],
        raw: dict[str, Any] | None = None,
        usage: dict[str, Any] | None = None,
        finish_reason: str = ""
    ) -> None:
        """
        Constructor.
        """
        self.content: str = content
        self.tool_calls: list[ToolCall] = tool_calls
        self.raw: dict[str, Any] = raw if raw is not None else {}
        self._usage: dict[str, Any] = usage if usage is not None else {}
        self.finish_reason: str = finish_reason

    @property
    def usage(self) -> dict[str, Any]:
        """
        Return the token usage reported by the model.
        """
        if self._usage:
            return self._usage

        usage: Any = self.raw.get("usage", {})

        return usage if isinstance(usage, dict) else {}


class LlmClient:
    """
    The client of the model service.
    """

    def __init__(self, config: AiConfig, transport: Any = None) -> None:
        """
        Constructor.

        The transport is injectable, so that the tests can drive the agent
        loop without reaching a real model service.
        """
        self.config: AiConfig = config
        self.transport: Any = transport

    @property
    def endpoint(self) -> str:
        """
        Return the url of the chat completion endpoint.
        """
        base: str = self.config.base_url.rstrip("/")

        if base.endswith("/chat/completions"):
            return base

        return f"{base}/chat/completions"

    def build_request(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]],
        tool_choice: str = "auto"
    ) -> dict[str, Any]:
        """
        Build the body of a chat completion request.
        """
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [message.to_dict() for message in messages],
            "temperature": self.config.temperature,
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        return payload

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]],
        tool_choice: str = "auto"
    ) -> ChatResult:
        """
        Perform a chat completion request.
        """
        if not self.config.configured:
            raise ModelError(
                "not_configured",
                "尚未配置模型服务，请先在AI设置中填写接口地址、密钥和模型名称"
            )

        payload: dict[str, Any] = self.build_request(messages, tools, tool_choice)

        if self.transport is not None:
            raw: dict[str, Any] = self.transport(payload)
        else:
            raw = self._post(payload)

        return self.parse_response(raw)

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        """
        Perform the http request against the model service.
        """
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }

        try:
            response = requests.post(
                self.endpoint,
                headers=headers,
                json=payload,
                timeout=self.config.timeout
            )
        except requests.Timeout as e:
            raise ModelError(
                "timeout",
                f"模型服务响应超时（{self.config.timeout}秒）",
                retryable=True
            ) from e
        except requests.RequestException as e:
            raise ModelError(
                "network_error",
                f"无法连接模型服务：{e}",
                retryable=True
            ) from e

        if response.status_code == 401 or response.status_code == 403:
            raise ModelError(
                "auth_failed",
                "模型服务鉴权失败，请检查API密钥"
            )

        if response.status_code == 429:
            raise ModelError(
                "rate_limited",
                "模型服务限流，请稍后重试",
                retryable=True
            )

        if response.status_code >= 400:
            raise ModelError(
                "server_error",
                f"模型服务返回错误（HTTP {response.status_code}）",
                retryable=response.status_code >= 500
            )

        try:
            data: Any = response.json()
        except ValueError as e:
            raise ModelError(
                "invalid_response",
                "模型服务返回的内容无法解析"
            ) from e

        if not isinstance(data, dict):
            raise ModelError("invalid_response", "模型服务返回的内容格式错误")

        return data

    def parse_response(self, raw: dict[str, Any]) -> ChatResult:
        """
        Convert the response of the model into a chat result.
        """
        choices: Any = raw.get("choices", [])

        if not isinstance(choices, list) or not choices:
            raise ModelError("invalid_response", "模型服务没有返回任何结果")

        first: Any = choices[0]

        if not isinstance(first, dict):
            raise ModelError("invalid_response", "模型服务返回的内容格式错误")

        message: Any = first.get("message", {})

        if not isinstance(message, dict):
            raise ModelError("invalid_response", "模型服务返回的内容格式错误")

        content: str = str(message.get("content", "") or "")
        calls: list[ToolCall] = []

        for item in message.get("tool_calls", []) or []:
            if not isinstance(item, dict):
                continue

            function: Any = item.get("function", {})

            if not isinstance(function, dict):
                continue

            raw_arguments: str = str(function.get("arguments", "{}"))

            try:
                arguments: Any = json.loads(raw_arguments)
            except json.JSONDecodeError:
                arguments = {}

            if not isinstance(arguments, dict):
                arguments = {}

            calls.append(ToolCall(
                id=str(item.get("id", "")),
                name=str(function.get("name", "")),
                arguments=arguments,
            ))

        return ChatResult(content=content, tool_calls=calls, raw=raw)
