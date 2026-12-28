"""
Tests of the live strategy runner on the paper gateway.
"""

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.web.core import paths as web_paths
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime
from vnpy.web.services.strategy_run_service import (
    INTERRUPTED_MESSAGE,
    recover_interrupted_runs,
)


BUY_ONCE_SOURCE: str = '''"""
Buy once live strategy for tests.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class BuyOnceStrategy(AlphaStrategy):
    """Buy once strategy"""

    volume: int = 100

    def on_init(self) -> None:
        """Strategy initialization callback"""
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        self.write_log("策略成交：" + trade.vt_symbol)

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        for vt_symbol, bar in bars.items():
            if self.get_pos(vt_symbol) == 0:
                self.buy(vt_symbol, bar.close_price * 1.1, self.volume)
'''

REPEAT_BUY_SOURCE: str = '''"""
Repeating buy live strategy for tests.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class RepeatBuyStrategy(AlphaStrategy):
    """Repeating buy strategy"""

    volume: int = 100

    def on_init(self) -> None:
        """Strategy initialization callback"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        for vt_symbol, bar in bars.items():
            self.buy(vt_symbol, bar.close_price * 1.1, self.volume)
'''

CRASH_SOURCE: str = '''"""
Crashing live strategy for tests.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class CrashStrategy(AlphaStrategy):
    """Crashing strategy"""

    def on_init(self) -> None:
        """Strategy initialization callback"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        raise RuntimeError("boom")
'''


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """
    Create a test client with an isolated data root.
    """
    monkeypatch.setattr(
        "vnpy.web.services.trading_service.save_saved_setting",
        lambda gateway_name, setting: None
    )
    monkeypatch.setattr(
        "vnpy.web.services.gateway_catalog.load_saved_setting",
        lambda gateway_name: {}
    )

    config: WebConfig = WebConfig(
        data_root=tmp_path,
        token_secret="strategy-run-secret",
        trading_enabled=False
    )

    runtime: Runtime = Runtime(config)
    set_runtime(runtime)

    app = create_app(config)
    app.state.runtime = runtime

    with TestClient(app) as test_client:
        yield test_client

    runtime.close()
    set_runtime(None)


def register_and_login(
    client: TestClient,
    username: str,
    password: str = "run-password"
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Register a user and return the auth headers and profile.
    """
    response = client.post("/api/auth/register", json={
        "username": username,
        "password": password
    })
    assert response.status_code == 200, response.text
    profile: dict[str, Any] = response.json()

    response = client.post("/api/auth/login", json={
        "username": username,
        "password": password
    })
    assert response.status_code == 200, response.text

    return {
        "Authorization": f"Bearer {response.json()['token']}"
    }, profile


def connect_paper(
    client: TestClient,
    headers: dict[str, str],
    setting: dict[str, Any] | None = None
) -> None:
    """
    Connect the paper gateway through the web API.
    """
    response = client.post("/api/trading/connect", json={
        "gateway_name": "PAPER",
        "setting": setting or {"初始资金": 100000.0, "手续费率": 0.001}
    }, headers=headers)
    assert response.status_code == 200, response.text


def create_strategy(
    client: TestClient,
    headers: dict[str, str],
    name: str,
    source: str
) -> None:
    """
    Register a strategy through the web API.
    """
    response = client.post("/api/strategies", json={
        "name": name,
        "source": source
    }, headers=headers)
    assert response.status_code == 200, response.text


def create_run(
    client: TestClient,
    headers: dict[str, str],
    **overrides: Any
) -> dict[str, Any]:
    """
    Create a live strategy run through the web API.
    """
    payload: dict[str, Any] = {
        "strategy_name": "buy_once",
        "vt_symbols": ["600000.SSE"],
        "interval": "1m",
        "setting": {"volume": 100},
        "risk": {},
    }
    payload.update(overrides)

    response = client.post("/api/strategy-runs", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def push_tick(
    client: TestClient,
    headers: dict[str, str],
    dt: str,
    price: float,
    symbol: str = "600000",
    exchange: str = "SSE"
) -> None:
    """
    Publish a simulated paper tick with a deterministic timestamp.
    """
    response = client.post("/api/trading/paper/tick", json={
        "symbol": symbol,
        "exchange": exchange,
        "price": price,
        "datetime": dt,
    }, headers=headers)
    assert response.status_code == 200, response.text


def get_run(
    client: TestClient,
    headers: dict[str, str],
    run_id: str
) -> dict[str, Any]:
    """
    Return the detail snapshot of a run.
    """
    response = client.get(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def wait_run(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    predicate: Callable[[dict[str, Any]], bool],
    timeout: float = 3.0
) -> dict[str, Any]:
    """
    Wait until the run snapshot satisfies a predicate.
    """
    deadline: float = time.monotonic() + timeout
    snapshot: dict[str, Any] = get_run(client, headers, run_id)

    while time.monotonic() < deadline:
        if predicate(snapshot):
            return snapshot

        time.sleep(0.02)
        snapshot = get_run(client, headers, run_id)

    assert predicate(snapshot), snapshot
    return snapshot


def test_strategy_run_lifecycle_attribution_and_reconciliation(
    client: TestClient,
    tmp_path: Path
) -> None:
    """
    A strategy run aggregates ticks, attributes trades and can be controlled.
    """
    headers, profile = register_and_login(client, "run_lifecycle")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)

    run: dict[str, Any] = create_run(client, headers)
    run_id: str = run["run_id"]
    assert run["status"] == "created"
    assert run["risk"] == {
        "max_order_volume": 0.0,
        "max_position": 0.0,
        "max_daily_loss": 0.0,
        "max_orders_per_minute": 0,
    }

    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 400
    assert "模拟盘尚未连接" in response.json()["detail"]

    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"

    push_tick(client, headers, "2026-01-05T09:01:00", 9.8)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)

    detail: dict[str, Any] = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["trade_count"] == 1 and item["bars_processed"] == 1,
    )
    assert detail["positions"] == [{
        "vt_symbol": "600000.SSE",
        "volume": 100.0,
        "direction": "多",
        "avg_price": 10.0,
        "last_price": 10.0,
        "unrealized_pnl": 0.0,
        "realized_pnl": 0.0,
    }]
    assert detail["order_count"] == 1
    assert detail["fees"] == 1.0
    assert detail["total_pnl"] == -1.0
    assert detail["daily_pnl"] == -1.0

    response = client.get(
        f"/api/strategy-runs/{run_id}/reconciliation",
        headers=headers
    )
    assert response.status_code == 200, response.text
    reconciliation: dict[str, Any] = response.json()
    assert reconciliation["consistent"] is True
    assert reconciliation["anomalies"] == []
    assert reconciliation["matches"] == [{
        "vt_symbol": "600000.SSE",
        "strategy_volume": 100.0,
        "paper_volume": 100.0,
        "diff": 0.0,
    }]

    push_tick(client, headers, "2026-01-05T09:03:00", 11.0)
    detail = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["bars_processed"] == 2,
    )
    assert detail["positions"][0]["last_price"] == 11.0
    assert detail["unrealized_pnl"] == 100.0
    assert detail["total_pnl"] == 99.0
    assert detail["daily_pnl"] == 99.0

    response = client.post(f"/api/strategy-runs/{run_id}/pause", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paused"

    push_tick(client, headers, "2026-01-05T09:04:00", 12.0)
    detail = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["positions"][0]["last_price"] == 12.0,
    )
    assert detail["bars_processed"] == 2
    assert detail["unrealized_pnl"] == 200.0
    assert detail["total_pnl"] == 199.0
    assert any(
        alert["message"] == "策略已暂停" for alert in detail["alerts"]
    )

    response = client.post(f"/api/strategy-runs/{run_id}/resume", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"

    push_tick(client, headers, "2026-01-05T09:05:00", 12.5)
    push_tick(client, headers, "2026-01-05T09:06:00", 12.6)
    detail = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["bars_processed"] == 3,
    )
    assert detail["order_count"] == 1
    assert detail["trade_count"] == 1

    response = client.post(f"/api/strategy-runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "stopped"
    assert response.json()["active_order_count"] == 0

    push_tick(client, headers, "2026-01-05T09:07:00", 13.0)
    push_tick(client, headers, "2026-01-05T09:08:00", 13.1)
    time.sleep(0.15)

    detail = get_run(client, headers, run_id)
    assert detail["status"] == "stopped"
    assert detail["bars_processed"] == 3
    assert detail["order_count"] == 1
    assert detail["positions"][0]["last_price"] == 12.6

    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 400, response.text
    assert "残留持仓" in response.json()["detail"]

    response = client.post(
        f"/api/strategy-runs/{run_id}/start",
        json={"confirm_restart": True},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    restart: dict[str, Any] = response.json()
    assert restart["status"] == "running"
    assert restart["positions"] == []
    assert restart["order_count"] == 0
    assert restart["trade_count"] == 0
    assert restart["bars_processed"] == 0

    response = client.post(f"/api/strategy-runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200, response.text

    response = client.delete(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True}

    response = client.get(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 404

    record_path: Path = tmp_path.joinpath(
        "users",
        profile["user_id"],
        "strategy_runs",
        f"{run_id}.json",
    )
    assert not record_path.exists()


def test_risk_limits_reject_orders(
    client: TestClient
) -> None:
    """
    Order volume, position and rate limits reject orders and record alerts.
    """
    headers, _ = register_and_login(client, "run_risk")
    create_strategy(client, headers, "repeat_buy", REPEAT_BUY_SOURCE)
    connect_paper(client, headers)

    run_volume: dict[str, Any] = create_run(
        client,
        headers,
        strategy_name="repeat_buy",
        risk={"max_order_volume": 50},
    )
    run_id: str = run_volume["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    detail: dict[str, Any] = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["risk_rejection_count"] >= 1,
    )
    assert detail["status"] == "running"
    assert detail["order_count"] == 0
    assert detail["trade_count"] == 0
    assert detail["positions"] == []
    assert detail["risk_rejections"][-1]["rule"] == "max_order_volume"
    assert any(
        alert["level"] == "warning" and "风控拒单" in alert["message"]
        for alert in detail["alerts"]
    )

    response = client.post(f"/api/strategy-runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200, response.text
    response = client.delete(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 200, response.text

    run_position: dict[str, Any] = create_run(
        client,
        headers,
        strategy_name="repeat_buy",
        risk={"max_position": 150},
    )
    run_id = run_position["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    wait_run(
        client,
        headers,
        run_id,
        lambda item: item["trade_count"] == 1,
    )

    push_tick(client, headers, "2026-01-05T09:03:00", 10.1)
    detail = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["risk_rejection_count"] >= 1,
    )
    assert detail["risk_rejections"][-1]["rule"] == "max_position"
    assert detail["order_count"] == 1
    assert detail["trade_count"] == 1
    assert detail["positions"][0]["volume"] == 100.0

    response = client.post(f"/api/strategy-runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200, response.text

    response = client.post("/api/trading/paper/reset", json={}, headers=headers)
    assert response.status_code == 200, response.text

    run_rate: dict[str, Any] = create_run(
        client,
        headers,
        strategy_name="repeat_buy",
        risk={"max_orders_per_minute": 1},
    )
    run_id = run_rate["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    wait_run(
        client,
        headers,
        run_id,
        lambda item: item["trade_count"] == 1,
    )

    push_tick(client, headers, "2026-01-05T09:03:00", 10.1)
    detail = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["risk_rejection_count"] >= 1,
    )
    assert detail["risk_rejections"][-1]["rule"] == "max_orders_per_minute"
    assert detail["order_count"] == 1
    assert detail["trade_count"] == 1


def test_daily_loss_triggers_risk_stop(
    client: TestClient
) -> None:
    """
    A daily loss breach stops the run, records alerts and keeps the position.
    """
    headers, _ = register_and_login(client, "run_daily_loss")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    connect_paper(client, headers)

    run: dict[str, Any] = create_run(
        client,
        headers,
        risk={"max_daily_loss": 100},
    )
    run_id: str = run["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    wait_run(
        client,
        headers,
        run_id,
        lambda item: item["trade_count"] == 1,
    )

    push_tick(client, headers, "2026-01-05T09:03:00", 8.0)
    detail: dict[str, Any] = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["status"] == "risk_stopped",
    )
    assert "亏损" in detail["error"]
    assert detail["bars_processed"] == 1
    assert detail["positions"][0]["volume"] == 100.0
    assert detail["unrealized_pnl"] == -200.0
    assert detail["daily_pnl"] == -201.0
    assert detail["active_order_count"] == 0
    assert detail["risk_rejections"][-1]["rule"] == "max_daily_loss"
    assert any(
        alert["level"] == "error" and "风控停机" in alert["message"]
        for alert in detail["alerts"]
    )

    response = client.get(
        f"/api/strategy-runs/{run_id}/reconciliation",
        headers=headers
    )
    assert response.status_code == 200
    assert response.json()["consistent"] is True

    response = client.post(f"/api/strategy-runs/{run_id}/resume", headers=headers)
    assert response.status_code == 400

    push_tick(client, headers, "2026-01-05T09:04:00", 7.0)
    time.sleep(0.15)
    detail = get_run(client, headers, run_id)
    assert detail["status"] == "risk_stopped"
    assert detail["bars_processed"] == 1
    assert detail["positions"][0]["last_price"] == 8.0

    response = client.delete(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 200, response.text


def test_callback_exception_marks_run_error(
    client: TestClient
) -> None:
    """
    An exception in on_bars stops the run with the error state and alerts.
    """
    headers, _ = register_and_login(client, "run_crash")
    create_strategy(client, headers, "crash", CRASH_SOURCE)
    connect_paper(client, headers)

    run: dict[str, Any] = create_run(
        client,
        headers,
        strategy_name="crash",
        setting={},
    )
    run_id: str = run["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    detail: dict[str, Any] = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["status"] == "error",
    )
    assert "boom" in detail["error"]
    assert any(
        alert["level"] == "error" and "策略异常停止" in alert["message"]
        for alert in detail["alerts"]
    )

    response = client.post(f"/api/strategy-runs/{run_id}/pause", headers=headers)
    assert response.status_code == 400

    response = client.delete(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 200, response.text


def test_emergency_stop_and_paper_disconnect_pause_run(
    client: TestClient
) -> None:
    """
    Emergency stop and gateway disconnects pause active runs with alerts.
    """
    headers, _ = register_and_login(client, "run_emergency")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    connect_paper(client, headers)

    run: dict[str, Any] = create_run(client, headers)
    run_id: str = run["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    response = client.post("/api/trading/emergency-stop", headers=headers)
    assert response.status_code == 200, response.text
    stop_result: dict[str, Any] = response.json()
    assert stop_result["paused_runs"] == 1

    detail = get_run(client, headers, run_id)
    assert detail["status"] == "paused"
    assert any(
        alert["level"] == "warning" and "紧急停止" in alert["message"]
        for alert in detail["alerts"]
    )

    response = client.post(f"/api/strategy-runs/{run_id}/resume", headers=headers)
    assert response.status_code == 400
    assert "紧急停止" in response.json()["detail"]

    response = client.post("/api/trading/emergency-resume", headers=headers)
    assert response.status_code == 200, response.text

    response = client.post(f"/api/strategy-runs/{run_id}/resume", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"

    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "PAPER"
    }, headers=headers)
    assert response.status_code == 200, response.text

    detail = get_run(client, headers, run_id)
    assert detail["status"] == "paused"
    assert detail["paper_connected"] is False
    assert any(
        alert["level"] == "error" and "模拟盘已断开" in alert["message"]
        for alert in detail["alerts"]
    )

    response = client.post(f"/api/strategy-runs/{run_id}/resume", headers=headers)
    assert response.status_code == 400
    assert "模拟盘尚未连接" in response.json()["detail"]

    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/resume", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"


def test_validation_and_viewer_read_only(
    client: TestClient
) -> None:
    """
    Invalid configurations are rejected and viewers stay read only.
    """
    admin_headers, _ = register_and_login(client, "run_admin")
    create_strategy(client, admin_headers, "buy_once", BUY_ONCE_SOURCE)

    response = client.post("/api/strategy-runs", json={
        "strategy_name": "missing_strategy",
        "vt_symbols": ["600000.SSE"],
    }, headers=admin_headers)
    assert response.status_code == 400

    response = client.post("/api/strategy-runs", json={
        "strategy_name": "buy_once",
        "vt_symbols": [],
    }, headers=admin_headers)
    assert response.status_code == 400

    response = client.post("/api/strategy-runs", json={
        "strategy_name": "buy_once",
        "vt_symbols": ["600000.BAD"],
    }, headers=admin_headers)
    assert response.status_code == 400

    response = client.post("/api/strategy-runs", json={
        "strategy_name": "buy_once",
        "vt_symbols": ["600000.SSE"],
        "interval": "2m",
    }, headers=admin_headers)
    assert response.status_code == 400

    response = client.post("/api/strategy-runs", json={
        "strategy_name": "buy_once",
        "vt_symbols": ["600000.SSE"],
        "signal_name": "missing_signal",
    }, headers=admin_headers)
    assert response.status_code == 400
    assert "信号文件" in response.json()["detail"]

    response = client.get("/api/strategy-runs/missing", headers=admin_headers)
    assert response.status_code == 404

    viewer_headers, viewer = register_and_login(client, "run_viewer")
    profile: dict[str, Any] = web_paths.load_user_profile(viewer["user_id"])
    profile["role"] = "viewer"
    web_paths.save_user_profile(viewer["user_id"], profile)

    response = client.get("/api/strategy-runs", headers=viewer_headers)
    assert response.status_code == 200
    assert response.json() == []

    response = client.post("/api/strategy-runs", json={
        "strategy_name": "buy_once",
        "vt_symbols": ["600000.SSE"],
    }, headers=viewer_headers)
    assert response.status_code == 403


def test_recover_interrupted_runs(tmp_path: Path) -> None:
    """
    Runs left running or paused are marked interrupted on service restart.
    """
    run_dir: Path = tmp_path.joinpath("users", "u1", "strategy_runs")
    run_dir.mkdir(parents=True)

    running_path: Path = run_dir.joinpath("sr_running.json")
    paused_path: Path = run_dir.joinpath("sr_paused.json")
    stopped_path: Path = run_dir.joinpath("sr_stopped.json")

    running_path.write_text(json.dumps({
        "run_id": "sr_running",
        "user_id": "u1",
        "status": "running",
        "alerts": [],
    }), encoding="UTF-8")
    paused_path.write_text(json.dumps({
        "run_id": "sr_paused",
        "user_id": "u1",
        "status": "paused",
    }), encoding="UTF-8")
    stopped_path.write_text(json.dumps({
        "run_id": "sr_stopped",
        "user_id": "u1",
        "status": "stopped",
    }), encoding="UTF-8")

    assert recover_interrupted_runs(tmp_path) == 2
    assert recover_interrupted_runs(tmp_path) == 0

    for path in (running_path, paused_path):
        data: dict[str, Any] = json.loads(path.read_text(encoding="UTF-8"))
        assert data["status"] == "interrupted"
        assert data["error"] == INTERRUPTED_MESSAGE
        assert data["stopped_at"]
        assert data["alerts"][-1]["level"] == "error"
        assert data["alerts"][-1]["message"] == INTERRUPTED_MESSAGE

    stopped_data: dict[str, Any] = json.loads(
        stopped_path.read_text(encoding="UTF-8")
    )
    assert stopped_data["status"] == "stopped"
