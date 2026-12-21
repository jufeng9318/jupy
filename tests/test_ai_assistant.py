"""
Tests for the AI assistant: tools, profiling, proposals, sessions, agent,
web routes, MCP server and the backtest log archive.
"""

import json
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Any

import polars as pl
import pytest
from pydantic import BaseModel, Field

from vnpy.ai import audit
from vnpy.ai.agent import Agent, AgentEvent
from vnpy.ai.config import AiConfig, load_ai_config, save_ai_config
from vnpy.ai.errors import ModelError, ToolError
from vnpy.ai.llm import ChatMessage, ChatResult, LlmClient, ToolCall
from vnpy.ai.mcp.server import build_server
from vnpy.ai.platform import reset_platform_state, set_user_root_override
from vnpy.ai.profiling import ProfileError, build_profile, check_contract_settings
from vnpy.ai.proposal import create_proposal, list_proposals
from vnpy.ai.session import (
    SessionArchive,
    create_session,
    delete_session,
    list_sessions,
    load_session,
    mark_interrupted_sessions,
    validate_session_id,
)
from vnpy.ai.tools.registry import (
    Access,
    Danger,
    ToolContext,
    ToolRegistry,
    get_registry,
    reset_registry,
)
from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import BacktestRecorder, run_with_recorder
from vnpy.web.bridge.hub import EventHub, Subscriber
from vnpy.web.core.config import WebConfig, get_config
from vnpy.web.core import paths as web_paths
from vnpy.web.core import runtime as web_runtime
from vnpy.web.core.app import create_app
from vnpy.web.security.ast_guard import assert_safe
from vnpy.web.security.auth import create_token
from vnpy.web.services import strategy_service
from fastapi.testclient import TestClient


SAFE_SOURCE: str = '''from vnpy.alpha import AlphaStrategy


class TestAiStrategy(AlphaStrategy):
    signal_level = 1.0

    def on_init(self) -> None:
        self.count = 0

    def on_bars(self, bars) -> None:
        pass
'''


SAFE_SOURCE_V2: str = SAFE_SOURCE.replace("1.0", "2.0")


UNSAFE_SOURCE: str = '''import os

from vnpy.alpha import AlphaStrategy


class TestAiStrategy(AlphaStrategy):
    def on_init(self) -> None:
        os.system("echo hacked")
'''


class EchoArgs(BaseModel):
    text: str = Field(description="Text to echo")
    times: int = Field(default=1, description="Repeat count")


def make_context(base_path: Path, user_id: str = "alice") -> ToolContext:
    archive: SessionArchive = create_session(base_path, user_id, title="test")
    return ToolContext(user_id=user_id, session_id=archive.session_id, client="web")


# ---------------------------------------------------------------------------
# A1 / A2: tool registry
# ---------------------------------------------------------------------------


def test_registry_schema_and_validation() -> None:
    registry: ToolRegistry = ToolRegistry()

    def echo(context: ToolContext, text: str, times: int = 1) -> dict[str, Any]:
        return {"text": text * times}

    registry.register(
        name="echo",
        description="Echo the text",
        args_model=EchoArgs,
        handler=echo,
        access=Access.READ,
        danger=Danger.NONE,
    )

    specs = registry.list_specs(Access.READ)
    assert [spec.name for spec in specs] == ["echo"]

    schema: dict[str, Any] = specs[0].parameters
    assert schema["type"] == "object"
    assert "text" in schema["properties"]
    assert schema["required"] == ["text"]
    assert "$defs" not in json.dumps(schema)

    context: ToolContext = ToolContext(user_id="alice", session_id="s1")
    result = asyncio.run(registry.invoke("echo", {"text": "ab", "times": 2}, context))
    assert result == {"text": "abab"}

    with pytest.raises(ToolError) as exc_info:
        asyncio.run(registry.invoke("echo", {"times": 2}, context))
    assert exc_info.value.code == "invalid_arguments"

    with pytest.raises(ToolError) as exc_info:
        asyncio.run(registry.invoke("missing", {}, context))
    assert exc_info.value.code == "unknown_tool"

    with pytest.raises(ToolError):
        registry.register(
            name="echo",
            description="dup",
            args_model=EchoArgs,
            handler=echo,
        )


def test_registry_access_filter_and_async_handler() -> None:
    registry: ToolRegistry = ToolRegistry()

    def write_tool(context: ToolContext) -> dict[str, Any]:
        return {}

    async def async_tool(context: ToolContext) -> dict[str, Any]:
        await asyncio.sleep(0)
        return {"ok": True}

    registry.register(
        name="write_one",
        description="write",
        args_model=BaseModel,
        handler=write_tool,
        access=Access.WRITE,
        danger=Danger.CONFIRM_REQUIRED,
    )
    registry.register(
        name="async_one",
        description="async",
        args_model=BaseModel,
        handler=async_tool,
    )

    assert [spec.name for spec in registry.list_specs(Access.READ)] == ["async_one"]
    assert len(registry.list_specs(None)) == 2

    result = asyncio.run(
        registry.invoke("async_one", {}, ToolContext(user_id="u", session_id="s"))
    )
    assert result == {"ok": True}


def test_default_registry_exposes_shared_tools() -> None:
    reset_registry()
    registry: ToolRegistry = get_registry()
    names = {spec.name for spec in registry.list_specs(None)}

    for name in (
        "list_labs",
        "profile_data",
        "list_strategies",
        "propose_strategy",
        "request_backtest",
        "get_backtest_result",
        "read_run_logs",
    ):
        assert name in names

    write_names = {spec.name for spec in registry.list_specs(Access.WRITE)}
    assert "propose_strategy" in write_names
    assert "request_backtest" in write_names
    assert "profile_data" not in write_names


# ---------------------------------------------------------------------------
# A3: data profiling
# ---------------------------------------------------------------------------


def _write_bars(lab_path: Path, folder: str, symbol: str, frame: pl.DataFrame) -> None:
    target: Path = lab_path.joinpath(folder)
    target.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(target.joinpath(f"{symbol}.parquet"))


def test_profile_daily_coverage_and_gaps(tmp_path: Path) -> None:
    lab_path: Path = tmp_path / "lab"
    dates = [
        datetime(2024, 1, 2),
        datetime(2024, 1, 3),
        datetime(2024, 1, 8),
    ]
    frame = pl.DataFrame({
        "datetime": dates,
        "open": [10.0, 11.0, 12.0],
        "high": [10.5, 11.5, 12.5],
        "low": [9.5, 10.5, 11.5],
        "close": [10.0, 0.0, 12.0],
        "volume": [100.0, 200.0, 300.0],
        "turnover": [1000.0, 2200.0, 3600.0],
    })
    _write_bars(lab_path, "daily", "000001.SZSE", frame)

    report: dict[str, Any] = build_profile(
        str(lab_path),
        ["000001.SZSE", "600000.SSE"],
        "d",
        datetime(2024, 1, 1),
        datetime(2024, 1, 31),
    )

    assert report["missing_contracts"] == ["600000.SSE"]
    assert report["total_rows"] == 3

    contract: dict[str, Any] = report["contracts"][0]
    assert contract["exists"] is True
    assert contract["count"] == 3
    assert contract["invalid_count"] == 1
    assert contract["distinct_dates"] == 3
    assert contract["gaps"]
    assert contract["gaps"][0]["approximate"] is True
    assert contract["gaps"][0]["bars"] == 2
    assert contract["stats"]["close_min"] == 10.0
    assert contract["stats"]["close_max"] == 12.0

    missing: dict[str, Any] = report["contracts"][1]
    assert missing["exists"] is False
    assert missing["count"] == 0

    assert report["avg_coverage"] > 0

    with pytest.raises(ProfileError):
        build_profile(
            str(lab_path),
            ["000001.SZSE"],
            "2m",
            datetime(2024, 1, 1),
            datetime(2024, 1, 31),
        )

    with pytest.raises(ProfileError):
        build_profile(
            str(lab_path),
            [],
            "d",
            datetime(2024, 1, 1),
            datetime(2024, 1, 31),
        )


def test_profile_minute_respects_trading_sessions(tmp_path: Path) -> None:
    lab_path: Path = tmp_path / "lab"
    times = [
        datetime(2024, 1, 2, 9, 30),
        datetime(2024, 1, 2, 9, 31),
        datetime(2024, 1, 2, 9, 35),
        datetime(2024, 1, 2, 13, 0),
    ]
    frame = pl.DataFrame({
        "datetime": times,
        "open": [10.0, 10.0, 10.0, 10.0],
        "close": [10.0, 10.0, 10.0, 10.0],
        "volume": [1.0, 1.0, 1.0, 1.0],
    })
    _write_bars(lab_path, "minute", "000001.SZSE", frame)

    report: dict[str, Any] = build_profile(
        str(lab_path),
        ["000001.SZSE"],
        "1m",
        datetime(2024, 1, 2, 9, 30),
        datetime(2024, 1, 2, 15, 0),
    )

    contract: dict[str, Any] = report["contracts"][0]
    assert contract["count"] == 4
    assert contract["gaps"]
    assert contract["gaps"][0]["bars"] == 3
    assert contract["gaps"][0]["approximate"] is False


def test_check_contract_settings(tmp_path: Path) -> None:
    lab_path: Path = tmp_path / "lab"
    from vnpy.alpha.lab import AlphaLab

    lab: AlphaLab = AlphaLab(str(lab_path))
    lab.add_contract_setting(
        "000001.SZSE",
        long_rate=0.0003,
        short_rate=0.0003,
        size=100,
        pricetick=0.01,
    )

    issues: dict[str, Any] = check_contract_settings(
        str(lab_path), ["000001.SZSE", "600000.SSE"]
    )
    assert "600000.SSE" in issues["missing"]
    assert "000001.SZSE" not in issues["missing"]
    assert issues["incomplete"] == []


# ---------------------------------------------------------------------------
# A5: proposal gate, audit and session archive
# ---------------------------------------------------------------------------


def test_session_archive_and_id_validation(tmp_path: Path) -> None:
    base: Path = tmp_path / "ai_sessions"
    archive: SessionArchive = create_session(base, "alice", title="first", client="web")

    assert validate_session_id(archive.session_id) == archive.session_id
    assert archive.load_meta()["status"] == "active"

    archive.append_message({"role": "user", "content": "hello"})
    archive.append_tool_call({"tool": "list_labs", "arguments": {}})
    assert len(archive.load_messages()) == 1
    assert len(archive.load_tool_calls()) == 1

    sessions: list[dict[str, Any]] = list_sessions(base)
    assert sessions[0]["session_id"] == archive.session_id

    archive2: SessionArchive = create_session(base, "alice", title="second")
    mark_interrupted_sessions(base)
    assert load_session(base, archive2.session_id).load_meta()["status"] == "interrupted"

    delete_session(base, archive2.session_id)
    assert len(list_sessions(base)) == 1

    for bad in ("../x", "a/b", "a.b", "", "a b"):
        with pytest.raises(ValueError):
            validate_session_id(bad)


def test_proposal_gate_and_audit(tmp_path: Path) -> None:
    base: Path = tmp_path / "ai_sessions"
    archive: SessionArchive = create_session(base, "alice", title="proposal")
    proposals_path: Path = archive.proposals_path

    proposal: dict[str, Any] = create_proposal(
        proposals_path,
        archive.session_id,
        kind="create_strategy",
        target_name="ai_demo",
        source=SAFE_SOURCE,
    )
    assert proposal["status"] == "pending"
    assert proposal["source_hash"] == proposal["source_hash"]
    assert archive.proposals_path.joinpath(proposal["proposal_id"], "source.py").exists()

    loaded = list_proposals(proposals_path)
    assert len(loaded) == 1
    assert loaded[0]["proposal_id"] == proposal["proposal_id"]

    audit.record_generated_code(
        base,
        "alice",
        archive.session_id,
        SAFE_SOURCE,
        [],
        proposal_id=proposal["proposal_id"],
        target_name="ai_demo",
    )
    entries: list[dict[str, Any]] = audit.load_audit(base)
    assert entries[-1]["action"] == "generate"
    assert entries[-1]["user_id"] == "alice"

    hashes: dict[str, Any] = archive.load_code_hashes()
    assert hashes["hashes"]
    assert hashes["hashes"][0]["kind"] == "generate"

    audit.record_rejection(
        base,
        "alice",
        archive.session_id,
        SAFE_SOURCE,
        proposal["proposal_id"],
        "ai_demo",
        "不需要",
    )
    entries = audit.load_audit(base, session_id=archive.session_id)
    assert entries[-1]["action"] == "reject"


def test_proposal_rejects_unsafe_source_through_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web_paths, "get_data_root", lambda: tmp_path)
    base: Path = web_paths.get_user_ai_path("alice")
    context: ToolContext = make_context(base)

    registry: ToolRegistry = get_registry()
    with pytest.raises(ToolError) as exc_info:
        asyncio.run(
            registry.invoke(
                "propose_strategy",
                {"name": "unsafe_demo", "source": UNSAFE_SOURCE},
                context,
            )
        )
    assert exc_info.value.code == "safety_violation"

    assert list_proposals(base.joinpath(context.session_id, "proposals")) == []

    result: dict[str, Any] = asyncio.run(
        registry.invoke(
            "propose_strategy",
            {"name": "safe_demo", "source": SAFE_SOURCE},
            context,
        )
    )
    assert result["proposal"]["status"] == "pending"
    assert result["proposal"]["kind"] == "create_strategy"

    entries: list[dict[str, Any]] = audit.load_audit(base)
    assert entries[-1]["action"] == "generate"


# ---------------------------------------------------------------------------
# A6: backtest log archive
# ---------------------------------------------------------------------------


def test_recorder_archives_logs(tmp_path: Path) -> None:
    recorder: BacktestRecorder = BacktestRecorder(tmp_path / "runs")
    meta: dict[str, Any] = {
        "strategy_name": "demo",
        "strategy_class": "DemoStrategy",
        "lab_name": "default",
        "vt_symbols": ["000001.SZSE"],
        "interval": "d",
        "start": "2024-01-01",
        "end": "2024-01-31",
    }
    logs: list[str] = ["初始化策略", "开始回测", "回测完成"]

    def task() -> tuple[dict[str, Any], Any, list[Any], list[Any]]:
        return {"total_return": 1.5}, None, [], []

    saved: dict[str, Any] = run_with_recorder(
        recorder,
        meta,
        task,
        logs_provider=lambda: list(logs),
    )
    run_id: str = str(saved["run_id"])

    run_dir: Path = recorder.get_run_dir(run_id)
    logs_path: Path = run_dir.joinpath("logs.txt")
    assert logs_path.exists()
    assert logs_path.read_text(encoding="UTF-8").splitlines() == logs

    saved_meta: dict[str, Any] = recorder.load_run(run_id) or {}
    assert saved_meta["log_count"] == 3
    assert saved_meta["status"] == "success"


# ---------------------------------------------------------------------------
# B1 / B2: config, llm client and agent loop
# ---------------------------------------------------------------------------


def test_config_roundtrip_and_env_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VNPY_AI_BASE_URL", raising=False)
    monkeypatch.delenv("VNPY_AI_API_KEY", raising=False)
    monkeypatch.delenv("VNPY_AI_MODEL", raising=False)

    config: AiConfig = load_ai_config(tmp_path)
    assert config.configured is False
    safe: dict[str, Any] = config.safe_dict()
    assert "api_key" not in safe
    assert safe["api_key_set"] is False

    config.api_key = "sk-secret"
    save_ai_config(tmp_path, config)
    loaded: AiConfig = load_ai_config(tmp_path)
    assert loaded.api_key == "sk-secret"
    assert loaded.configured is True

    monkeypatch.setenv("VNPY_AI_MODEL", "env-model")
    overridden: AiConfig = load_ai_config(tmp_path)
    assert overridden.model == "env-model"

    setting_path: Path = tmp_path / "ai_setting.json"
    payload: dict[str, Any] = json.loads(setting_path.read_text(encoding="UTF-8"))
    assert payload["api_key"] == "sk-secret"


def test_llm_client_parse_and_errors() -> None:
    config: AiConfig = AiConfig(
        base_url="https://example.com/v1",
        api_key="sk-test",
        model="demo",
    )
    client: LlmClient = LlmClient(config)
    assert client.endpoint == "https://example.com/v1/chat/completions"

    response: dict[str, Any] = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "hello",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "list_labs",
                                "arguments": "{}",
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }
    result: ChatResult = client.parse_response(response)
    assert result.content == "hello"
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].name == "list_labs"
    assert result.usage["total_tokens"] == 15

    with pytest.raises(ModelError):
        client.parse_response({"error": {"message": "bad key"}})


class FakeLlmClient:
    def __init__(self, responses: list[Any]) -> None:
        self.responses: list[Any] = list(responses)
        self.calls: list[list[ChatMessage]] = []

    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto"
    ) -> ChatResult:
        self.calls.append(list(messages))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _build_agent_registry() -> ToolRegistry:
    registry: ToolRegistry = ToolRegistry()

    def echo(context: ToolContext, text: str, times: int = 1) -> dict[str, Any]:
        return {"text": text * times}

    def fail(context: ToolContext, text: str) -> dict[str, Any]:
        raise ToolError("failed", f"失败：{text}")

    def write(context: ToolContext) -> dict[str, Any]:
        return {"written": True}

    registry.register(
        name="echo",
        description="echo",
        args_model=EchoArgs,
        handler=echo,
    )
    registry.register(
        name="fail",
        description="fail",
        args_model=EchoArgs,
        handler=fail,
    )
    registry.register(
        name="write_tool",
        description="write",
        args_model=BaseModel,
        handler=write,
        access=Access.WRITE,
        danger=Danger.CONFIRM_REQUIRED,
    )
    return registry


def test_agent_runs_tools_read_only_by_default() -> None:
    registry: ToolRegistry = _build_agent_registry()
    client: FakeLlmClient = FakeLlmClient([
        ChatResult(
            content="",
            tool_calls=[ToolCall("c1", "echo", {"text": "ha", "times": 2})],
            usage={"total_tokens": 10},
        ),
        ChatResult(content="完成", tool_calls=[], usage={"total_tokens": 5}),
    ])

    events: list[AgentEvent] = []
    agent: Agent = Agent(
        client,  # type: ignore[arg-type]
        registry,
        ToolContext(user_id="alice", session_id="s1"),
        allow_write=False,
        on_event=events.append,
    )
    result = asyncio.run(agent.run([{"role": "user", "content": "hi"}]))

    assert result.reason == "completed"
    assert result.content == "完成"
    assert result.tool_calls[0]["ok"] is True
    assert result.tool_calls[0]["result"] == {"text": "haha"}
    assert [event.kind for event in events] == ["tool_start", "tool_end", "message"]
    assert result.usage["total_tokens"] == 15

    exposed = client.calls[0]
    assert exposed[-1].role == "user"

    # The write tool must not be exposed to the model in read only mode.
    schema_names = [
        item.name for item in agent.registry.list_specs(Access.READ)
    ]
    assert "write_tool" not in schema_names

    # The write tool is still guarded when the model calls it by name.
    client2: FakeLlmClient = FakeLlmClient([
        ChatResult(
            content="",
            tool_calls=[ToolCall("c2", "write_tool", {})],
            usage={"total_tokens": 1},
        ),
        ChatResult(content="denied", tool_calls=[], usage={"total_tokens": 1}),
    ])
    agent2: Agent = Agent(
        client2,  # type: ignore[arg-type]
        registry,
        ToolContext(user_id="alice", session_id="s1"),
    )
    result2 = asyncio.run(agent2.run([{"role": "user", "content": "write"}]))
    assert result2.tool_calls[0]["ok"] is False
    assert result2.tool_calls[0]["error"]["code"] == "forbidden"


def test_agent_step_limit_failure_limit_and_budget() -> None:
    registry: ToolRegistry = _build_agent_registry()

    # Step limit: the model keeps calling tools.
    responses = [
        ChatResult(
            content="",
            tool_calls=[ToolCall(f"c{i}", "echo", {"text": "x"})],
            usage={"total_tokens": 1},
        )
        for i in range(4)
    ]
    agent: Agent = Agent(
        FakeLlmClient(responses),  # type: ignore[arg-type]
        registry,
        ToolContext(user_id="alice", session_id="s1"),
        max_steps=2,
    )
    result = asyncio.run(agent.run([{"role": "user", "content": "loop"}]))
    assert result.reason == "step_limit"
    assert result.steps == 2

    # Consecutive failures stop the loop.
    failing = [
        ChatResult(
            content="",
            tool_calls=[ToolCall(f"f{i}", "fail", {"text": "x"})],
            usage={"total_tokens": 1},
        )
        for i in range(5)
    ]
    agent_fail: Agent = Agent(
        FakeLlmClient(failing),  # type: ignore[arg-type]
        registry,
        ToolContext(user_id="alice", session_id="s1"),
    )
    result_fail = asyncio.run(agent_fail.run([{"role": "user", "content": "fail"}]))
    assert result_fail.reason == "tool_failure"

    # Token budget stops the loop even below the step limit.
    budget_client: FakeLlmClient = FakeLlmClient([
        ChatResult(
            content="",
            tool_calls=[ToolCall("b1", "echo", {"text": "x"})],
            usage={"total_tokens": 100},
        )
    ])
    agent_budget: Agent = Agent(
        budget_client,  # type: ignore[arg-type]
        registry,
        ToolContext(user_id="alice", session_id="s1"),
        token_budget=50,
    )
    result_budget = asyncio.run(agent_budget.run([{"role": "user", "content": "budget"}]))
    assert result_budget.reason == "token_budget"

    # Model errors are normalized into the result.
    error_client: FakeLlmClient = FakeLlmClient([ModelError("network", "连接失败")])
    agent_error: Agent = Agent(
        error_client,  # type: ignore[arg-type]
        registry,
        ToolContext(user_id="alice", session_id="s1"),
    )
    result_error = asyncio.run(agent_error.run([{"role": "user", "content": "err"}]))
    assert result_error.reason == "model_error"
    assert result_error.error is not None


# ---------------------------------------------------------------------------
# B4: web routes
# ---------------------------------------------------------------------------


class FakeRuntime:
    def __init__(self, data_root: Path, engines: dict[str, StrategyManagerEngine]) -> None:
        self.config: WebConfig = WebConfig(data_root=data_root)
        self.hub: EventHub = EventHub()
        self.backtest_service: Any = None
        self._engines: dict[str, StrategyManagerEngine] = engines

    def get_strategy_engine(self, user_id: str) -> StrategyManagerEngine:
        engine = self._engines.get(user_id)
        if engine is None:
            engine = StrategyManagerEngine(
                base_path=self.config.data_root / "users" / user_id / "strategy_manager",
                safety_validator=assert_safe,
            )
            self._engines[user_id] = engine
        return engine


@pytest.fixture()
def web_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("VNPY_AI_BASE_URL", raising=False)
    monkeypatch.delenv("VNPY_AI_API_KEY", raising=False)
    monkeypatch.delenv("VNPY_AI_MODEL", raising=False)
    monkeypatch.setattr(web_paths, "get_data_root", lambda: tmp_path)

    engines: dict[str, StrategyManagerEngine] = {}
    fake: FakeRuntime = FakeRuntime(tmp_path, engines)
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


def test_ai_routes_status_and_settings(web_client: Any) -> None:
    client, alice, bob, tmp_path, _ = web_client

    response = client.get("/api/ai/status", headers=_auth(alice))
    assert response.status_code == 200
    data = response.json()
    assert data["available"] is False
    assert data["config"]["api_key_set"] is False
    assert isinstance(data["tools"], list)
    assert any(tool["name"] == "profile_data" for tool in data["tools"])

    response = client.put(
        "/api/ai/settings",
        headers=_auth(alice),
        json={
            "base_url": "https://example.com/v1",
            "api_key": "sk-alice",
            "model": "demo-model",
            "timeout": 30,
            "max_steps": 4,
            "temperature": 0.1,
            "token_budget": 1000,
        },
    )
    assert response.status_code == 200
    saved = response.json()
    assert saved["configured"] is True
    assert saved["api_key_set"] is True
    assert "api_key" not in saved
    assert saved["model"] == "demo-model"

    # The secret stays on disk and never leaks back to another user.
    setting_file: Path = tmp_path / "users" / "alice" / "ai_setting.json"
    assert setting_file.exists()
    assert json.loads(setting_file.read_text(encoding="UTF-8"))["api_key"] == "sk-alice"

    bob_settings = client.get("/api/ai/settings", headers=_auth(bob)).json()
    assert bob_settings["configured"] is False

    response = client.get("/api/ai/tools", headers=_auth(alice))
    assert response.status_code == 200
    assert any(tool["name"] == "request_backtest" for tool in response.json())


def test_ai_routes_sessions_chat_and_isolation(
    web_client: Any,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    client, alice, bob, _, fake = web_client

    client.put(
        "/api/ai/settings",
        headers=_auth(alice),
        json={
            "base_url": "https://example.com/v1",
            "api_key": "sk-alice",
            "model": "demo-model",
            "timeout": 30,
            "max_steps": 4,
            "temperature": 0.1,
            "token_budget": 1000,
        },
    )

    created = client.post(
        "/api/ai/sessions",
        headers=_auth(alice),
        json={"title": "测试会话", "allow_write": False},
    )
    assert created.status_code == 200
    session_id: str = created.json()["session_id"]

    sessions = client.get("/api/ai/sessions", headers=_auth(alice)).json()
    assert any(item["session_id"] == session_id for item in sessions)

    # Bob can neither read nor delete the session of Alice.
    assert client.get(f"/api/ai/sessions/{session_id}", headers=_auth(bob)).status_code == 404
    assert client.delete(f"/api/ai/sessions/{session_id}", headers=_auth(bob)).status_code == 404
    traversal = client.get("/api/ai/sessions/..%2Fevil", headers=_auth(alice))
    assert traversal.status_code in (400, 404) or "application/json" not in traversal.headers.get("content-type", "")

    # Chat goes through the shared agent and broadcasts targeted events.
    subscriber: Subscriber = Subscriber(user_id="alice")
    fake.hub.subscribers["test"] = subscriber

    def fake_client_factory(config: AiConfig) -> FakeLlmClient:
        return FakeLlmClient([
            ChatResult(content="你好，我是AI助手", tool_calls=[], usage={"total_tokens": 3}),
        ])

    monkeypatch.setattr(
        "vnpy.web.ai.services.ai_service.LlmClient",
        fake_client_factory,
    )

    response = client.post(
        f"/api/ai/sessions/{session_id}/chat",
        headers=_auth(alice),
        json={"message": "你好", "allow_write": False, "context": "回测记录 r1"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["content"] == "你好，我是AI助手"
    assert payload["reason"] == "completed"

    detail = client.get(f"/api/ai/sessions/{session_id}", headers=_auth(alice)).json()
    roles = [message["role"] for message in detail["messages"]]
    assert roles == ["user", "assistant"]
    assert detail["messages"][0]["content"] == "你好"

    # Targeted broadcast reached only the subscriber of Alice.
    bob_subscriber: Subscriber = Subscriber(user_id="bob")
    fake.hub.subscribers["bob"] = bob_subscriber
    fake.hub.broadcast_to_user("alice", {"type": "ai", "key": session_id})
    assert not subscriber.queue.empty()
    assert bob_subscriber.queue.empty()
    assert subscriber.queue.get_nowait()["type"] == "ai"

    # Unconfigured user gets 503 on chat.
    bob_session = client.post(
        "/api/ai/sessions", headers=_auth(bob), json={"title": "bob"}
    ).json()["session_id"]
    response = client.post(
        f"/api/ai/sessions/{bob_session}/chat",
        headers=_auth(bob),
        json={"message": "hi"},
    )
    assert response.status_code == 503


def test_ai_routes_proposal_approval_and_audit(
    web_client: Any,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    client, alice, bob, _, fake = web_client

    session_id: str = client.post(
        "/api/ai/sessions",
        headers=_auth(alice),
        json={"title": "提案", "allow_write": True},
    ).json()["session_id"]

    # Create the proposal through the same tool layer used by the AI.
    context: ToolContext = ToolContext(user_id="alice", session_id=session_id, client="web")

    result = asyncio.run(
        get_registry().invoke(
            "propose_strategy",
            {"name": "ai_demo", "source": SAFE_SOURCE},
            context,
        )
    )
    proposal_id: str = result["proposal"]["proposal_id"]

    proposals = client.get(
        f"/api/ai/sessions/{session_id}/proposals", headers=_auth(alice)
    )
    assert proposals.status_code == 200
    assert proposals.json()[0]["proposal_id"] == proposal_id

    # Bob cannot see or approve the proposal.
    assert client.post(
        f"/api/ai/sessions/{session_id}/proposals/{proposal_id}/approve",
        headers=_auth(bob),
        json={},
    ).status_code == 404

    # Approve writes the strategy and records the audit trail.
    response = client.post(
        f"/api/ai/sessions/{session_id}/proposals/{proposal_id}/approve",
        headers=_auth(alice),
        json={},
    )
    assert response.status_code == 200
    assert response.json()["proposal"]["status"] == "approved"

    engine = fake.get_strategy_engine("alice")
    assert "ai_demo" in engine.get_strategy_names()

    audit_entries = client.get("/api/ai/audit", headers=_auth(alice)).json()
    assert audit_entries[-1]["action"] == "approve"
    assert audit_entries[-1]["target_name"] == "ai_demo"

    # A second approval is rejected because the proposal is no longer pending.
    response = client.post(
        f"/api/ai/sessions/{session_id}/proposals/{proposal_id}/approve",
        headers=_auth(alice),
        json={},
    )
    assert response.status_code == 400

    # Reject flow removes the staged source.
    result2 = asyncio.run(
        get_registry().invoke(
            "propose_strategy_update",
            {"name": "ai_demo", "source": SAFE_SOURCE_V2},
            context,
        )
    )
    proposal2_id: str = result2["proposal"]["proposal_id"]
    response = client.post(
        f"/api/ai/sessions/{session_id}/proposals/{proposal2_id}/reject",
        headers=_auth(alice),
        json={"reason": "不修改"},
    )
    assert response.status_code == 200
    assert response.json()["proposal"]["status"] == "rejected"
    staged: Path = (
        web_paths.get_user_ai_path("alice")
        / session_id
        / "proposals"
        / proposal2_id
        / "source.py"
    )
    assert not staged.exists()


def test_backtest_logs_route(web_client: Any) -> None:
    client, alice, _, _, fake = web_client
    engine = fake.get_strategy_engine("alice")
    recorder: BacktestRecorder = engine.recorder

    def task() -> tuple[dict[str, Any], Any, list[Any], list[Any]]:
        return {"total_return": 0.0}, None, [], []

    saved: dict[str, Any] = run_with_recorder(
        recorder,
        {
            "strategy_name": "demo",
            "strategy_class": "DemoStrategy",
            "lab_name": "default",
            "vt_symbols": ["000001.SZSE"],
            "interval": "d",
            "start": "2024-01-01",
            "end": "2024-01-31",
        },
        task,
        logs_provider=lambda: ["第一行", "第二行"],
    )
    run_id: str = str(saved["run_id"])

    response = client.get(f"/api/backtests/runs/{run_id}/logs", headers=_auth(alice))
    assert response.status_code == 200
    payload = response.json()
    assert payload["exists"] is True
    assert payload["lines"] == ["第一行", "第二行"]

    response = client.get(
        f"/api/backtests/runs/{run_id}/logs",
        headers=_auth(alice),
        params={"tail": 1},
    )
    assert response.json()["lines"] == ["第二行"]

    response = client.get("/api/backtests/runs/missing/logs", headers=_auth(alice))
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# C2: MCP server
# ---------------------------------------------------------------------------


def test_mcp_server_reuses_registry_and_guards_writes(tmp_path: Path) -> None:
    reset_platform_state()
    server = build_server("alice", allow_write=False, user_root=tmp_path / "user")

    tool_names = [tool.name for tool in server.list_tools()]
    assert "list_labs" in tool_names
    assert "profile_data" in tool_names
    assert "propose_strategy" not in tool_names

    read_result = asyncio.run(server.call_tool("list_labs", {}))
    payload = json.loads(read_result[0].text)
    assert "error" not in payload

    forbidden = asyncio.run(
        server.call_tool("propose_strategy", {"name": "mcp_demo", "source": SAFE_SOURCE})
    )
    error_payload = json.loads(forbidden[0].text)
    assert error_payload["error"]["code"] == "forbidden"

    # Invalid arguments return the same structured error as the web layer.
    invalid = asyncio.run(server.call_tool("profile_data", {"vt_symbols": []}))
    invalid_payload = json.loads(invalid[0].text)
    assert invalid_payload["error"]["code"] == "invalid_arguments"

    archive: SessionArchive = server.archive
    assert len(archive.load_tool_calls()) == 3
    assert archive.load_meta()["client"] == "mcp"

    reset_platform_state()


def test_mcp_server_write_mode_only_creates_proposals(tmp_path: Path) -> None:
    reset_platform_state()
    server = build_server("alice", allow_write=True, user_root=tmp_path / "user")

    tool_names = [tool.name for tool in server.list_tools()]
    assert "propose_strategy" in tool_names
    assert "request_backtest" in tool_names

    result = asyncio.run(
        server.call_tool("propose_strategy", {"name": "mcp_demo", "source": SAFE_SOURCE})
    )
    payload = json.loads(result[0].text)
    assert payload["result"]["proposal"]["status"] == "pending"

    # No strategy file is written before the approval in the web panel.
    strategies_dir: Path = tmp_path / "user" / "strategy_manager" / "strategies"
    assert not strategies_dir.joinpath("mcp_demo.py").exists()

    backtest_result = asyncio.run(
        server.call_tool(
            "request_backtest",
            {"name": "mcp_demo", "vt_symbols": ["000001.SZSE"]},
        )
    )
    backtest_payload = json.loads(backtest_result[0].text)
    assert backtest_payload["error"]["code"] == "unavailable"

    with pytest.raises(ValueError):
        build_server("", user_root=tmp_path / "user")

    reset_platform_state()


def test_standalone_strategy_engine_uses_pinned_root(tmp_path: Path) -> None:
    reset_platform_state()
    set_user_root_override(tmp_path / "root")

    from vnpy.ai.platform import get_strategy_engine

    engine: StrategyManagerEngine = get_strategy_engine("alice")
    strategy_service.create_strategy(engine, "demo", SAFE_SOURCE)
    assert (tmp_path / "root" / "strategy_manager" / "strategies" / "demo.py").exists()

    reset_platform_state()
