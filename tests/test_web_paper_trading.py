"""
Tests of the built-in paper gateway, emergency stop and reconciliation.
"""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, get_runtime, set_runtime
from vnpy.web.services.paper_gateway import PaperGateway
from vnpy.web.services.trading_service import get_paper_gateway


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """
    Create a test client with live trading disabled and an isolated data root.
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
        token_secret="paper-trading-secret",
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


@pytest.fixture()
def headers(client: TestClient) -> dict[str, str]:
    """
    Register and log in a test operator.
    """
    client.post("/api/auth/register", json={
        "username": "paper_user",
        "password": "paper-password"
    })
    response = client.post("/api/auth/login", json={
        "username": "paper_user",
        "password": "paper-password"
    })
    token: str = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def paper_gateway() -> PaperGateway:
    """
    Return the paper gateway of the current runtime.
    """
    gateway: PaperGateway | None = get_paper_gateway(get_runtime().main_engine)
    assert gateway is not None
    return gateway


def paper_state() -> dict[str, Any]:
    """
    Return the ledger summary of the paper gateway.
    """
    return paper_gateway().get_state()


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


def push_tick(
    client: TestClient,
    headers: dict[str, str],
    symbol: str = "600000",
    exchange: str = "SSE",
    price: float = 10.0,
    **extra: Any
) -> Any:
    """
    Publish a simulated tick through the web API.
    """
    payload: dict[str, Any] = {
        "symbol": symbol,
        "exchange": exchange,
        "price": price,
        **extra
    }
    return client.post("/api/trading/paper/tick", json=payload, headers=headers)


def send_order(
    client: TestClient,
    headers: dict[str, str],
    **overrides: Any
) -> Any:
    """
    Send an order to the paper gateway through the web API.
    """
    payload: dict[str, Any] = {
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 10.0,
        "offset": "",
        "gateway_name": "PAPER",
    }
    payload.update(overrides)
    return client.post("/api/trading/order", json=payload, headers=headers)


def wait_until(predicate: Any, timeout: float = 2.0) -> bool:
    """
    Wait until an asynchronous event has been processed.
    """
    deadline: float = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_paper_gateway_is_builtin_and_registered(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    PAPER must be a built-in gateway that is registered without installation.
    """
    response = client.get("/api/trading/gateway-catalog", headers=headers)
    assert response.status_code == 200

    rows: list[dict[str, Any]] = response.json()
    paper: dict[str, Any] = next(row for row in rows if row["name"] == "PAPER")
    assert paper["paper"] is True
    assert paper["registered"] is True
    assert paper["installed"] is True
    assert paper["package"] == ""
    assert paper["install_command"] == ""
    field_names: list[str] = [field["name"] for field in paper["fields"]]
    assert "初始资金" in field_names
    assert "手续费率" in field_names

    response = client.get("/api/trading/gateways", headers=headers)
    assert response.status_code == 200
    assert "PAPER" in response.json()

    response = client.get("/api/trading/gateways/PAPER/form", headers=headers)
    assert response.status_code == 200
    form: dict[str, Any] = response.json()
    assert form["registered"] is True
    assert form["paper"] is True

    response = client.get("/api/trading/status", headers=headers)
    assert response.status_code == 200
    status: dict[str, Any] = response.json()
    assert status["trading_enabled"] is False
    assert status["trading_halted"] is False
    assert status["paper_registered"] is True
    assert status["paper_connected"] is False
    gateway_row: dict[str, Any] = next(
        item for item in status["gateways"] if item["name"] == "PAPER"
    )
    assert gateway_row["paper"] is True
    assert gateway_row["connected"] is False
    assert gateway_row["reconnecting"] is False


def test_paper_order_flow_works_with_live_trading_disabled(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    The paper gateway can connect, fill and settle while live trading is off.
    """
    connect_paper(client, headers)

    response = client.get("/api/trading/status", headers=headers)
    assert response.json()["paper_connected"] is True

    response = push_tick(client, headers, price=10.0)
    assert response.status_code == 200
    assert response.json()["last_price"] == 10.0

    response = send_order(client, headers, direction="多", offset="", volume=100, price=10.0)
    assert response.status_code == 200, response.text
    vt_orderid: str = response.json()["vt_orderid"]
    assert vt_orderid.startswith("PAPER.")

    state: dict[str, Any] = paper_state()
    assert state["balance"] == 98999.0
    assert state["fees"] == 1.0
    assert state["frozen"] == 0.0
    assert state["active_order_count"] == 0
    assert state["positions"] == [{
        "vt_symbol": "600000.SSE",
        "direction": "多",
        "volume": 100.0,
        "frozen": 0.0,
        "price": 10.0,
        "pnl": 0.0,
    }]

    assert wait_until(
        lambda: get_runtime().main_engine.get_order(vt_orderid) is not None
        and get_runtime().main_engine.get_order(vt_orderid).status.value == "全部成交"
    )

    response = send_order(
        client,
        headers,
        direction="空",
        offset="平",
        volume=100,
        price=10.5
    )
    assert response.status_code == 200, response.text
    close_orderid: str = response.json()["vt_orderid"]

    state = paper_state()
    assert state["active_order_count"] == 1
    assert state["positions"][0]["frozen"] == 100.0

    response = push_tick(client, headers, price=10.5)
    assert response.status_code == 200

    state = paper_state()
    assert state["active_order_count"] == 0
    assert state["balance"] == 100047.95
    assert state["fees"] == 2.05
    assert state["realized_pnl"] == 50.0
    assert state["positions"] == []
    assert paper_gateway().check_consistency() == []

    assert wait_until(
        lambda: get_runtime().main_engine.get_order(close_orderid).status.value == "全部成交"
    )


def test_paper_rejections_partial_fill_and_cancel(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    Market orders need ticks, liquidity caps partial fills and cancel releases funds.
    """
    connect_paper(client, headers, {"初始资金": 100000.0, "手续费率": 0.0003})

    response = send_order(
        client,
        headers,
        type="市价",
        volume=10,
        price=0
    )
    assert response.status_code == 200
    market_orderid: str = response.json()["vt_orderid"]
    assert paper_gateway().orders[market_orderid].status.value == "拒单"
    assert paper_state()["balance"] == 100000.0

    response = push_tick(client, headers, price=10.0, ask_volume=40.0)
    assert response.status_code == 200

    response = send_order(client, headers, direction="多", volume=100, price=10.0)
    assert response.status_code == 200
    partial_orderid: str = response.json()["vt_orderid"]

    state: dict[str, Any] = paper_state()
    assert state["active_order_count"] == 1
    assert state["positions"][0]["volume"] == 40.0
    assert state["frozen"] > 0
    assert paper_gateway().orders[partial_orderid].status.value == "部分成交"

    response = client.post(
        f"/api/trading/orders/{partial_orderid}/cancel",
        json={"vt_orderid": partial_orderid},
        headers=headers
    )
    assert response.status_code == 200

    state = paper_state()
    assert state["active_order_count"] == 0
    assert state["frozen"] == 0.0
    assert state["positions"][0]["volume"] == 40.0
    assert paper_gateway().check_consistency() == []

    response = send_order(
        client,
        headers,
        direction="空",
        offset="平",
        volume=50,
        price=10.0
    )
    assert response.status_code == 200
    over_close_orderid: str = response.json()["vt_orderid"]
    assert paper_gateway().orders[over_close_orderid].status.value == "拒单"

    response = push_tick(client, headers, price=10.0, ask_volume=50.0)
    assert response.status_code == 200

    response = send_order(client, headers, type="FOK", volume=100, price=10.0)
    assert response.status_code == 200
    fok_orderid: str = response.json()["vt_orderid"]
    assert paper_gateway().orders[fok_orderid].status.value == "已撤销"
    assert paper_state()["positions"][0]["volume"] == 40.0

    response = push_tick(client, headers, price=10.0, ask_volume=30.0)
    assert response.status_code == 200

    response = send_order(client, headers, type="FAK", volume=100, price=10.0)
    assert response.status_code == 200
    fak_orderid: str = response.json()["vt_orderid"]
    fak_order = paper_gateway().orders[fak_orderid]
    assert fak_order.status.value == "已撤销"
    assert fak_order.traded == 30.0
    assert paper_state()["positions"][0]["volume"] == 70.0
    assert paper_state()["frozen"] == 0.0

    balance_before: float = paper_state()["balance"]
    response = send_order(client, headers, direction="多", volume=1000, price=1000.0)
    assert response.status_code == 200
    rejected_orderid: str = response.json()["vt_orderid"]
    assert paper_gateway().orders[rejected_orderid].status.value == "拒单"
    assert paper_state()["balance"] == balance_before
    assert paper_gateway().check_consistency() == []


def test_emergency_stop_and_resume(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    Emergency stop cancels active orders, blocks new orders, and can be resumed.
    """
    connect_paper(client, headers, {"初始资金": 100000.0, "手续费率": 0.0003})
    push_tick(client, headers, price=10.0)

    response = send_order(client, headers, direction="多", volume=100, price=9.0)
    assert response.status_code == 200
    resting_orderid: str = response.json()["vt_orderid"]
    assert paper_state()["active_order_count"] == 1

    response = client.post("/api/trading/emergency-stop", headers=headers)
    assert response.status_code == 200
    result: dict[str, Any] = response.json()
    assert result["trading_halted"] is True
    assert result["count"] >= 1

    state: dict[str, Any] = paper_state()
    assert state["active_order_count"] == 0
    assert state["frozen"] == 0.0
    assert paper_gateway().orders[resting_orderid].status.value == "已撤销"
    assert paper_gateway().check_consistency() == []

    response = client.get("/api/trading/status", headers=headers)
    assert response.json()["trading_halted"] is True

    response = send_order(client, headers, direction="多", volume=100, price=10.0)
    assert response.status_code == 403
    assert "紧急停止" in response.json()["detail"]

    response = client.post("/api/trading/connect", json={
        "gateway_name": "PAPER",
        "setting": {}
    }, headers=headers)
    assert response.status_code == 403

    response = client.post("/api/trading/paper/reset", json={}, headers=headers)
    assert response.status_code == 200
    assert response.json()["balance"] == 100000.0

    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "PAPER"
    }, headers=headers)
    assert response.status_code == 200

    response = client.post("/api/trading/emergency-resume", headers=headers)
    assert response.status_code == 200
    assert response.json()["trading_halted"] is False

    response = client.get("/api/trading/status", headers=headers)
    assert response.json()["trading_halted"] is False

    connect_paper(client, headers, {"初始资金": 100000.0, "手续费率": 0.0003})
    push_tick(client, headers, price=10.0)
    response = send_order(client, headers, direction="多", volume=100, price=10.0)
    assert response.status_code == 200
    assert paper_state()["positions"][0]["volume"] == 100.0

    response = client.get("/api/trading/audit", headers=headers)
    assert response.status_code == 200
    actions: set[str] = {event["action"] for event in response.json()}
    assert "emergency_stop" in actions
    assert "emergency_resume" in actions
    assert "paper_reset" in actions
    assert "paper_tick" in actions
    assert "order_create" in actions


def test_paper_tick_validation_and_reconciliation(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    Simulated ticks are validated and the reconciliation reflects the ledger.
    """
    connect_paper(client, headers, {"初始资金": 100000.0, "手续费率": 0.0003})

    response = push_tick(client, headers, price=10.0)
    assert response.status_code == 200

    response = send_order(client, headers, direction="多", volume=100, price=10.0)
    assert response.status_code == 200

    response = client.get("/api/trading/reconciliation", headers=headers)
    assert response.status_code == 200
    reconciliation: dict[str, Any] = response.json()
    assert reconciliation["consistent"] is True
    assert reconciliation["paper"] is not None
    paper_entry: dict[str, Any] = next(
        item for item in reconciliation["gateways"] if item["name"] == "PAPER"
    )
    assert paper_entry["paper"] is True
    assert paper_entry["connected"] is True
    assert paper_entry["anomalies"] == []
    assert reconciliation["paper"]["order_count"] == 1
    assert reconciliation["paper"]["trade_count"] == 1

    response = push_tick(client, headers, price=0)
    assert response.status_code == 422

    response = push_tick(client, headers, exchange="BAD", price=10.0)
    assert response.status_code == 400
    assert "不支持的交易所" in response.json()["detail"]

    response = client.post("/api/trading/paper/reset", json={
        "initial_capital": 500000.0
    }, headers=headers)
    assert response.status_code == 200
    state: dict[str, Any] = response.json()
    assert state["initial_capital"] == 500000.0
    assert state["balance"] == 500000.0
    assert state["positions"] == []

    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "PAPER"
    }, headers=headers)
    assert response.status_code == 200

    response = push_tick(client, headers, price=10.0)
    assert response.status_code == 400
    assert "模拟盘尚未连接" in response.json()["detail"]


def test_paper_gateway_stop_and_short_ledger_directly() -> None:
    """
    STOP orders trigger on last price and short positions settle correctly.
    """
    from vnpy.event import EventEngine
    from vnpy.trader.constant import Direction, Exchange, Offset, OrderType
    from vnpy.trader.object import OrderRequest

    engine: EventEngine = EventEngine()
    gateway: PaperGateway = PaperGateway(engine, "PAPER")
    gateway.connect({"初始资金": 100000.0, "手续费率": 0.0})

    stop_orderid: str = gateway.send_order(OrderRequest(
        symbol="rb2601",
        exchange=Exchange.SHFE,
        direction=Direction.LONG,
        type=OrderType.STOP,
        volume=1,
        price=3500
    ))
    assert gateway.orders[stop_orderid].status.value == "未成交"

    gateway.publish_tick("rb2601", Exchange.SHFE, 3490)
    assert gateway.orders[stop_orderid].status.value == "未成交"

    gateway.publish_tick("rb2601", Exchange.SHFE, 3500)
    assert gateway.orders[stop_orderid].status.value == "全部成交"
    assert gateway.get_state()["balance"] == 65000.0

    short_orderid: str = gateway.send_order(OrderRequest(
        symbol="rb2601",
        exchange=Exchange.SHFE,
        direction=Direction.SHORT,
        type=OrderType.LIMIT,
        volume=1,
        price=3500,
        offset=Offset.OPEN
    ))
    assert gateway.orders[short_orderid].status.value == "全部成交"
    assert gateway.get_state()["balance"] == 100000.0

    cover_orderid: str = gateway.send_order(OrderRequest(
        symbol="rb2601",
        exchange=Exchange.SHFE,
        direction=Direction.LONG,
        type=OrderType.LIMIT,
        volume=1,
        price=3500,
        offset=Offset.CLOSE
    ))
    assert gateway.orders[cover_orderid].status.value == "全部成交"
    assert gateway.get_state()["balance"] == 65000.0
    assert gateway.check_consistency() == []

    gateway.close()
