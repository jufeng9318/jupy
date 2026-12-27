"""
Tests of the web gateway catalog and connection guide.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime
from vnpy.web.services.gateway_catalog import describe_fields, get_spec
from vnpy.web.services.trading_service import coerce_setting


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    """
    Create a test client with an isolated data root.
    """
    config: WebConfig = WebConfig(
        data_root=tmp_path,
        token_secret="gateway-catalog-secret",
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


@pytest.fixture()
def headers(client: TestClient) -> dict[str, str]:
    """
    Register and log in a test user.
    """
    client.post("/api/auth/register", json={
        "username": "gateway_user",
        "password": "gateway_pass"
    })
    response = client.post("/api/auth/login", json={
        "username": "gateway_user",
        "password": "gateway_pass"
    })
    token: str = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_gateway_catalog_lists_ctp_and_hts(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    The catalog must expose CTP, HTS and their connection guides.
    """
    response = client.get("/api/trading/gateway-catalog", headers=headers)
    assert response.status_code == 200

    rows: list[dict[str, Any]] = response.json()
    names: list[str] = [row["name"] for row in rows]
    assert "CTP" in names
    assert "HTS" in names
    assert "XTP" in names

    ctp: dict[str, Any] = next(row for row in rows if row["name"] == "CTP")
    assert ctp["package"] == "vnpy_ctp"
    assert ctp["install_command"] == "pip install vnpy_ctp"
    assert "用户名" in [field["name"] for field in ctp["fields"]]
    assert "SimNow" in ctp["account_hint"]

    hts: dict[str, Any] = next(row for row in rows if row["name"] == "HTS")
    assert hts["package"] == "vnpy_hts"
    assert hts["platforms"] == ["Windows"]
    protocol: dict[str, Any] = next(field for field in hts["fields"] if field["name"] == "行情协议")
    assert protocol["type"] == "list"
    assert protocol["options"] == ["TCP", "UDP"]


def test_gateway_form_for_unregistered_ctp(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    An unregistered gateway still returns the connection form.
    """
    response = client.get("/api/trading/gateways/CTP/form", headers=headers)
    assert response.status_code == 200

    form: dict[str, Any] = response.json()
    assert form["name"] == "CTP"
    assert form["registered"] is False
    assert form["connect_file"] == "connect_ctp.json"
    assert "密码" in form["setting"]
    password: dict[str, Any] = next(field for field in form["fields"] if field["name"] == "密码")
    assert password["secret"] is True


def test_connect_unregistered_gateway_fails(
    client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Connecting a gateway that is not loaded must fail with a clear message.
    """
    from vnpy.web.routers import trading_router

    enabled: WebConfig = WebConfig(trading_enabled=True)
    monkeypatch.setattr(trading_router, "get_config", lambda: enabled)

    response = client.post("/api/trading/connect", json={
        "gateway_name": "CTP",
        "setting": {"用户名": "000001"}
    }, headers=headers)
    assert response.status_code == 400
    assert "尚未添加" in response.json()["detail"]


def test_add_unknown_gateway_fails(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    Adding an unknown gateway must be rejected.
    """
    response = client.post("/api/trading/gateways/NO_SUCH_GATEWAY/add", headers=headers)
    assert response.status_code == 400
    assert "找不到接口" in response.json()["detail"]


def test_add_gateway_installs_missing_package(
    client: TestClient,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Adding a missing gateway should install the catalog package and then load it.
    """
    from vnpy.web.core.runtime import get_runtime

    installed: list[str] = []

    def fake_install(package: str, timeout: int = 600) -> None:
        installed.append(package)

    def fake_load(spec: Any) -> type:
        raise ValueError(f"模拟加载{spec.name}失败")

    monkeypatch.setattr("vnpy.web.services.gateway_catalog.package_installed", lambda package: False)
    monkeypatch.setattr("vnpy.web.services.gateway_catalog.install_gateway_package", fake_install)
    monkeypatch.setattr("vnpy.web.services.gateway_catalog.load_gateway_class_or_raise", fake_load)

    response = client.post("/api/trading/gateways/CTP/add", headers=headers)
    assert response.status_code == 400
    assert installed == ["vnpy_ctp"]
    assert "模拟加载CTP失败" in response.json()["detail"]
    assert "CTP" not in get_runtime().main_engine.gateways


def test_unknown_gateway_form_returns_404(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    An unknown gateway name must be rejected.
    """
    response = client.get("/api/trading/gateways/NO_SUCH_GATEWAY/form", headers=headers)
    assert response.status_code == 404
    assert "找不到接口" in response.json()["detail"]


def test_describe_fields_and_coerce_setting() -> None:
    """
    List fields keep their options, and submitted values recover gateway types.
    """
    spec = get_spec("HTS")
    assert spec is not None

    fields: list[dict[str, Any]] = describe_fields(spec.fields, {"行情协议": "UDP"})
    protocol: dict[str, Any] = next(field for field in fields if field["name"] == "行情协议")
    assert protocol["value"] == "UDP"

    coerced: dict[str, Any] = coerce_setting(
        {"客户号": 1, "行情端口": 0, "账号": ""},
        {"客户号": "7", "行情端口": "12", "账号": "demo"}
    )
    assert coerced == {"客户号": 7, "行情端口": 12, "账号": "demo"}
