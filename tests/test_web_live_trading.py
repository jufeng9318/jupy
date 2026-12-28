"""
Tests of controlled live trading, gateway supervision and paper market rules.
"""

import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.event import EventEngine
from vnpy.trader.constant import Direction, Exchange, Offset, OrderType, Status
from vnpy.trader.gateway import BaseGateway
from vnpy.trader.object import (
    AccountData,
    CancelRequest,
    OrderData,
    OrderRequest,
    SubscribeRequest,
    TradeData,
)
from vnpy.web.core import paths as web_paths
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime
from vnpy.web.routers import trading_router


class DummyLiveGateway(BaseGateway):
    """
    Minimal live gateway used to exercise the web trading path.
    """

    default_name: str = "DUMMY"

    default_setting: dict[str, str | int | float | bool] = {
        "账号": "",
        "密码": "",
    }

    exchanges: list[Exchange] = [Exchange.SSE]

    def __init__(self, event_engine: EventEngine, gateway_name: str) -> None:
        """"""
        super().__init__(event_engine, gateway_name)

        self.connected: bool = False
        self.connect_count: int = 0
        self.last_setting: dict[str, Any] = {}
        self.order_count: int = 0
        self.orders: dict[str, OrderData] = {}
        self.trades: dict[str, TradeData] = {}

    def connect(self, setting: dict) -> None:
        """"""
        self.connect_count += 1
        self.last_setting = dict(setting)
        self.connected = True

        account: AccountData = AccountData(
            gateway_name=self.gateway_name,
            accountid="DUMMY",
            balance=100000.0,
            frozen=0.0,
        )
        self.on_account(account)
        self.write_log("模拟实盘网关已连接")

    def close(self) -> None:
        """"""
        self.connected = False
        self.write_log("模拟实盘网关已断开")

    def subscribe(self, req: SubscribeRequest) -> None:
        """"""

    def query_account(self) -> None:
        """"""

    def query_position(self) -> None:
        """"""

    def send_order(self, req: OrderRequest) -> str:
        """"""
        self.order_count += 1
        order: OrderData = req.create_order_data(
            str(self.order_count), self.gateway_name
        )
        order.status = Status.NOTTRADED
        order.datetime = datetime.now()
        self.orders[order.vt_orderid] = order
        self.on_order(order)
        return order.vt_orderid

    def cancel_order(self, req: CancelRequest) -> None:
        """"""
        vt_orderid: str = f"{self.gateway_name}.{req.orderid}"
        order: OrderData | None = self.orders.get(vt_orderid)
        if order is None or not order.is_active():
            return

        order.status = Status.CANCELLED
        order.datetime = datetime.now()
        self.on_order(order)


@pytest.fixture()
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, Runtime, DummyLiveGateway]]:
    """
    Create a live enabled test client with an isolated data root.
    """
    saved: dict[str, dict[str, Any]] = {}

    def save_setting(gateway_name: str, setting: dict[str, Any]) -> None:
        saved[gateway_name] = dict(setting)

    def load_setting(gateway_name: str) -> dict[str, Any]:
        return dict(saved.get(gateway_name, {}))

    monkeypatch.setattr(
        "vnpy.web.services.trading_service.save_saved_setting",
        save_setting
    )
    monkeypatch.setattr(
        "vnpy.web.services.trading_service.load_saved_setting",
        load_setting
    )
    monkeypatch.setattr(
        "vnpy.web.services.gateway_monitor.load_saved_setting",
        load_setting
    )
    monkeypatch.setattr(
        "vnpy.web.services.gateway_catalog.load_saved_setting",
        load_setting
    )

    config: WebConfig = WebConfig(
        data_root=tmp_path,
        token_secret="live-trading-secret",
        trading_enabled=True,
        live_confirm_ttl=60.0,
        gateway_monitor_interval=0.0,
        gateway_reconnect_delay=0.0,
        gateway_reconnect_max_delay=0.0,
        gateway_connect_grace=0.0,
    )
    monkeypatch.setattr(trading_router, "get_config", lambda: config)

    runtime: Runtime = Runtime(config)
    runtime.main_engine.add_gateway(DummyLiveGateway)
    dummy: DummyLiveGateway = runtime.main_engine.gateways["DUMMY"]  # type: ignore[assignment]
    set_runtime(runtime)

    app = create_app(config)
    app.state.runtime = runtime

    with TestClient(app) as test_client:
        yield test_client, runtime, dummy

    runtime.close()
    set_runtime(None)


def register_and_login(
    client: TestClient,
    username: str,
    password: str = "live-password"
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


def issue_token(
    client: TestClient,
    headers: dict[str, str],
    action: str,
    gateway_name: str
) -> str:
    """
    Issue a live confirmation token through the web API.
    """
    response = client.post("/api/trading/live/confirm", json={
        "action": action,
        "gateway_name": gateway_name,
    }, headers=headers)
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def connect_live(
    client: TestClient,
    headers: dict[str, str],
    setting: dict[str, Any] | None = None
) -> None:
    """
    Connect the dummy live gateway with a confirmation token.
    """
    token: str = issue_token(client, headers, "connect", "DUMMY")
    response = client.post("/api/trading/connect", json={
        "gateway_name": "DUMMY",
        "setting": setting or {"账号": "demo", "密码": "secret"},
        "confirm_token": token,
    }, headers=headers)
    assert response.status_code == 200, response.text


def wait_until(predicate: Callable[[], bool], timeout: float = 3.0) -> None:
    """
    Wait until a condition becomes true.
    """
    deadline: float = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)

    assert predicate()


def test_live_confirmation_and_audit(
    env: tuple[TestClient, Runtime, DummyLiveGateway],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Live connect and orders require a one time token and are audited.
    """
    client, runtime, dummy = env
    headers, _ = register_and_login(client, "live_user")

    response = client.post("/api/trading/connect", json={
        "gateway_name": "DUMMY",
        "setting": {"账号": "demo", "密码": "secret"},
    }, headers=headers)
    assert response.status_code == 400
    assert "二次确认" in response.json()["detail"]
    assert dummy.connect_count == 0

    events: list[dict[str, Any]] = client.get(
        "/api/trading/audit", headers=headers
    ).json()
    assert events[0]["action"] == "gateway_connect"
    assert events[0]["success"] is False

    token: str = issue_token(client, headers, "connect", "DUMMY")
    response = client.post("/api/trading/connect", json={
        "gateway_name": "DUMMY",
        "setting": {"账号": "demo", "密码": "secret"},
        "confirm_token": token,
    }, headers=headers)
    assert response.status_code == 200, response.text
    assert dummy.connect_count == 1
    assert dummy.last_setting["账号"] == "demo"
    assert dummy.last_setting["密码"] == "secret"

    response = client.post("/api/trading/connect", json={
        "gateway_name": "DUMMY",
        "setting": {"账号": "demo", "密码": "secret"},
        "confirm_token": token,
    }, headers=headers)
    assert response.status_code == 400
    assert "无效或已过期" in response.json()["detail"]

    connect_token: str = issue_token(client, headers, "connect", "DUMMY")
    response = client.post("/api/trading/order", json={
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 10.0,
        "gateway_name": "DUMMY",
        "confirm_token": connect_token,
    }, headers=headers)
    assert response.status_code == 400
    assert "不匹配" in response.json()["detail"]

    response = client.post("/api/trading/order", json={
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 10.0,
        "gateway_name": "DUMMY",
    }, headers=headers)
    assert response.status_code == 400
    assert "二次确认" in response.json()["detail"]
    assert dummy.order_count == 0

    order_token: str = issue_token(client, headers, "order", "DUMMY")
    order_payload: dict[str, Any] = {
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 10.0,
        "gateway_name": "DUMMY",
        "confirm_token": order_token,
    }
    response = client.post(
        "/api/trading/order", json=order_payload, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["vt_orderid"] == "DUMMY.1"
    assert dummy.order_count == 1

    response = client.post("/api/trading/live/confirm", json={
        "action": "withdraw",
        "gateway_name": "DUMMY",
    }, headers=headers)
    assert response.status_code == 400

    response = client.post("/api/trading/live/confirm", json={
        "action": "connect",
        "gateway_name": "PAPER",
    }, headers=headers)
    assert response.status_code == 400

    runtime.config.live_confirm_ttl = 0.01
    expiring_token: str = issue_token(client, headers, "connect", "DUMMY")
    time.sleep(0.05)
    runtime.config.live_confirm_ttl = 60.0
    response = client.post("/api/trading/connect", json={
        "gateway_name": "DUMMY",
        "setting": {"账号": "demo", "密码": "secret"},
        "confirm_token": expiring_token,
    }, headers=headers)
    assert response.status_code == 400
    assert "过期" in response.json()["detail"]

    response = client.post("/api/trading/emergency-stop", headers=headers)
    assert response.status_code == 200, response.text

    halted_token: str = ""
    response = client.post("/api/trading/live/confirm", json={
        "action": "order",
        "gateway_name": "DUMMY",
    }, headers=headers)
    assert response.status_code == 403

    response = client.post("/api/trading/order", json={
        **order_payload,
        "confirm_token": halted_token,
    }, headers=headers)
    assert response.status_code == 403
    assert "紧急停止" in response.json()["detail"]

    client.post("/api/trading/emergency-resume", headers=headers)

    response = client.post("/api/trading/order", json={
        **order_payload,
        "confirm_token": order_token,
    }, headers=headers)
    assert response.status_code == 400
    assert "无效或已过期" in response.json()["detail"]

    events = client.get("/api/trading/audit", headers=headers).json()
    actions: list[str] = [item["action"] for item in events]
    assert "live_confirm" in actions
    assert "order_create" in actions
    assert "gateway_connect" in actions

    viewer_headers, viewer = register_and_login(client, "live_viewer")
    profile: dict[str, Any] = web_paths.load_user_profile(viewer["user_id"])
    profile["role"] = "viewer"
    web_paths.save_user_profile(viewer["user_id"], profile)

    response = client.post("/api/trading/live/confirm", json={
        "action": "connect",
        "gateway_name": "DUMMY",
    }, headers=viewer_headers)
    assert response.status_code == 403


def test_gateway_monitor_reconnect_and_emergency_freeze(
    env: tuple[TestClient, Runtime, DummyLiveGateway]
) -> None:
    """
    The monitor reconnects dropped gateways with backoff and halts on stop.
    """
    client, runtime, dummy = env
    headers, _ = register_and_login(client, "live_monitor")
    connect_live(client, headers)
    assert dummy.connect_count == 1

    dummy.connected = False
    runtime.gateway_monitor.check_once()
    assert dummy.connect_count == 2
    assert dummy.connected is True
    assert dummy.last_setting["账号"] == "demo"
    assert dummy.last_setting["密码"] == "secret"

    status: dict[str, Any] = client.get(
        "/api/trading/status", headers=headers
    ).json()
    row: dict[str, Any] = next(
        item for item in status["gateways"] if item["name"] == "DUMMY"
    )
    assert row["connected"] is True
    assert row["desired"] is True
    assert row["reconnect_count"] == 1
    assert row["last_reconnect_at"]

    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "DUMMY"
    }, headers=headers)
    assert response.status_code == 200, response.text
    runtime.gateway_monitor.check_once()
    assert dummy.connect_count == 2
    assert dummy.connected is False

    status = client.get("/api/trading/status", headers=headers).json()
    row = next(item for item in status["gateways"] if item["name"] == "DUMMY")
    assert row["desired"] is False
    assert row["reconnecting"] is False

    connect_live(client, headers)
    assert dummy.connect_count == 3
    dummy.connected = False

    response = client.post("/api/trading/emergency-stop", headers=headers)
    assert response.status_code == 200, response.text
    runtime.gateway_monitor.check_once()
    assert dummy.connect_count == 3
    assert dummy.connected is False

    client.post("/api/trading/emergency-resume", headers=headers)
    runtime.gateway_monitor.check_once()
    assert dummy.connect_count == 4
    assert dummy.connected is True


def test_trade_report_reconciliation(
    env: tuple[TestClient, Runtime, DummyLiveGateway]
) -> None:
    """
    Order traded volumes are reconciled against received trade reports.
    """
    client, runtime, dummy = env
    headers, _ = register_and_login(client, "live_reconcile")
    connect_live(client, headers)

    order: OrderData = OrderData(
        gateway_name="DUMMY",
        symbol="600000",
        exchange=Exchange.SSE,
        orderid="1",
        direction=Direction.LONG,
        type=OrderType.LIMIT,
        offset=Offset.OPEN,
        price=10.0,
        volume=100,
        traded=60,
        status=Status.PARTTRADED,
        datetime=datetime.now(),
    )
    trade: TradeData = TradeData(
        gateway_name="DUMMY",
        symbol="600000",
        exchange=Exchange.SSE,
        orderid="1",
        tradeid="t1",
        direction=Direction.LONG,
        offset=Offset.OPEN,
        price=10.0,
        volume=50,
        datetime=datetime.now(),
    )
    dummy.on_order(order)
    dummy.on_trade(trade)

    wait_until(
        lambda: len(runtime.main_engine.get_all_orders()) == 1
        and len(runtime.main_engine.get_all_trades()) == 1
    )

    response = client.get("/api/trading/reconciliation", headers=headers)
    assert response.status_code == 200, response.text
    reconciliation: dict[str, Any] = response.json()
    assert reconciliation["consistent"] is False
    assert reconciliation["trade_reconciliation"]["consistent"] is False
    assert any(
        "不一致" in item
        for item in reconciliation["trade_reconciliation"]["anomalies"]
    )
    row: dict[str, Any] = next(
        item for item in reconciliation["gateways"] if item["name"] == "DUMMY"
    )
    assert any("不一致" in item for item in row["anomalies"])

    dummy.on_trade(TradeData(
        gateway_name="DUMMY",
        symbol="600000",
        exchange=Exchange.SSE,
        orderid="1",
        tradeid="t2",
        direction=Direction.LONG,
        offset=Offset.OPEN,
        price=10.0,
        volume=10,
        datetime=datetime.now(),
    ))
    wait_until(lambda: len(runtime.main_engine.get_all_trades()) == 2)

    response = client.get("/api/trading/reconciliation", headers=headers)
    assert response.status_code == 200, response.text
    reconciliation = response.json()
    assert reconciliation["trade_reconciliation"]["consistent"] is True
    assert reconciliation["consistent"] is True


def test_paper_market_rules_and_fee_model(
    env: tuple[TestClient, Runtime, DummyLiveGateway]
) -> None:
    """
    Paper price limits, slippage and per side fees mirror stage A.
    """
    client, runtime, _ = env
    headers, _ = register_and_login(client, "live_paper_rules")

    response = client.post("/api/trading/connect", json={
        "gateway_name": "PAPER",
        "setting": {"初始资金": 100000.0, "手续费率": 0.0003},
    }, headers=headers)
    assert response.status_code == 200, response.text

    response = client.post("/api/trading/paper/rules", json={
        "vt_symbol": "600000.SSE",
        "price_limit": 0.1,
        "slippage": 0.01,
        "long_rate": 0.001,
        "short_rate": 0.002,
    }, headers=headers)
    assert response.status_code == 200, response.text
    rule: dict[str, Any] = response.json()
    assert rule["price_limit"] == 0.1
    assert rule["slippage"] == 0.01
    assert rule["long_rate"] == 0.001
    assert rule["short_rate"] == 0.002
    assert rule["size"] == 1.0
    assert rule["pricetick"] == 0.01

    response = client.post("/api/trading/paper/rules", json={
        "vt_symbol": "BAD",
        "price_limit": 0.1,
    }, headers=headers)
    assert response.status_code == 400

    for index, price in enumerate([10.0, 10.0]):
        response = client.post("/api/trading/paper/tick", json={
            "symbol": "600000",
            "exchange": "SSE",
            "price": price,
            "datetime": f"2026-01-05T09:3{index}:00",
        }, headers=headers)
        assert response.status_code == 200, response.text

    response = client.post("/api/trading/order", json={
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 12.0,
        "gateway_name": "PAPER",
    }, headers=headers)
    assert response.status_code == 200, response.text
    rejected_id: str = response.json()["vt_orderid"]

    wait_until(
        lambda: runtime.main_engine.get_order(rejected_id) is not None
        and runtime.main_engine.get_order(rejected_id).status == Status.REJECTED
    )

    response = client.post("/api/trading/order", json={
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 10.0,
        "gateway_name": "PAPER",
    }, headers=headers)
    assert response.status_code == 200, response.text
    buy_id: str = response.json()["vt_orderid"]

    wait_until(
        lambda: runtime.main_engine.get_order(buy_id) is not None
        and runtime.main_engine.get_order(buy_id).status == Status.ALLTRADED
    )

    trades: list[Any] = [
        item for item in runtime.main_engine.get_all_trades()
        if item.vt_orderid == buy_id
    ]
    assert len(trades) == 1
    assert trades[0].price == 10.1

    reconciliation: dict[str, Any] = client.get(
        "/api/trading/reconciliation", headers=headers
    ).json()
    paper: dict[str, Any] = reconciliation["paper"]
    assert paper["fees"] == 1.01
    assert paper["positions"][0]["price"] == 10.1
    assert paper["positions"][0]["volume"] == 100.0

    response = client.post("/api/trading/order", json={
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "空",
        "type": "限价",
        "volume": 100,
        "price": 10.0,
        "offset": "平",
        "gateway_name": "PAPER",
    }, headers=headers)
    assert response.status_code == 200, response.text
    sell_id: str = response.json()["vt_orderid"]

    wait_until(
        lambda: runtime.main_engine.get_order(sell_id) is not None
        and runtime.main_engine.get_order(sell_id).status == Status.ALLTRADED
    )

    sell_trades: list[Any] = [
        item for item in runtime.main_engine.get_all_trades()
        if item.vt_orderid == sell_id
    ]
    assert len(sell_trades) == 1
    assert sell_trades[0].price == 9.9

    reconciliation = client.get(
        "/api/trading/reconciliation", headers=headers
    ).json()
    paper = reconciliation["paper"]
    assert paper["fees"] == 2.99
    assert paper["realized_pnl"] == -20.0
    assert paper["positions"] == []

    response = client.post(
        "/api/trading/paper/reset", json={}, headers=headers
    )
    assert response.status_code == 200, response.text

    rules: list[dict[str, Any]] = client.get(
        "/api/trading/paper/rules", headers=headers
    ).json()
    entry: dict[str, Any] = next(
        item for item in rules if item["vt_symbol"] == "600000.SSE"
    )
    assert entry["price_limit"] == 0.1
    assert entry["slippage"] == 0.01

    events: list[dict[str, Any]] = client.get(
        "/api/trading/audit", headers=headers
    ).json()
    assert any(item["action"] == "paper_rules" for item in events)


def test_live_confirmation_disabled_switch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path
) -> None:
    """
    The live confirmation endpoint stays closed when trading is disabled.
    """
    config: WebConfig = WebConfig(
        data_root=tmp_path,
        token_secret="live-disabled-secret",
        trading_enabled=False,
    )
    monkeypatch.setattr(trading_router, "get_config", lambda: config)

    runtime: Runtime = Runtime(config)
    runtime.main_engine.add_gateway(DummyLiveGateway)
    set_runtime(runtime)

    app = create_app(config)
    app.state.runtime = runtime

    with TestClient(app) as client:
        headers, _ = register_and_login(client, "live_disabled")
        response = client.post("/api/trading/live/confirm", json={
            "action": "connect",
            "gateway_name": "DUMMY",
        }, headers=headers)
        assert response.status_code == 403
        assert "未开启" in response.json()["detail"]

    runtime.close()
    set_runtime(None)
