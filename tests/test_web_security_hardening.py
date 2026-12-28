"""
Tests of the role checks, trading audit and token secret of the web service.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.web.core import paths as web_paths
from vnpy.web.core.app import create_app
from vnpy.web.core.config import (
    DEFAULT_SECRET_PLACEHOLDERS,
    WebConfig,
    get_config
)
from vnpy.web.core.runtime import Runtime, set_runtime


STRATEGY_SOURCE: str = '''"""
Demo strategy for the security hardening test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class HardeningStrategy(AlphaStrategy):
    """Demo strategy"""

    top_k: int = 5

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


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    """
    Create a test client with an isolated data root.
    """
    config: WebConfig = WebConfig(
        data_root=tmp_path,
        token_secret="hardening-test-secret",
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


def register_and_login(
    client: TestClient,
    username: str,
    password: str = "test-password"
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Register a user, log in and return the headers and the profile.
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

    headers: dict[str, str] = {
        "Authorization": f"Bearer {response.json()['token']}"
    }
    return headers, profile


def test_first_user_is_admin_and_viewer_is_read_only(
    client: TestClient
) -> None:
    """
    The first account bootstraps the admin role, and a viewer may only read.
    """
    admin_headers, admin = register_and_login(client, "root")
    assert admin["role"] == "admin"

    trader_headers, trader = register_and_login(client, "trader1")
    assert trader["role"] == "trader"

    profile: dict = web_paths.load_user_profile(trader["user_id"])
    profile["role"] = "viewer"
    web_paths.save_user_profile(trader["user_id"], profile)

    response = client.get("/api/auth/me", headers=trader_headers)
    assert response.status_code == 200
    assert response.json()["role"] == "viewer"

    response = client.post("/api/strategies", json={
        "name": "viewer_demo",
        "source": STRATEGY_SOURCE
    }, headers=trader_headers)
    assert response.status_code == 403
    assert "只读角色" in response.json()["detail"]

    response = client.put("/api/settings", json={"settings": {}}, headers=trader_headers)
    assert response.status_code == 403

    response = client.post("/api/trading/order", json={
        "symbol": "600000",
        "exchange": "SSE",
        "direction": "多",
        "type": "限价",
        "volume": 100,
        "price": 10,
        "offset": "",
        "gateway_name": "CTP"
    }, headers=trader_headers)
    assert response.status_code == 403
    assert "只读角色" in response.json()["detail"]

    # Read only endpoints stay available
    response = client.get("/api/strategies", headers=trader_headers)
    assert response.status_code == 200

    response = client.get("/api/trading/audit", headers=trader_headers)
    assert response.status_code == 403

    # The admin can still read and write
    response = client.put("/api/settings", json={"settings": {}}, headers=admin_headers)
    assert response.status_code == 200


def test_password_decode_endpoint_is_removed(client: TestClient) -> None:
    """
    The unauthenticated password decode endpoint must not exist anymore.
    """
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "/api/auth/decode" not in response.json()["paths"]


def test_trading_operations_are_audited(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Failed trading operations are recorded with the operator and the reason.
    """
    from vnpy.web.routers import trading_router

    enabled: WebConfig = WebConfig(trading_enabled=True)
    monkeypatch.setattr(trading_router, "get_config", lambda: enabled)

    headers, admin = register_and_login(client, "root")

    response = client.post("/api/trading/disconnect", json={
        "gateway_name": "MissingGateway"
    }, headers=headers)
    assert response.status_code == 400

    response = client.post("/api/trading/gateways/NO_SUCH_GATEWAY/add", headers=headers)
    assert response.status_code == 400

    response = client.get("/api/trading/audit", headers=headers)
    assert response.status_code == 200

    events: list[dict[str, Any]] = response.json()
    actions: set[tuple[str, bool]] = {
        (event["action"], event["success"]) for event in events
    }
    assert ("gateway_disconnect", False) in actions
    assert ("gateway_add", False) in actions

    disconnect_event: dict[str, Any] = next(
        event for event in events
        if event["action"] == "gateway_disconnect"
    )
    assert disconnect_event["user_id"] == admin["user_id"]
    assert disconnect_event["gateway_name"] == "MissingGateway"
    assert "找不到网关" in disconnect_event["error"]


def test_audit_never_stores_gateway_credentials(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    The connection setting of a gateway holds credentials and is not logged.
    """
    from vnpy.web.routers import trading_router

    enabled: WebConfig = WebConfig(trading_enabled=True)
    monkeypatch.setattr(trading_router, "get_config", lambda: enabled)

    headers, _ = register_and_login(client, "root")
    secret: str = "super-secret-password"

    response = client.post("/api/trading/connect", json={
        "gateway_name": "CTP",
        "setting": {"密码": secret}
    }, headers=headers)
    assert response.status_code == 400

    response = client.get("/api/trading/audit", headers=headers)
    assert response.status_code == 200

    events: list[dict[str, Any]] = response.json()
    assert any(event["action"] == "gateway_connect" for event in events)
    assert secret not in json.dumps(events, ensure_ascii=False)


def test_token_secret_never_uses_placeholder(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    A missing or placeholder secret falls back to a random key, never a
    publicly known default.
    """
    monkeypatch.delenv("VNPY_WEB_TOKEN_SECRET", raising=False)
    get_config.cache_clear()

    try:
        config: WebConfig = get_config()
        assert config.token_secret not in DEFAULT_SECRET_PLACEHOLDERS
        assert len(config.token_secret) >= 32

        monkeypatch.setenv("VNPY_WEB_TOKEN_SECRET", "change-me-in-production")
        get_config.cache_clear()
        assert get_config().token_secret not in DEFAULT_SECRET_PLACEHOLDERS

        monkeypatch.setenv("VNPY_WEB_TOKEN_SECRET", "deployment-secret")
        get_config.cache_clear()
        assert get_config().token_secret == "deployment-secret"
    finally:
        get_config.cache_clear()
