"""
Contract tests of the REST interfaces of the web service.

The tests run against an isolated data root, so that the real runtime
directory of the trading platform is never touched.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime


STRATEGY_SOURCE: str = '''"""
Demo strategy for the web contract test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class DemoStrategy(AlphaStrategy):
    """Demo strategy"""

    top_k: int = 5
    ratio: float = 0.5
    label: str = "demo"
    enabled: bool = True

    def on_init(self) -> None:
        """Strategy initialization callback"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        pass
'''


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """
    Create a test client with an isolated data root.
    """
    data_root: Path = tmp_path_factory.mktemp("web_data")

    config: WebConfig = WebConfig(
        data_root=data_root,
        token_secret="contract-test-secret",
        trading_enabled=True
    )

    runtime: Runtime = Runtime(config)
    set_runtime(runtime)

    app = create_app(config)
    app.state.runtime = runtime

    with TestClient(app) as test_client:
        yield test_client

    runtime.close()
    set_runtime(None)


@pytest.fixture(scope="module")
def token(client: TestClient) -> str:
    """
    Register and log in a test user.
    """
    response = client.post("/api/auth/register", json={
        "username": "tester",
        "password": "test-password"
    })
    assert response.status_code == 200

    response = client.post("/api/auth/login", json={
        "username": "tester",
        "password": "test-password"
    })
    assert response.status_code == 200

    return response.json()["token"]


@pytest.fixture(scope="module")
def headers(token: str) -> dict[str, str]:
    """
    Return the authorization headers.
    """
    return {"Authorization": f"Bearer {token}"}


def test_health_check(client: TestClient) -> None:
    """
    The health check must not require a login.
    """
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_about(client: TestClient) -> None:
    """
    The about endpoint must report the version.
    """
    response = client.get("/api/about")

    assert response.status_code == 200
    assert "vnpy_version" in response.json()


def test_protected_endpoint_requires_token(client: TestClient) -> None:
    """
    A protected endpoint must reject a missing token.
    """
    response = client.get("/api/strategies")

    assert response.status_code == 401


def test_me_endpoint(client: TestClient, headers: dict[str, str]) -> None:
    """
    The profile endpoint must return the current user.
    """
    response = client.get("/api/auth/me", headers=headers)

    assert response.status_code == 200

    data: dict[str, Any] = response.json()
    assert data["username"] == "tester"


def test_strategy_lifecycle(client: TestClient, headers: dict[str, str]) -> None:
    """
    A strategy must be creatable, readable, checkable and deletable.
    """
    response = client.post("/api/strategies", json={
        "name": "web_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)
    assert response.status_code == 200, response.text

    entry: dict[str, Any] = response.json()
    assert entry["name"] == "web_demo"
    assert entry["class_name"] == "DemoStrategy"

    response = client.get("/api/strategies", headers=headers)
    assert response.status_code == 200

    names: list[str] = [item["name"] for item in response.json()]
    assert "web_demo" in names

    response = client.get("/api/strategies/web_demo/source", headers=headers)
    assert response.status_code == 200
    assert "DemoStrategy" in response.json()["source"]

    response = client.post("/api/strategies/web_demo/source/check", json={
        "source": STRATEGY_SOURCE
    }, headers=headers)
    assert response.status_code == 200
    assert response.json()["class_name"] == "DemoStrategy"

    response = client.get("/api/strategies/web_demo/parameters", headers=headers)
    assert response.status_code == 200

    parameters: dict[str, Any] = response.json()
    assert parameters["top_k"]["type"] == "int"
    assert parameters["ratio"]["type"] == "float"
    assert parameters["label"]["type"] == "str"
    assert parameters["enabled"]["type"] == "bool"

    response = client.delete("/api/strategies/web_demo", headers=headers)
    assert response.status_code == 200

    response = client.get("/api/strategies/web_demo", headers=headers)
    assert response.status_code == 404


def test_unsafe_source_is_rejected(client: TestClient, headers: dict[str, str]) -> None:
    """
    A source importing a dangerous module must be rejected.
    """
    response = client.post("/api/strategies", json={
        "name": "unsafe_demo",
        "source": "import os\n" + STRATEGY_SOURCE
    }, headers=headers)

    assert response.status_code == 400
    assert "策略源码不安全" in response.json()["detail"]


def test_unsafe_source_update_is_rejected(client: TestClient, headers: dict[str, str]) -> None:
    """
    Updating a strategy with an unsafe source must be rejected.
    """
    response = client.post("/api/strategies", json={
        "name": "update_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)
    assert response.status_code == 200

    response = client.put("/api/strategies/update_demo/source", json={
        "source": "import subprocess\n" + STRATEGY_SOURCE
    }, headers=headers)

    assert response.status_code == 400
    assert "策略源码不安全" in response.json()["detail"]

    client.delete("/api/strategies/update_demo", headers=headers)


def test_setting_update_and_validate(client: TestClient, headers: dict[str, str]) -> None:
    """
    The parameters of a strategy must be updatable and validated.
    """
    client.post("/api/strategies", json={
        "name": "setting_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)

    response = client.put("/api/strategies/setting_demo/setting", json={
        "setting": {"top_k": 10}
    }, headers=headers)
    assert response.status_code == 200

    response = client.get("/api/strategies/setting_demo", headers=headers)
    assert response.json()["setting"]["top_k"] == 10

    response = client.post("/api/strategies/setting_demo/validate", json={
        "setting": {"unknown_param": 1}
    }, headers=headers)
    assert response.status_code == 400

    client.delete("/api/strategies/setting_demo", headers=headers)


def test_strategy_template(client: TestClient, headers: dict[str, str]) -> None:
    """
    The template endpoint must return a valid strategy skeleton.
    """
    response = client.get("/api/strategies/template?name=my_alpha", headers=headers)

    assert response.status_code == 200

    source: str = response.json()["source"]
    assert "AlphaStrategy" in source
    assert "MyAlphaStrategy" in source


def test_strategy_named_like_stdlib_module(client: TestClient, headers: dict[str, str]) -> None:
    """
    A strategy named test must not be shadowed by the stdlib test package.
    """
    source: str = STRATEGY_SOURCE.replace("DemoStrategy", "TestStrategy")

    response = client.post("/api/strategies", json={
        "name": "test",
        "source": source
    }, headers=headers)
    assert response.status_code == 200, response.text

    response = client.get("/api/strategies/test/parameters", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["top_k"]["type"] == "int"

    client.delete("/api/strategies/test", headers=headers)


def test_trading_endpoints(client: TestClient, headers: dict[str, str]) -> None:
    """
    The read only trading endpoints must answer with the expected shape.
    """
    response = client.get("/api/trading/gateways", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    response = client.get("/api/trading/exchanges", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    response = client.get("/api/trading/contracts", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    for channel in ["tick", "order", "trade", "position", "account", "quote"]:
        response = client.get(f"/api/trading/snapshot/{channel}", headers=headers)
        assert response.status_code == 200, channel
        assert isinstance(response.json(), list), channel


def test_monitor_columns(client: TestClient, headers: dict[str, str]) -> None:
    """
    The column metadata must match the desktop monitor definitions.
    """
    response = client.get("/api/trading/columns/order", headers=headers)

    assert response.status_code == 200

    data: dict[str, Any] = response.json()
    assert data["data_key"] == "vt_orderid"

    fields: list[str] = [column["field"] for column in data["columns"]]
    assert fields == [
        "orderid", "reference", "symbol", "exchange", "type", "direction",
        "offset", "price", "volume", "traded", "status", "datetime", "gateway_name"
    ]

    response = client.get("/api/trading/columns/trade", headers=headers)
    data = response.json()
    assert data["data_key"] == ""
    assert data["columns"][0]["display"] == "成交号"

    response = client.get("/api/trading/columns/active_order", headers=headers)
    assert response.status_code == 200

    active: dict[str, Any] = response.json()
    assert active["data_key"] == "vt_orderid"
    assert [column["field"] for column in active["columns"]] == fields


def test_trading_disconnect_and_contract_filter(
    client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Disconnecting a missing gateway must fail cleanly, and contracts are filterable.
    """
    from vnpy.web.core.config import WebConfig
    from vnpy.web.routers import trading_router

    disabled: WebConfig = WebConfig(trading_enabled=False)
    monkeypatch.setattr(trading_router, "get_config", lambda: disabled)
    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "MissingGateway"
    }, headers=headers)
    assert response.status_code == 403

    enabled: WebConfig = WebConfig(trading_enabled=True)
    monkeypatch.setattr(trading_router, "get_config", lambda: enabled)
    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "MissingGateway"
    }, headers=headers)
    assert response.status_code == 400
    assert "找不到网关" in response.json()["detail"]

    response = client.get("/api/trading/contracts?flt=no-such-symbol", headers=headers)
    assert response.status_code == 200
    assert response.json() == []


def test_contract_search_matches_fields_and_reports_digits() -> None:
    """
    Contract search matches vt_symbol, symbol and name, and reports price digits.
    """
    from vnpy.trader.constant import Exchange, Product
    from vnpy.trader.object import ContractData

    from vnpy.web.services import trading_service

    class FakeMainEngine:
        def get_all_contracts(self) -> list[ContractData]:
            return [
                ContractData(
                    symbol="600000",
                    exchange=Exchange.SSE,
                    name="浦发银行",
                    product=Product.EQUITY,
                    pricetick=0.01,
                    size=100,
                    gateway_name="TEST"
                ),
                ContractData(
                    symbol="IF2401",
                    exchange=Exchange.CFFEX,
                    name="沪深300期货",
                    product=Product.FUTURES,
                    pricetick=0.2,
                    size=300,
                    gateway_name="TEST"
                )
            ]

    engine: Any = FakeMainEngine()

    all_contracts: list[dict[str, Any]] = trading_service.get_contracts(engine)
    assert len(all_contracts) == 2
    assert all("price_digits" in item for item in all_contracts)

    by_name: list[dict[str, Any]] = trading_service.get_contracts(engine, "浦发")
    assert [item["vt_symbol"] for item in by_name] == ["600000.SSE"]
    assert by_name[0]["price_digits"] == 2

    by_symbol: list[dict[str, Any]] = trading_service.get_contracts(engine, "if2401")
    assert [item["vt_symbol"] for item in by_symbol] == ["IF2401.CFFEX"]
    assert by_symbol[0]["price_digits"] == 1


def test_strategy_import(client: TestClient, headers: dict[str, str]) -> None:
    """
    Importing an existing strategy must pass the same AST safety checks.
    """
    response = client.post("/api/strategies/import", json={
        "name": "imported_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["class_name"] == "DemoStrategy"

    response = client.post("/api/strategies/import", json={
        "name": "imported_unsafe",
        "source": "import os\n" + STRATEGY_SOURCE
    }, headers=headers)
    assert response.status_code == 400

    client.delete("/api/strategies/imported_demo", headers=headers)


def test_backtest_run_endpoints(client: TestClient, headers: dict[str, str]) -> None:
    """
    The backtest record endpoints must answer with the expected shape.
    """
    response = client.get("/api/backtests/runs", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    response = client.get("/api/backtests/runs/missing-run", headers=headers)
    assert response.status_code == 404

    response = client.get("/api/backtests/tasks", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_lab_endpoints(client: TestClient, headers: dict[str, str]) -> None:
    """
    The lab endpoints must answer with the expected shape.
    """
    response = client.get("/api/lab/signals", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    response = client.get("/api/lab/bars", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

    response = client.get("/api/lab/contracts", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), dict)


def test_settings_endpoints(client: TestClient, headers: dict[str, str]) -> None:
    """
    The settings must be grouped by their prefix.
    """
    response = client.get("/api/settings", headers=headers)

    assert response.status_code == 200

    groups: dict[str, Any] = response.json()
    assert "font" in groups
    assert "log" in groups
    assert "email" in groups
    assert "datafeed" in groups
    assert "database" in groups
    assert "wechat" in groups

    assert groups["wechat"]["wechat.base_url"]["value"] == "https://ilinkai.weixin.qq.com"
    assert groups["database"]["database.name"]["type"] == "str"
    assert groups["log"]["log.active"]["type"] == "bool"


def test_settings_update(client: TestClient, headers: dict[str, str]) -> None:
    """
    The settings must be savable.
    """
    response = client.put("/api/settings", json={
        "settings": {
            "datafeed.name": {"value": "rqdata", "type": "str"}
        }
    }, headers=headers)

    assert response.status_code == 200

    response = client.get("/api/settings", headers=headers)
    assert response.json()["datafeed"]["datafeed.name"]["value"] == "rqdata"


def test_connection_test_endpoints(client: TestClient, headers: dict[str, str]) -> None:
    """
    The connection tests must answer with a result instead of raising.
    """
    for name in ["datafeed", "database", "email"]:
        response = client.post(f"/api/settings/test/{name}", headers=headers)

        assert response.status_code == 200, name
        assert "ok" in response.json(), name
        assert "message" in response.json(), name


def test_lab_data_management(client: TestClient, headers: dict[str, str]) -> None:
    """
    The lab data must be importable, viewable, exportable and deletable.
    """
    content: str = (
        "datetime,open,high,low,close,volume,turnover,open_interest\n"
        "2020-01-02 00:00:00,10,11,9,10.5,1000,10500,0\n"
        "2020-01-03 00:00:00,10.5,12,10,11.5,1200,13200,0\n"
    )

    response = client.post(
        "/api/lab/bars/600000.SSE/import",
        params={"lab_name": "default", "interval": "d"},
        files={"file": ("bars.csv", content.encode("UTF-8"), "text/csv")},
        headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["count"] == 2

    response = client.get(
        "/api/lab/overview",
        params={"lab_name": "default"},
        headers=headers
    )
    assert response.status_code == 200

    rows: list[dict[str, Any]] = response.json()
    row: dict[str, Any] = next(
        item for item in rows
        if item["vt_symbol"] == "600000.SSE" and item["interval"] == "d"
    )
    assert row["count"] == 2
    assert row["start"].startswith("2020-01-02")
    assert row["end"].startswith("2020-01-03")

    response = client.get(
        "/api/lab/bars/600000.SSE/export",
        params={"lab_name": "default", "interval": "d"},
        headers=headers
    )
    assert response.status_code == 200
    assert response.text.splitlines()[0] == (
        "symbol,exchange,datetime,open,high,low,close,volume,turnover,open_interest"
    )
    assert "600000,SSE,2020-01-02 00:00:00" in response.text

    response = client.delete(
        "/api/lab/bars/600000.SSE",
        params={"lab_name": "default", "interval": "d"},
        headers=headers
    )
    assert response.status_code == 200

    response = client.get(
        "/api/lab/bars",
        params={"lab_name": "default", "interval": "d"},
        headers=headers
    )
    assert "600000.SSE" not in response.json()


def test_lab_rejects_invalid_names(client: TestClient, headers: dict[str, str]) -> None:
    """
    A lab name or a vt_symbol must never escape the user directory.
    """
    response = client.get(
        "/api/lab/bars",
        params={"lab_name": "../shared"},
        headers=headers
    )
    assert response.status_code == 400

    response = client.get(
        "/api/lab/bars/600000/export",
        params={"lab_name": "default", "interval": "d"},
        headers=headers
    )
    assert response.status_code == 400

    response = client.post(
        "/api/lab/contracts",
        json={"vt_symbol": "../evil.SSE"},
        params={"lab_name": "default"},
        headers=headers
    )
    assert response.status_code == 400
