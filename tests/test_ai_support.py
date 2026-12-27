"""
Tests for the AI customer support: FAQ fallback, read only tools and the
web routes of the support panel.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.ai.errors import ModelError
from vnpy.ai.llm import ChatMessage, ChatResult, ToolCall
from vnpy.ai.platform import reset_platform_state, set_user_root_override
from vnpy.ai.support import (
    QUICK_QUESTIONS,
    answer_from_faq,
    build_support_prompt,
    match_topic,
)
from vnpy.ai.tools.registry import Access, ToolContext, get_registry, reset_registry
from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.web.bridge.hub import EventHub
from vnpy.web.core import paths as web_paths
from vnpy.web.core import runtime as web_runtime
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig, get_config
from vnpy.web.security.ast_guard import assert_safe
from vnpy.web.security.auth import create_token


# ---------------------------------------------------------------------------
# FAQ knowledge base
# ---------------------------------------------------------------------------


def test_quick_questions_match_their_topics() -> None:
    """
    Every quick question must resolve to its own FAQ topic.
    """
    for item in QUICK_QUESTIONS:
        topic = match_topic(item["question"])
        assert topic is not None, item["question"]
        assert topic.id == item["id"], item["question"]


def test_faq_answers_and_suggestions() -> None:
    """
    The FAQ must answer the common questions with page suggestions.
    """
    result = answer_from_faq("怎么导入数据？")
    assert result is not None
    assert result["id"] == "data_import"
    assert "数据管理" in result["answer"]
    assert any(item["path"] == "/data" for item in result["suggestions"])

    failure = answer_from_faq("回测失败了怎么排查？")
    assert failure is not None
    assert failure["id"] == "backtest_failure"
    assert any(item["path"] == "/runs" for item in failure["suggestions"])

    gateway = answer_from_faq("交易接口怎么添加和连接？")
    assert gateway is not None
    assert gateway["id"] == "gateway"
    assert "pip install" in gateway["answer"]

    assert answer_from_faq("今天天气怎么样？") is None


def test_support_prompt_contains_knowledge_and_page() -> None:
    """
    The system prompt carries the platform knowledge and the current page.
    """
    prompt: str = build_support_prompt(page="/backtest", context="区间 2024-01-01")

    assert "/backtest" in prompt
    assert "数据管理" in prompt
    assert "只读" in prompt
    assert "区间 2024-01-01" in prompt


# ---------------------------------------------------------------------------
# Read only support tools
# ---------------------------------------------------------------------------


def test_support_tools_are_registered_as_read_only() -> None:
    """
    The support tools must be visible to the read only agent loop.
    """
    reset_registry()
    registry = get_registry()

    read_names = {spec.name for spec in registry.list_specs(Access.READ)}
    write_names = {spec.name for spec in registry.list_specs(Access.WRITE)}

    assert "get_platform_overview" in read_names
    assert "list_gateway_status" in read_names
    assert "get_platform_overview" not in write_names
    assert "list_gateway_status" not in write_names


def test_platform_overview_and_gateway_status(tmp_path: Path) -> None:
    """
    The support tools must report the real state of the platform.
    """
    reset_registry()
    set_user_root_override(tmp_path)
    previous_runtime = web_runtime.peek_runtime()
    web_runtime.set_runtime(None)

    try:
        tmp_path.joinpath("lab", "default").mkdir(parents=True)
        registry = get_registry()
        context = ToolContext(user_id="alice", session_id="s1", client="support")

        overview: dict[str, Any] = asyncio.run(
            registry.invoke("get_platform_overview", {}, context)
        )
        assert overview["labs"] == ["default"]
        assert overview["strategies"]["count"] == 0
        assert overview["backtests"]["total"] == 0
        assert overview["ai_configured"] is False
        assert overview["trading_enabled"] is False

        catalog: dict[str, Any] = asyncio.run(
            registry.invoke("list_gateway_status", {}, context)
        )
        names = [row["name"] for row in catalog["gateways"]]
        assert catalog["total"] == len(catalog["gateways"])
        assert catalog["total"] >= 25
        assert "CTP" in names
        assert "HTS" in names
    finally:
        web_runtime.set_runtime(previous_runtime)
        reset_platform_state()


# ---------------------------------------------------------------------------
# Web routes
# ---------------------------------------------------------------------------


class FakeRuntime:
    """
    Minimal runtime used to isolate the paths and engines of the tests.
    """

    def __init__(self, data_root: Path) -> None:
        self.config: WebConfig = WebConfig(data_root=data_root)
        self.hub: EventHub = EventHub()
        self.backtest_service: Any = None
        self._engines: dict[str, StrategyManagerEngine] = {}

    def get_strategy_engine(self, user_id: str) -> StrategyManagerEngine:
        engine = self._engines.get(user_id)

        if engine is None:
            engine = StrategyManagerEngine(
                base_path=self.config.data_root / "users" / user_id / "strategy_manager",
                safety_validator=assert_safe,
            )
            self._engines[user_id] = engine

        return engine


class FakeLlmClient:
    """
    Model stub recording the tool declarations handed to the model.
    """

    def __init__(self, responses: list[Any]) -> None:
        self.responses: list[Any] = list(responses)
        self.calls: list[list[ChatMessage]] = []
        self.tool_names: list[list[str]] = []

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto"
    ) -> ChatResult:
        self.calls.append(list(messages))
        self.tool_names.append([
            str(tool["function"]["name"]) for tool in (tools or [])
        ])
        item = self.responses.pop(0)

        if isinstance(item, Exception):
            raise item

        return item


@pytest.fixture()
def web_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """
    Create a test client with an isolated runtime and two users.
    """
    monkeypatch.delenv("VNPY_AI_BASE_URL", raising=False)
    monkeypatch.delenv("VNPY_AI_API_KEY", raising=False)
    monkeypatch.delenv("VNPY_AI_MODEL", raising=False)
    monkeypatch.setattr(web_paths, "get_data_root", lambda: tmp_path)

    fake: FakeRuntime = FakeRuntime(tmp_path)
    previous = web_runtime.peek_runtime()
    web_runtime.set_runtime(fake)  # type: ignore[arg-type]

    app = create_app(WebConfig(data_root=tmp_path))
    client: TestClient = TestClient(app)

    secret: str = get_config().token_secret
    alice_token: str = create_token("alice", secret, role="admin")
    bob_token: str = create_token("bob", secret, role="admin")

    yield client, alice_token, bob_token, tmp_path, fake

    web_runtime.set_runtime(previous)
    reset_platform_state()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _configure_model(client: TestClient, token: str) -> None:
    response = client.put(
        "/api/ai/settings",
        headers=_auth(token),
        json={
            "base_url": "https://example.com/v1",
            "api_key": "sk-support",
            "model": "support-model",
            "timeout": 30,
            "max_steps": 4,
            "temperature": 0.1,
            "token_budget": 1000,
        },
    )
    assert response.status_code == 200


def test_support_status_and_faq_chat(web_client: Any) -> None:
    """
    Without a model service the support still answers from the built-in FAQ.
    """
    client, alice, bob, tmp_path, _ = web_client

    status_response = client.get("/api/ai/support/status", headers=_auth(alice))
    assert status_response.status_code == 200
    status_data: dict[str, Any] = status_response.json()
    assert status_data["available"] is True
    assert status_data["configured"] is False
    assert len(status_data["quick_questions"]) >= 4

    response = client.post(
        "/api/ai/support/chat",
        headers=_auth(alice),
        json={"message": "怎么导入数据？", "page": "/data"},
    )
    assert response.status_code == 200
    data: dict[str, Any] = response.json()
    assert data["source"] == "faq"
    assert data["topic_id"] == "data_import"
    assert "数据管理" in data["answer"]
    assert any(item["path"] == "/data" for item in data["suggestions"])

    session_id: str = data["session_id"]
    assert session_id

    follow_up = client.post(
        "/api/ai/support/chat",
        headers=_auth(alice),
        json={"message": "回测失败了怎么排查？", "session_id": session_id},
    )
    assert follow_up.status_code == 200
    assert follow_up.json()["session_id"] == session_id
    assert follow_up.json()["topic_id"] == "backtest_failure"

    messages_path: Path = tmp_path / "users" / "alice" / "ai_support" / session_id / "messages.jsonl"
    assert messages_path.exists()
    lines = [json.loads(line) for line in messages_path.read_text(encoding="UTF-8").splitlines() if line.strip()]
    assert len(lines) == 4

    # The session belongs to Alice only.
    cross = client.post(
        "/api/ai/support/chat",
        headers=_auth(bob),
        json={"message": "怎么导入数据？", "session_id": session_id},
    )
    assert cross.status_code == 404

    # An empty question is rejected.
    empty = client.post(
        "/api/ai/support/chat",
        headers=_auth(alice),
        json={"message": "   "},
    )
    assert empty.status_code == 400

    # An unmatched question returns the help message with the configuration link.
    unknown = client.post(
        "/api/ai/support/chat",
        headers=_auth(alice),
        json={"message": "今天天气怎么样？"},
    )
    assert unknown.status_code == 200
    assert any(item["path"] == "/ai" for item in unknown.json()["suggestions"])


def test_support_chat_uses_read_only_agent(
    web_client: Any,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    With a model service the support runs the shared agent loop with read
    only tools and archives the tool calls.
    """
    client, alice, _, tmp_path, _ = web_client
    _configure_model(client, alice)
    reset_registry()

    fake_client: FakeLlmClient = FakeLlmClient([
        ChatResult(
            content="",
            tool_calls=[ToolCall("t1", "get_platform_overview", {})],
            usage={"total_tokens": 5},
        ),
        ChatResult(
            content="你当前还没有策略，接口目录共 25 个官方接口。",
            tool_calls=[],
            usage={"total_tokens": 7},
        ),
    ])
    monkeypatch.setattr(
        "vnpy.web.ai.services.support_service.LlmClient",
        lambda config: fake_client,
    )

    response = client.post(
        "/api/ai/support/chat",
        headers=_auth(alice),
        json={"message": "交易接口怎么添加和连接？", "page": "/trading"},
    )
    assert response.status_code == 200
    data: dict[str, Any] = response.json()
    assert data["source"] == "llm"
    assert data["answer"] == "你当前还没有策略，接口目录共 25 个官方接口。"
    assert any(item["path"] == "/trading" for item in data["suggestions"])

    tool_calls = data["tool_calls"]
    assert len(tool_calls) == 1
    assert tool_calls[0]["name"] == "get_platform_overview"
    assert tool_calls[0]["ok"] is True

    declared: list[str] = fake_client.tool_names[0]
    assert "get_platform_overview" in declared
    assert "list_gateway_status" in declared
    assert "propose_strategy" not in declared
    assert "propose_strategy_update" not in declared
    assert "request_backtest" not in declared

    session_id: str = data["session_id"]
    tools_path: Path = tmp_path / "users" / "alice" / "ai_support" / session_id / "tools.jsonl"
    assert tools_path.exists()
    entries = [json.loads(line) for line in tools_path.read_text(encoding="UTF-8").splitlines() if line.strip()]
    assert entries[0]["name"] == "get_platform_overview"

    # The system prompt carries the current page.
    system_prompt: str = fake_client.calls[0][0].content
    assert "/trading" in system_prompt


def test_support_chat_falls_back_on_model_error(
    web_client: Any,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    A model failure falls back to the FAQ instead of leaving the user stuck.
    """
    client, alice, _, _, _ = web_client
    _configure_model(client, alice)

    failing_client: FakeLlmClient = FakeLlmClient([
        ModelError("network_error", "模型服务不可用"),
    ])
    monkeypatch.setattr(
        "vnpy.web.ai.services.support_service.LlmClient",
        lambda config: failing_client,
    )

    response = client.post(
        "/api/ai/support/chat",
        headers=_auth(alice),
        json={"message": "怎么导入数据？"},
    )
    assert response.status_code == 200
    data: dict[str, Any] = response.json()
    assert data["source"] == "faq"
    assert "模型服务不可用" in data["warning"]
    assert "数据管理" in data["answer"]
