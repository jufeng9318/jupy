"""
Tests of the strategy lifecycle: handoff, promotion, monitoring and operations.
"""

import hashlib
import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from vnpy.alpha.lab import AlphaLab
from vnpy.strategy_manager.engine import compute_data_fingerprint
from vnpy.trader.constant import Direction, Exchange, Offset, OrderType
from vnpy.trader.object import OrderRequest
from vnpy.web.bridge.hub import Subscriber
from vnpy.web.core import paths as web_paths
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, get_runtime, set_runtime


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

LIMIT_BUY_SOURCE: str = '''"""
Pending limit buy live strategy for tests.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class LimitBuyStrategy(AlphaStrategy):
    """Limit buy strategy"""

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
            self.buy(vt_symbol, bar.close_price * 0.95, self.volume)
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
        token_secret="strategy-lifecycle-secret",
        trading_enabled=False,
        strategy_run_monitor_interval=3600.0,
        gateway_monitor_interval=0.0,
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
    password: str = "lifecycle-password"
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


def set_role(user_id: str, role: str) -> None:
    """
    Change the role persisted for a user.
    """
    profile: dict[str, Any] = web_paths.load_user_profile(user_id)
    profile["role"] = role
    web_paths.save_user_profile(user_id, profile)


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


def connect_paper(
    client: TestClient,
    headers: dict[str, str]
) -> None:
    """
    Connect the paper gateway through the web API.
    """
    response = client.post("/api/trading/connect", json={
        "gateway_name": "PAPER",
        "setting": {"初始资金": 100000.0, "手续费率": 0.001}
    }, headers=headers)
    assert response.status_code == 200, response.text


def api_create_run(
    client: TestClient,
    headers: dict[str, str],
    **overrides: Any
) -> dict[str, Any]:
    """
    Create a strategy run through the web API.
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
    return cast(dict[str, Any], response.json())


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
    return cast(dict[str, Any], response.json())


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
        time.sleep(0.05)
        snapshot = get_run(client, headers, run_id)

    raise AssertionError(f"等待策略运行状态超时：{snapshot}")


def seed_backtest(
    user_id: str,
    strategy_name: str = "buy_once",
    *,
    status: str = "success",
    interval: str = "1m",
    vt_symbols: list[str] | None = None,
    setting: dict[str, Any] | None = None,
    stats: dict[str, Any] | None = None
) -> str:
    """
    Seed a backtest record in the recorder of a user.
    """
    runtime: Runtime = get_runtime()
    engine = runtime.get_strategy_engine(user_id)
    symbols: list[str] = list(vt_symbols or ["600000.SSE"])
    lab_path: Path = web_paths.get_user_lab_path(user_id, "default")
    lab: AlphaLab = AlphaLab(str(lab_path))

    for vt_symbol in symbols:
        lab.add_contract_setting(vt_symbol, 0.0003, 0.0003, 1.0, 0.01)

    source: str = engine.read_source(strategy_name)
    data_hash: str = compute_data_fingerprint(lab, symbols, interval != "d")
    meta: dict[str, Any] = {
        "strategy_name": strategy_name,
        "strategy_class": "BuyOnceStrategy",
        "lab_path": str(lab_path),
        "lab_name": "default",
        "signal_name": "",
        "vt_symbols": symbols,
        "interval": interval,
        "start": "2026-01-01T00:00:00",
        "end": "2026-01-02T00:00:00",
        "capital": 100000.0,
        "risk_free": 0.0,
        "annual_days": 240,
        "setting": dict(setting if setting is not None else {"volume": 100}),
        "benchmark_symbol": "",
        "optimization_id": "",
        "source": source,
        "source_hash": hashlib.sha1(source.encode("utf-8")).hexdigest(),
        "data_hash": data_hash,
    }

    recorder = engine.recorder
    run_id: str = recorder.generate_run_id()
    recorder.start_run(run_id, meta)
    recorder.finish_run(
        run_id,
        stats=dict(stats if stats is not None else {
            "total_return": 12.5,
            "sharpe_ratio": 1.2,
            "max_ddpercent": -8.0,
        }),
        status=status,
    )
    return run_id


def start_run_with_trade(
    client: TestClient,
    headers: dict[str, str],
    **overrides: Any
) -> tuple[str, dict[str, Any]]:
    """
    Create, start and trade a buy_once run on the paper gateway.
    """
    risk: dict[str, Any] = {
        "max_order_volume": 100,
        "max_position": 1000,
        "max_daily_loss": 5000,
        "max_orders_per_minute": 10,
    }
    if "risk" in overrides:
        risk = overrides.pop("risk")

    run: dict[str, Any] = api_create_run(client, headers, risk=risk, **overrides)
    run_id: str = run["run_id"]
    connect_paper(client, headers)

    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 9.8)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)

    detail: dict[str, Any] = wait_run(
        client,
        headers,
        run_id,
        lambda item: item["trade_count"] == 1 and item["bars_processed"] == 1,
    )
    return run_id, detail


def submit_paper_order(
    symbol: str,
    exchange: Exchange,
    direction: Direction,
    offset: Offset,
    volume: float,
    price: float
) -> str:
    """
    Submit a manual paper order directly through the main engine.
    """
    runtime: Runtime = get_runtime()
    request: OrderRequest = OrderRequest(
        symbol=symbol,
        exchange=exchange,
        direction=direction,
        type=OrderType.LIMIT,
        volume=volume,
        price=price,
        offset=offset,
        reference="manual",
    )
    return runtime.main_engine.send_order(request, "PAPER")


# ----------------------------------------------------------------------
# Backtest handoff
# ----------------------------------------------------------------------


def test_backtest_handoff_traceability_and_guards(
    client: TestClient,
    tmp_path: Path
) -> None:
    """
    A successful backtest record can seed a traceable run and is protected.
    """
    headers, profile = register_and_login(client, "handoff_user")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)

    bt_id: str = seed_backtest(user_id)
    failed_id: str = seed_backtest(user_id, status="failed")
    daily_id: str = seed_backtest(user_id, interval="d")

    other_headers, other_profile = register_and_login(client, "handoff_other")
    other_id: str = other_profile["user_id"]
    create_strategy(client, other_headers, "buy_once", BUY_ONCE_SOURCE)
    other_bt_id: str = seed_backtest(other_id)

    risk: dict[str, Any] = {
        "max_order_volume": 100,
        "max_position": 1000,
        "max_daily_loss": 5000,
        "max_orders_per_minute": 10,
    }
    payload: dict[str, Any] = {
        "backtest_run_id": bt_id,
        "risk": risk,
    }

    runtime: Runtime = get_runtime()
    recorder = runtime.get_strategy_engine(user_id).recorder
    meta_path: Path = recorder.get_run_dir(bt_id).joinpath("meta.json")
    index_path: Path = recorder.runs_path.joinpath("index.json")
    meta_before: bytes = meta_path.read_bytes()
    index_before: bytes = index_path.read_bytes()

    response = client.post(
        "/api/strategy-runs/from-backtest",
        json=payload,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    run: dict[str, Any] = response.json()
    run_id: str = run["run_id"]
    assert run["status"] == "created"
    assert run["strategy_name"] == "buy_once"
    assert run["vt_symbols"] == ["600000.SSE"]
    assert run["setting"] == {"volume": 100}
    origin: dict[str, Any] = run["origin"]
    assert origin["backtest_run_id"] == bt_id
    assert len(origin["source_hash"]) == 40
    assert origin["data_hash"]
    assert origin["source_mismatch"] is False
    assert run["source_drift"] is False
    assert run["current_source_hash"] == origin["source_hash"]

    # Archive stays byte identical after handoff
    assert meta_path.read_bytes() == meta_before
    assert index_path.read_bytes() == index_before

    # Backtest detail lists the linked run
    response = client.get(f"/api/backtests/runs/{bt_id}", headers=headers)
    assert response.status_code == 200, response.text
    detail: dict[str, Any] = response.json()
    assert any(
        item["run_id"] == run_id for item in detail["strategy_runs"]
    )

    # Non successful, daily and cross user records are rejected
    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={**payload, "backtest_run_id": failed_id},
        headers=headers,
    )
    assert response.status_code == 400, response.text

    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={**payload, "backtest_run_id": daily_id},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert "1m" in response.json()["detail"]

    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={**payload, "backtest_run_id": other_bt_id},
        headers=headers,
    )
    assert response.status_code == 404, response.text

    # Viewer role is rejected
    set_role(user_id, "viewer")
    response = client.post(
        "/api/strategy-runs/from-backtest",
        json=payload,
        headers=headers,
    )
    assert response.status_code == 403, response.text
    set_role(user_id, "admin")

    # Referenced backtest record cannot be deleted
    response = client.delete(f"/api/backtests/runs/{bt_id}", headers=headers)
    assert response.status_code == 400, response.text
    assert run_id in response.json()["detail"]
    assert meta_path.exists()

    # Deleting the run removes the reference and keeps the archive intact
    response = client.delete(f"/api/strategy-runs/{run_id}", headers=headers)
    assert response.status_code == 200, response.text

    response = client.get(f"/api/backtests/runs/{bt_id}", headers=headers)
    assert response.json()["strategy_runs"] == []
    assert meta_path.read_bytes() == meta_before
    assert index_path.read_bytes() == index_before

    response = client.delete(f"/api/backtests/runs/{bt_id}", headers=headers)
    assert response.status_code == 200, response.text


def test_backtest_handoff_validation_and_source_mismatch(
    client: TestClient,
    tmp_path: Path
) -> None:
    """
    Handoff validates configuration safety and source consistency.
    """
    headers, profile = register_and_login(client, "handoff_validate")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    bt_id: str = seed_backtest(user_id)

    risk: dict[str, Any] = {"max_position": 1000, "max_daily_loss": 5000}

    # Unknown parameter is rejected
    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={"backtest_run_id": bt_id, "risk": risk, "setting": {"nope": 1}},
        headers=headers,
    )
    assert response.status_code == 400, response.text

    # Missing contract settings are rejected
    recorder = get_runtime().get_strategy_engine(user_id).recorder
    contract_path: Path = web_paths.get_user_lab_path(
        user_id, "default"
    ).joinpath("contract.json")
    contract_backup: str = contract_path.read_text(encoding="UTF-8")
    contract_path.unlink()
    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={"backtest_run_id": bt_id, "risk": risk},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert "合约参数" in response.json()["detail"]
    contract_path.write_text(contract_backup, encoding="UTF-8")

    # Empty setting override still merges registry defaults
    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={"backtest_run_id": bt_id, "risk": risk, "setting": {}},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["setting"] == {"volume": 100}

    # Missing signal is rejected
    response = client.post(
        "/api/strategy-runs",
        json={
            "strategy_name": "buy_once",
            "vt_symbols": ["600000.SSE"],
            "interval": "1m",
            "signal_name": "missing_signal",
            "setting": {"volume": 100},
            "risk": risk,
        },
        headers=headers,
    )
    assert response.status_code == 400, response.text

    # Source mismatch is rejected by default and allowed when overridden
    original_source: str = get_runtime().get_strategy_engine(
        user_id
    ).read_source("buy_once")
    changed_source: str = original_source + "\n# changed\n"
    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": changed_source},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={"backtest_run_id": bt_id, "risk": risk},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    detail_text: str = response.json()["detail"]
    assert "不一致" in detail_text
    assert hashlib.sha1(changed_source.encode("utf-8")).hexdigest() in detail_text

    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={
            "backtest_run_id": bt_id,
            "risk": risk,
            "ignore_source_mismatch": True,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    overridden: dict[str, Any] = response.json()
    assert overridden["origin"]["source_mismatch"] is True
    assert overridden["origin"]["source_hash"] != overridden["current_source_hash"]
    assert overridden["source_drift"] is True

    # The blue print save keeps the run requirement of archived backtest intact
    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": original_source},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    archived_meta: dict[str, Any] | None = recorder.load_run(bt_id)
    assert archived_meta is not None
    assert archived_meta["status"] == "success"


# ----------------------------------------------------------------------
# Promotion readiness
# ----------------------------------------------------------------------


def test_promotion_checks_records_and_links(
    client: TestClient
) -> None:
    """
    Promotion checks evaluate a candidate and persist immutable records.
    """
    headers, profile = register_and_login(client, "promotion_ok")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    bt_id: str = seed_backtest(user_id)
    run_id, _ = start_run_with_trade(client, headers)

    base_payload: dict[str, Any] = {
        "strategy_name": "buy_once",
        "backtest_run_id": bt_id,
        "candidate_run_id": run_id,
        "target": "paper",
        "gateway_name": "",
    }

    response = client.post(
        "/api/promotions/checks", json=base_payload, headers=headers
    )
    assert response.status_code == 200, response.text
    evaluation: dict[str, Any] = response.json()
    statuses: dict[str, str] = {
        item["id"]: item["status"] for item in evaluation["checks"]
    }
    assert evaluation["ready"] is True
    assert evaluation["fail_count"] == 0
    assert statuses["backtest_status"] == "pass"
    assert statuses["source_safety"] == "pass"
    assert statuses["source_consistency"] == "pass"
    assert statuses["data_consistency"] == "pass"
    assert statuses["run_config_match"] == "pass"
    assert statuses["run_activity"] == "pass"
    assert statuses["run_reconciliation"] == "pass"
    assert statuses["run_risk_limits"] == "pass"
    assert not any(item_id.startswith("live_") for item_id in statuses)
    fingerprint: str = evaluation["fingerprint"]

    # Data fingerprint change is a warning but does not block readiness
    data_file: Path = AlphaLab(
        str(web_paths.get_user_lab_path(user_id, "default"))
    ).minute_path.joinpath("600000.SSE.parquet")
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_bytes(b"changed")
    response = client.post(
        "/api/promotions/checks", json=base_payload, headers=headers
    )
    assert response.status_code == 200, response.text
    warn_eval: dict[str, Any] = response.json()
    warn_statuses: dict[str, str] = {
        item["id"]: item["status"] for item in warn_eval["checks"]
    }
    assert warn_statuses["data_consistency"] == "warn"
    assert warn_eval["ready"] is True
    assert warn_eval["fingerprint"] != fingerprint
    data_file.unlink()

    # Save a promote record
    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "promote",
        "note": "模拟盘验证通过",
        "fingerprint": fingerprint,
    }, headers=headers)
    assert response.status_code == 200, response.text
    record: dict[str, Any] = response.json()
    promotion_id: str = record["promotion_id"]
    assert record["decision"] == "promote"
    assert record["override"]["used"] is False
    assert record["operator"] == user_id
    assert record["checks"]

    # List, filter and detail
    response = client.get(
        "/api/promotions",
        params={"strategy_name": "buy_once"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert [item["promotion_id"] for item in response.json()] == [promotion_id]

    response = client.get(
        "/api/promotions",
        params={"backtest_run_id": bt_id, "candidate_run_id": run_id},
        headers=headers,
    )
    assert len(response.json()) == 1

    response = client.get(f"/api/promotions/{promotion_id}", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["promotion_id"] == promotion_id

    response = client.put(
        f"/api/promotions/{promotion_id}", json={"note": "x"}, headers=headers
    )
    assert response.status_code == 405

    # Linked details expose the latest promotion summary
    response = client.get(f"/api/backtests/runs/{bt_id}", headers=headers)
    assert response.json()["latest_promotion"]["promotion_id"] == promotion_id
    detail: dict[str, Any] = get_run(client, headers, run_id)
    assert detail["latest_promotion"]["promotion_id"] == promotion_id
    assert detail["latest_promotion"]["decision"] == "promote"

    # Stale fingerprint is rejected with 409
    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": BUY_ONCE_SOURCE + "\n# changed\n"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "defer",
        "note": "",
        "fingerprint": fingerprint,
    }, headers=headers)
    assert response.status_code == 409, response.text
    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": BUY_ONCE_SOURCE},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    # Other users cannot see the record
    other_headers, _ = register_and_login(client, "promotion_other")
    response = client.get(
        "/api/promotions", headers=other_headers
    )
    assert response.status_code == 200
    assert response.json() == []
    response = client.get(
        f"/api/promotions/{promotion_id}", headers=other_headers
    )
    assert response.status_code == 404


def test_promotion_thresholds_permissions_and_live_checks(
    client: TestClient
) -> None:
    """
    Thresholds, failure decisions, overrides and live environment checks.
    """
    headers, profile = register_and_login(client, "promotion_rules")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    bt_id: str = seed_backtest(user_id)
    run_id, _ = start_run_with_trade(client, headers)

    base_payload: dict[str, Any] = {
        "strategy_name": "buy_once",
        "backtest_run_id": bt_id,
        "candidate_run_id": run_id,
        "target": "paper",
        "gateway_name": "",
    }
    runtime: Runtime = get_runtime()

    # Threshold settings: viewer may read, only operator may write
    response = client.get("/api/promotions/settings", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["min_sharpe_ratio"] is None

    response = client.put(
        "/api/promotions/settings",
        json={
            "min_total_return": 50.0,
            "min_sharpe_ratio": 999.0,
            "max_drawdown_percent": 5.0,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["min_sharpe_ratio"] == 999.0

    set_role(user_id, "viewer")
    response = client.put(
        "/api/promotions/settings",
        json={"min_sharpe_ratio": 1.0},
        headers=headers,
    )
    assert response.status_code == 403, response.text
    response = client.post(
        "/api/promotions/checks", json=base_payload, headers=headers
    )
    assert response.status_code == 200, response.text
    viewer_eval: dict[str, Any] = response.json()
    metric_item: dict[str, Any] = next(
        item for item in viewer_eval["checks"]
        if item["id"] == "backtest_metrics"
    )
    assert metric_item["status"] == "fail"
    assert "阈值" in metric_item["message"]
    set_role(user_id, "admin")

    failing_fingerprint: str = viewer_eval["fingerprint"]

    # Failing promote without override is rejected
    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "promote",
        "note": "",
        "fingerprint": failing_fingerprint,
    }, headers=headers)
    assert response.status_code == 400, response.text
    assert "backtest_metrics" in response.json()["detail"]

    # Override requires an admin role and a reason
    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "promote",
        "note": "",
        "fingerprint": failing_fingerprint,
        "override": True,
        "override_reason": "",
    }, headers=headers)
    assert response.status_code == 400, response.text

    set_role(user_id, "trader")
    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "promote",
        "note": "",
        "fingerprint": failing_fingerprint,
    }, headers=headers)
    assert response.status_code == 400, response.text

    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "promote",
        "note": "",
        "fingerprint": failing_fingerprint,
        "override": True,
        "override_reason": "临时放行",
    }, headers=headers)
    assert response.status_code == 403, response.text
    set_role(user_id, "admin")

    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "promote",
        "note": "",
        "fingerprint": failing_fingerprint,
        "override": True,
        "override_reason": "管理员复核放行",
    }, headers=headers)
    assert response.status_code == 200, response.text
    override_record: dict[str, Any] = response.json()
    assert override_record["override"]["used"] is True
    assert override_record["override"]["reason"] == "管理员复核放行"
    assert override_record["override"]["by"] == user_id
    assert "backtest_metrics" in override_record["override"]["waived_checks"]

    # Deviations are accepted without override
    response = client.post("/api/promotions", json={
        **base_payload,
        "decision": "defer",
        "note": "指标未达标，暂缓上线",
        "fingerprint": failing_fingerprint,
    }, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["decision"] == "defer"
    assert response.json()["override"]["used"] is False

    # Clear thresholds restores a clean evaluation
    response = client.put(
        "/api/promotions/settings",
        json={
            "min_total_return": None,
            "min_sharpe_ratio": None,
            "max_drawdown_percent": None,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    response = client.post(
        "/api/promotions/checks", json=base_payload, headers=headers
    )
    assert response.json()["ready"] is True

    # Live target environment checks
    response = client.post(
        "/api/promotions/checks",
        json={**base_payload, "target": "live", "gateway_name": "MISSING"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    live_statuses: dict[str, str] = {
        item["id"]: item["status"] for item in response.json()["checks"]
    }
    assert live_statuses["live_trading_switch"] == "fail"
    assert live_statuses["live_gateway_added"] == "fail"
    assert live_statuses["live_no_halt"] == "pass"

    runtime.config.trading_enabled = True
    runtime.trading_halted = True
    runtime.config.strategy_run_monitor_interval = 3600.0
    response = client.post(
        "/api/promotions/checks",
        json={**base_payload, "target": "live", "gateway_name": "MISSING"},
        headers=headers,
    )
    halted_statuses: dict[str, str] = {
        item["id"]: item["status"] for item in response.json()["checks"]
    }
    assert halted_statuses["live_trading_switch"] == "pass"
    assert halted_statuses["live_no_halt"] == "fail"

    runtime.config.trading_enabled = False
    runtime.trading_halted = False

    # Candidate mismatch, inactivity and missing risk limits
    manual_run: dict[str, Any] = api_create_run(
        client,
        headers,
        vt_symbols=["600000.SSE"],
        setting={"volume": 200},
        risk={},
    )
    bad_payload: dict[str, Any] = {
        **base_payload,
        "candidate_run_id": manual_run["run_id"],
    }
    response = client.post(
        "/api/promotions/checks", json=bad_payload, headers=headers
    )
    assert response.status_code == 200, response.text
    bad_eval: dict[str, Any] = response.json()
    bad_statuses: dict[str, str] = {
        item["id"]: item["status"] for item in bad_eval["checks"]
    }
    assert bad_statuses["run_config_match"] == "fail"
    assert bad_statuses["run_activity"] == "fail"
    assert bad_statuses["run_risk_limits"] == "fail"
    assert bad_eval["ready"] is False

    response = client.post("/api/promotions", json={
        **bad_payload,
        "decision": "defer",
        "note": "",
        "fingerprint": bad_eval["fingerprint"],
    }, headers=headers)
    assert response.status_code == 200, response.text

    response = client.post("/api/promotions", json={
        **bad_payload,
        "decision": "promote",
        "note": "",
        "fingerprint": bad_eval["fingerprint"],
    }, headers=headers)
    assert response.status_code == 400, response.text

    # Failed backtest record fails the status check
    failed_id: str = seed_backtest(user_id, status="failed")
    response = client.post(
        "/api/promotions/checks",
        json={**base_payload, "backtest_run_id": failed_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    failed_statuses: dict[str, str] = {
        item["id"]: item["status"] for item in response.json()["checks"]
    }
    assert failed_statuses["backtest_status"] == "fail"


# ----------------------------------------------------------------------
# Run monitor alerts
# ----------------------------------------------------------------------


def test_monitor_stale_feed_ack_push_and_overview(
    client: TestClient
) -> None:
    """
    Stale feeds raise deduplicated alerts that can be acknowledged and resolved.
    """
    headers, profile = register_and_login(client, "monitor_feed")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    run: dict[str, Any] = api_create_run(client, headers, risk={})
    run_id: str = run["run_id"]
    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    runtime: Runtime = get_runtime()
    runtime.config.run_stale_tick_seconds = 0.05

    owner_subscriber: Subscriber = Subscriber(user_id=user_id)
    other_subscriber: Subscriber = Subscriber(user_id="stranger")
    hub = runtime.hub
    owner_id: int = hub.subscribe(owner_subscriber)
    other_id: int = hub.subscribe(other_subscriber)

    try:
        time.sleep(1.1)
        monitor = runtime.run_monitor
        assert monitor.check_once() == 1

        detail: dict[str, Any] = get_run(client, headers, run_id)
        assert detail["active_alert_count"] == 1
        alert: dict[str, Any] = detail["active_alerts"][0]
        assert alert["kind"] == "stale_feed"
        assert alert["severity"] == "warning"
        assert alert["status"] == "active"
        assert alert["acknowledged"] is False
        alert_id: str = alert["id"]

        # Sustained condition does not duplicate the active alert
        assert monitor.check_once() == 0
        detail = get_run(client, headers, run_id)
        assert detail["active_alert_count"] == 1
        assert sum(
            1 for item in detail["alerts"]
            if item.get("kind") == "stale_feed" and item.get("status") == "active"
        ) == 1

        # Alert delivery is scoped to the owner
        deadline = time.monotonic() + 2.0
        owner_alert: dict[str, Any] | None = None
        while time.monotonic() < deadline and owner_alert is None:
            while not owner_subscriber.queue.empty():
                message: dict[str, Any] = owner_subscriber.queue.get_nowait()
                if (
                    message.get("type") == "strategy_run_alert"
                    and message["data"].get("run_id") == run_id
                    and message["data"].get("id") == alert_id
                ):
                    owner_alert = message
                    break
            if owner_alert is None:
                time.sleep(0.05)
        assert owner_alert is not None
        other_messages: list[dict[str, Any]] = []
        while not other_subscriber.queue.empty():
            other_messages.append(other_subscriber.queue.get_nowait())
        assert not any(
            message.get("type") == "strategy_run_alert"
            for message in other_messages
        )

        # Overview aggregates health
        response = client.get("/api/strategy-runs/overview", headers=headers)
        assert response.status_code == 200, response.text
        overview: dict[str, Any] = response.json()
        item: dict[str, Any] = next(
            row for row in overview["runs"] if row["run_id"] == run_id
        )
        assert item["health"] == "warning"
        assert item["active_alert_count"] == 1
        assert overview["summary"]["total"] == 1

        # Viewer can read overview but cannot acknowledge
        set_role(user_id, "viewer")
        response = client.get("/api/strategy-runs/overview", headers=headers)
        assert response.status_code == 200, response.text
        response = client.post(
            f"/api/strategy-runs/{run_id}/alerts/{alert_id}/ack",
            headers=headers,
        )
        assert response.status_code == 403, response.text
        set_role(user_id, "admin")

        response = client.post(
            f"/api/strategy-runs/{run_id}/alerts/{alert_id}/ack",
            headers=headers,
        )
        assert response.status_code == 200, response.text
        acked: dict[str, Any] = response.json()
        assert acked["acknowledged"] is True
        assert acked["ack_by"] == user_id

        detail = get_run(client, headers, run_id)
        assert detail["active_alerts"][0]["acknowledged"] is True

        # A new tick resolves the alert
        push_tick(client, headers, "2026-01-05T09:01:00", 10.0)
        detail = get_run(client, headers, run_id)
        assert detail["active_alert_count"] == 0
        resolved: dict[str, Any] = detail["monitor_alerts"]["stale_feed"]
        assert resolved["status"] == "resolved"
        assert resolved["resolved_at"]

        # Paused runs do not raise stale feed alerts
        response = client.post(f"/api/strategy-runs/{run_id}/pause", headers=headers)
        assert response.status_code == 200, response.text
        time.sleep(1.1)
        assert monitor.check_once() == 0
        detail = get_run(client, headers, run_id)
        assert detail["active_alert_count"] == 0

        # Error runs enter the overview pending list
        create_strategy(client, headers, "crash_strategy", CRASH_SOURCE)
        crash_run: dict[str, Any] = api_create_run(
            client,
            headers,
            strategy_name="crash_strategy",
            vt_symbols=["600001.SSE"],
            setting={},
            risk={},
        )
        crash_id: str = crash_run["run_id"]
        response = client.post(
            f"/api/strategy-runs/{crash_id}/start", headers=headers
        )
        assert response.status_code == 200, response.text
        push_tick(client, headers, "2026-01-05T09:01:00", 10.0, "600001")
        push_tick(client, headers, "2026-01-05T09:02:00", 10.0, "600001")
        wait_run(
            client,
            headers,
            crash_id,
            lambda snapshot: snapshot["status"] == "error",
        )

        response = client.get("/api/strategy-runs/overview", headers=headers)
        overview = response.json()
        crash_item: dict[str, Any] = next(
            row for row in overview["runs"] if row["run_id"] == crash_id
        )
        assert crash_item["health"] == "error"
        assert "error" in crash_item["pending"]
        assert overview["pending"]["error"] == 1
        assert overview["pending"]["paused"] == 1
        paused_item: dict[str, Any] = next(
            row for row in overview["runs"] if row["run_id"] == run_id
        )
        assert paused_item["health"] == "warning"
        assert "paused" in paused_item["pending"]
    finally:
        hub.unsubscribe(owner_id)
        hub.unsubscribe(other_id)


def test_monitor_stale_order_and_source_drift(
    client: TestClient
) -> None:
    """
    Stale orders and source drift raise and resolve monitor alerts.
    """
    headers, profile = register_and_login(client, "monitor_order")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "limit_buy", LIMIT_BUY_SOURCE)
    run: dict[str, Any] = api_create_run(
        client,
        headers,
        strategy_name="limit_buy",
        risk={},
    )
    run_id: str = run["run_id"]
    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text
    push_tick(client, headers, "2026-01-05T09:01:00", 9.8)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    wait_run(
        client,
        headers,
        run_id,
        lambda snapshot: snapshot["order_count"] == 1
        and snapshot["active_order_count"] == 1,
    )

    runtime: Runtime = get_runtime()
    monitor = runtime.run_monitor
    runtime.config.run_order_stale_seconds = 0.05
    time.sleep(1.1)
    assert monitor.check_once() >= 1

    detail: dict[str, Any] = get_run(client, headers, run_id)
    kinds = {alert["kind"] for alert in detail["active_alerts"]}
    assert "stale_order" in kinds
    stale_alert: dict[str, Any] = next(
        alert for alert in detail["active_alerts"]
        if alert["kind"] == "stale_order"
    )
    assert stale_alert["evidence"]["vt_orderid"]

    # Stopping the run resolves all active monitor alerts
    response = client.post(f"/api/strategy-runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200, response.text
    detail = get_run(client, headers, run_id)
    assert detail["active_alert_count"] == 0
    assert any(
        item.get("kind") == "stale_order" and item.get("status") == "resolved"
        for item in detail["alerts"]
    )

    # Source drift alert and automatic resolution after restoring the source
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    drift_run: dict[str, Any] = api_create_run(
        client,
        headers,
        vt_symbols=["600003.SSE"],
        risk={},
    )
    drift_id: str = drift_run["run_id"]
    response = client.post(
        f"/api/strategy-runs/{drift_id}/start", headers=headers
    )
    assert response.status_code == 200, response.text

    original_source: str = get_runtime().get_strategy_engine(
        user_id
    ).read_source("buy_once")
    changed_source: str = original_source + "\n# drift\n"
    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": changed_source},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert monitor.check_once() >= 1

    detail = get_run(client, headers, drift_id)
    drift_alert: dict[str, Any] = next(
        alert for alert in detail["active_alerts"]
        if alert["kind"] == "source_drift"
    )
    assert drift_alert["evidence"]["current_hash"] != drift_alert["evidence"]["baseline_hash"]
    assert detail["source_drift"] is True

    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": original_source},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert monitor.check_once() >= 1
    detail = get_run(client, headers, drift_id)
    assert detail["active_alert_count"] == 0
    assert detail["monitor_alerts"]["source_drift"]["status"] == "resolved"
    assert detail["source_drift"] is False

    # Without a handoff origin, restarting after a source edit updates the baseline
    response = client.post(f"/api/strategy-runs/{drift_id}/stop", headers=headers)
    assert response.status_code == 200, response.text
    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": original_source + "\n# v2\n"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    response = client.post(
        f"/api/strategy-runs/{drift_id}/start", headers=headers
    )
    assert response.status_code == 200, response.text
    assert monitor.check_once() >= 0
    detail = get_run(client, headers, drift_id)
    assert detail["active_alert_count"] == 0
    assert detail["source_drift"] is False

    response = client.put(
        "/api/strategies/buy_once/source",
        json={"source": original_source},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def test_monitor_reconciliation_diff_resolves(
    client: TestClient
) -> None:
    """
    Reconciliation differences raise a warning and resolve once aligned.
    """
    headers, _ = register_and_login(client, "monitor_recon")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    run_id, _ = start_run_with_trade(client, headers)
    runtime: Runtime = get_runtime()
    monitor = runtime.run_monitor

    submit_paper_order(
        "600000", Exchange.SSE, Direction.LONG, Offset.OPEN, 100, 10.0
    )
    assert monitor.check_once() >= 1
    detail: dict[str, Any] = get_run(client, headers, run_id)
    recon_alert: dict[str, Any] = next(
        alert for alert in detail["active_alerts"]
        if alert["kind"] == "reconciliation_diff"
    )
    assert "共享账户" in recon_alert["message"]
    assert recon_alert["evidence"]["diffs"]

    submit_paper_order(
        "600000", Exchange.SSE, Direction.SHORT, Offset.CLOSE, 100, 10.0
    )
    assert monitor.check_once() >= 1
    detail = get_run(client, headers, run_id)
    assert detail["active_alert_count"] == 0
    assert detail["monitor_alerts"]["reconciliation_diff"]["status"] == "resolved"


def test_monitor_risk_rejection_and_daily_loss(
    client: TestClient
) -> None:
    """
    Risk rejection bursts and approaching daily loss limits raise alerts.
    """
    headers, _ = register_and_login(client, "monitor_risk")
    create_strategy(client, headers, "limit_buy", LIMIT_BUY_SOURCE)
    connect_paper(client, headers)

    # Rejections reach the configured threshold and resolve after the window
    run: dict[str, Any] = api_create_run(
        client,
        headers,
        strategy_name="limit_buy",
        risk={
            "max_order_volume": 50,
            "max_position": 1000,
            "max_daily_loss": 0,
            "max_orders_per_minute": 0,
        },
    )
    run_id: str = run["run_id"]
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text
    push_tick(client, headers, "2026-01-05T09:01:00", 9.8)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:03:00", 10.1)
    push_tick(client, headers, "2026-01-05T09:04:00", 10.2)
    wait_run(
        client,
        headers,
        run_id,
        lambda snapshot: snapshot["risk_rejection_count"] >= 2,
    )

    runtime: Runtime = get_runtime()
    monitor = runtime.run_monitor
    runtime.config.run_reject_threshold = 2
    runtime.config.run_reject_window_seconds = 300.0
    assert monitor.check_once() >= 1

    detail: dict[str, Any] = get_run(client, headers, run_id)
    rejection_alert: dict[str, Any] = next(
        alert for alert in detail["active_alerts"]
        if alert["kind"] == "risk_rejection"
    )
    assert rejection_alert["evidence"]["count"] >= 2
    assert "max_order_volume" in rejection_alert["evidence"]["rules"]
    assert not any(
        alert["kind"] == "daily_loss_warning"
        for alert in detail["active_alerts"]
    )

    runtime.config.run_reject_window_seconds = 0.05
    time.sleep(1.1)
    assert monitor.check_once() >= 1
    detail = get_run(client, headers, run_id)
    assert detail["monitor_alerts"]["risk_rejection"]["status"] == "resolved"
    runtime.config.run_reject_window_seconds = 300.0

    # Daily loss warning raises near the limit and resolves after recovery
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    loss_run: dict[str, Any] = api_create_run(
        client,
        headers,
        vt_symbols=["600001.SSE"],
        setting={"volume": 100},
        risk={
            "max_order_volume": 100,
            "max_position": 1000,
            "max_daily_loss": 1.2,
            "max_orders_per_minute": 0,
        },
    )
    loss_id: str = loss_run["run_id"]
    response = client.post(f"/api/strategy-runs/{loss_id}/start", headers=headers)
    assert response.status_code == 200, response.text
    push_tick(client, headers, "2026-01-05T09:01:00", 9.8, "600001")
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0, "600001")
    wait_run(
        client,
        headers,
        loss_id,
        lambda snapshot: snapshot["trade_count"] == 1,
    )
    assert monitor.check_once() >= 1
    detail = get_run(client, headers, loss_id)
    loss_alert: dict[str, Any] = next(
        alert for alert in detail["active_alerts"]
        if alert["kind"] == "daily_loss_warning"
    )
    assert loss_alert["evidence"]["max_daily_loss"] == 1.2
    assert loss_alert["evidence"]["daily_pnl"] <= -0.96

    push_tick(client, headers, "2026-01-05T09:03:00", 11.0, "600001")
    wait_run(
        client,
        headers,
        loss_id,
        lambda snapshot: snapshot["daily_pnl"] > 0,
    )
    assert monitor.check_once() >= 1
    detail = get_run(client, headers, loss_id)
    assert detail["active_alert_count"] == 0
    assert detail["monitor_alerts"]["daily_loss_warning"]["status"] == "resolved"


def test_monitor_disabled_interval_and_custom_threshold(
    client: TestClient
) -> None:
    """
    A zero monitor interval disables monitoring until re-enabled.
    """
    headers, _ = register_and_login(client, "monitor_off")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    run: dict[str, Any] = api_create_run(client, headers, risk={})
    run_id: str = run["run_id"]
    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    runtime: Runtime = get_runtime()
    runtime.config.run_stale_tick_seconds = 0.05
    runtime.config.strategy_run_monitor_interval = 0.0
    time.sleep(1.1)
    assert runtime.run_monitor.check_once() == 0
    assert get_run(client, headers, run_id)["active_alert_count"] == 0

    runtime.config.strategy_run_monitor_interval = 3600.0
    assert runtime.run_monitor.check_once() == 1
    detail = get_run(client, headers, run_id)
    assert detail["active_alert_count"] == 1
    assert detail["active_alerts"][0]["kind"] == "stale_feed"
    assert detail["active_alerts"][0]["evidence"]["threshold_seconds"] == 0.05


# ----------------------------------------------------------------------
# Run operations
# ----------------------------------------------------------------------


def test_config_update_and_clone(
    client: TestClient
) -> None:
    """
    Created runs can be edited and any run configuration can be cloned.
    """
    headers, profile = register_and_login(client, "ops_config")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    bt_id: str = seed_backtest(user_id)

    response = client.post(
        "/api/strategy-runs/from-backtest",
        json={
            "backtest_run_id": bt_id,
            "risk": {"max_position": 1000, "max_daily_loss": 5000},
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    handoff_run: dict[str, Any] = response.json()
    run_id: str = handoff_run["run_id"]

    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={
            "vt_symbols": ["600000.SSE", "600001.SSE"],
            "interval": "5m",
            "setting": {"volume": 200},
            "risk": {
                "max_order_volume": 200,
                "max_position": 2000,
                "max_daily_loss": 8000,
                "max_orders_per_minute": 5,
            },
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    updated: dict[str, Any] = response.json()
    assert updated["status"] == "created"
    assert updated["interval"] == "5m"
    assert updated["vt_symbols"] == ["600000.SSE", "600001.SSE"]
    assert updated["setting"] == {"volume": 200}
    assert updated["risk"]["max_position"] == 2000
    assert any("配置已更新" in item["message"] for item in updated["logs"])
    assert updated["origin"]["backtest_run_id"] == bt_id

    # Invalid config updates are rejected without side effects
    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={"setting": {"unknown_parameter": 1}},
        headers=headers,
    )
    assert response.status_code == 400, response.text

    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={"interval": "2m"},
        headers=headers,
    )
    assert response.status_code == 400, response.text

    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={"signal_name": "missing_signal"},
        headers=headers,
    )
    assert response.status_code == 400, response.text

    # Viewer and other users cannot edit
    set_role(user_id, "viewer")
    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={"interval": "1m"},
        headers=headers,
    )
    assert response.status_code == 403, response.text
    set_role(user_id, "admin")

    other_headers, _ = register_and_login(client, "ops_config_other")
    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={"interval": "1m"},
        headers=other_headers,
    )
    assert response.status_code == 404, response.text

    # Clone preserves config and origin without runtime state
    response = client.post(
        f"/api/strategy-runs/{run_id}/clone",
        json={"risk": {"max_position": 500, "max_daily_loss": 1000}},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    cloned: dict[str, Any] = response.json()
    assert cloned["run_id"] != run_id
    assert cloned["status"] == "created"
    assert cloned["interval"] == "5m"
    assert cloned["setting"] == {"volume": 200}
    assert cloned["risk"]["max_position"] == 500
    assert cloned["origin"]["backtest_run_id"] == bt_id
    assert cloned["origin"]["cloned_from"] == run_id
    assert cloned["bars_processed"] == 0
    assert cloned["positions"] == []
    assert cloned["trade_count"] == 0
    assert any("复制创建" in item["message"] for item in cloned["logs"])

    # Cloning from a running run leaves the source unchanged
    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text
    response = client.post(
        f"/api/strategy-runs/{run_id}/clone", headers=headers
    )
    assert response.status_code == 200, response.text
    from_running: dict[str, Any] = response.json()
    assert from_running["status"] == "created"
    assert from_running["origin"]["backtest_run_id"] == bt_id
    source_run: dict[str, Any] = get_run(client, headers, run_id)
    assert source_run["status"] == "running"

    # Non created runs cannot be edited
    response = client.put(
        f"/api/strategy-runs/{run_id}/config",
        json={"interval": "1m"},
        headers=headers,
    )
    assert response.status_code == 400, response.text

    # Clone permissions
    set_role(user_id, "viewer")
    response = client.post(
        f"/api/strategy-runs/{run_id}/clone", headers=headers
    )
    assert response.status_code == 403, response.text
    set_role(user_id, "admin")

    response = client.post(
        f"/api/strategy-runs/{run_id}/clone", headers=other_headers
    )
    assert response.status_code == 404, response.text


def test_stop_with_flatten_and_audit(
    client: TestClient,
    tmp_path: Path
) -> None:
    """
    Flattening closes only the attributed position and is audited.
    """
    headers, _ = register_and_login(client, "ops_flatten")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    run_id, detail = start_run_with_trade(client, headers)
    assert detail["positions"][0]["volume"] == 100.0

    # Add an unrelated manual position on the shared paper account
    submit_paper_order(
        "600000", Exchange.SSE, Direction.LONG, Offset.OPEN, 100, 10.0
    )
    runtime: Runtime = get_runtime()
    gateway: Any = runtime.main_engine.get_gateway("PAPER")
    state: dict[str, Any] = gateway.get_state()
    long_position: dict[str, Any] = next(
        item for item in state["positions"]
        if item["vt_symbol"] == "600000.SSE"
        and item["direction"] == Direction.LONG.value
    )
    assert long_position["volume"] == 200.0

    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=headers
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    assert result["run"]["status"] == "stopped"
    assert len(result["submitted"]) == 1
    # Only the attributed 100 lots are closed, not the manual position
    submitted: dict[str, Any] = result["submitted"][0]
    assert submitted["vt_symbol"] == "600000.SSE"
    assert submitted["direction"] == Direction.SHORT.value
    assert submitted["volume"] == 100.0
    assert result["unflattened"] == []

    final_state: dict[str, Any] = gateway.get_state()
    long_position = next(
        item for item in final_state["positions"]
        if item["vt_symbol"] == "600000.SSE"
        and item["direction"] == Direction.LONG.value
    )
    assert long_position["volume"] == 100.0

    run_detail: dict[str, Any] = wait_run(
        client,
        headers,
        run_id,
        lambda snapshot: snapshot["positions"] == [],
    )
    assert run_detail["status"] == "stopped"
    assert run_detail["positions"] == []
    assert any(
        "收尾平仓委托" in item["message"] for item in run_detail["logs"]
    )

    audit_path: Path = tmp_path.joinpath("audit", "trading.jsonl")
    entries: list[dict[str, Any]] = [
        json.loads(line)
        for line in audit_path.read_text(encoding="UTF-8").splitlines()
        if line.strip()
    ]
    flatten_entries: list[dict[str, Any]] = [
        entry for entry in entries if entry.get("action") == "strategy_run_flatten"
    ]
    assert flatten_entries
    entry: dict[str, Any] = flatten_entries[-1]
    assert entry["success"] is True
    assert entry["user_id"]
    assert entry["detail"]["run_id"] == run_id
    assert entry["detail"]["submitted"][0]["volume"] == 100.0


def test_stop_with_flatten_partial_and_rejections(
    client: TestClient,
    tmp_path: Path
) -> None:
    """
    Flatten reports symbols without a price and rejects unsafe conditions.
    """
    headers, profile = register_and_login(client, "ops_partial")
    user_id: str = profile["user_id"]
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)

    created_run: dict[str, Any] = api_create_run(client, headers, risk={})
    response = client.post(
        f"/api/strategy-runs/{created_run['run_id']}/stop-with-flatten",
        headers=headers,
    )
    assert response.status_code == 400, response.text

    run: dict[str, Any] = api_create_run(
        client,
        headers,
        vt_symbols=["600000.SSE", "600001.SSE"],
        risk={},
    )
    run_id: str = run["run_id"]
    connect_paper(client, headers)
    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    push_tick(client, headers, "2026-01-05T09:01:00", 9.8)
    push_tick(client, headers, "2026-01-05T09:01:00", 9.8, "600001")
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0)
    push_tick(client, headers, "2026-01-05T09:02:00", 10.0, "600001")
    wait_run(
        client,
        headers,
        run_id,
        lambda snapshot: snapshot["trade_count"] == 2,
    )

    runtime: Runtime = get_runtime()
    gateway: Any = runtime.main_engine.get_gateway("PAPER")
    time.sleep(0.3)
    gateway.ticks.pop("600001.SSE", None)

    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=headers
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    assert [item["vt_symbol"] for item in result["submitted"]] == ["600000.SSE"]
    assert len(result["unflattened"]) == 1
    assert result["unflattened"][0]["vt_symbol"] == "600001.SSE"
    assert result["unflattened"][0]["volume"] == 100.0
    assert "最新行情" in result["unflattened"][0]["reason"]
    assert result["run"]["status"] == "stopped"
    wait_run(
        client,
        headers,
        run_id,
        lambda snapshot: len(snapshot["positions"]) == 1
        and snapshot["positions"][0]["vt_symbol"] == "600001.SSE",
    )

    # Emergency stop rejects flatten without changing state or submitting orders
    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=headers
    )
    assert response.status_code == 200, response.text
    response = client.post("/api/trading/emergency-stop", headers=headers)
    assert response.status_code == 200, response.text
    before: dict[str, Any] = get_run(client, headers, run_id)
    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=headers
    )
    assert response.status_code == 400, response.text
    assert "紧急停止" in response.json()["detail"]
    after: dict[str, Any] = get_run(client, headers, run_id)
    assert after["status"] == before["status"]
    assert after["updated_at"] == before["updated_at"]

    response = client.post("/api/trading/emergency-resume", headers=headers)
    assert response.status_code == 200, response.text

    # Disconnected paper gateway rejects flatten
    response = client.post(
        "/api/trading/disconnect",
        json={"gateway_name": "PAPER"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=headers
    )
    assert response.status_code == 400, response.text
    assert "模拟盘尚未连接" in response.json()["detail"]
    assert get_run(client, headers, run_id)["status"] == "stopped"

    # Viewer and cross user requests are rejected
    set_role(user_id, "viewer")
    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=headers
    )
    assert response.status_code == 403, response.text
    set_role(user_id, "admin")

    other_headers, _ = register_and_login(client, "ops_partial_other")
    response = client.post(
        f"/api/strategy-runs/{run_id}/stop-with-flatten", headers=other_headers
    )
    assert response.status_code == 404, response.text

    # Rejected attempts are also written to the trading audit log
    audit_path: Path = tmp_path.joinpath("audit", "trading.jsonl")
    entries: list[dict[str, Any]] = [
        json.loads(line)
        for line in audit_path.read_text(encoding="UTF-8").splitlines()
        if line.strip()
    ]
    flatten_entries: list[dict[str, Any]] = [
        entry for entry in entries if entry.get("action") == "strategy_run_flatten"
    ]
    assert any(entry["success"] is False for entry in flatten_entries)
    partial_entry: dict[str, Any] = next(
        entry for entry in flatten_entries
        if entry["detail"].get("unflattened")
    )
    assert partial_entry["success"] is False
    assert "600001.SSE" in partial_entry["error"]


def test_restart_confirmation(
    client: TestClient
) -> None:
    """
    Restarting a run with residual positions requires explicit confirmation.
    """
    headers, _ = register_and_login(client, "ops_restart")
    create_strategy(client, headers, "buy_once", BUY_ONCE_SOURCE)
    run_id, _ = start_run_with_trade(client, headers)

    response = client.post(f"/api/strategy-runs/{run_id}/stop", headers=headers)
    assert response.status_code == 200, response.text
    before: dict[str, Any] = get_run(client, headers, run_id)
    assert before["positions"][0]["volume"] == 100.0

    response = client.post(f"/api/strategy-runs/{run_id}/start", headers=headers)
    assert response.status_code == 400, response.text
    detail_text: str = response.json()["detail"]
    assert "残留持仓" in detail_text
    assert "600000.SSE" in detail_text
    assert "100.0" in detail_text
    unchanged: dict[str, Any] = get_run(client, headers, run_id)
    assert unchanged["status"] == "stopped"
    assert unchanged["positions"][0]["volume"] == 100.0
    assert unchanged["started_at"] == before["started_at"]

    response = client.post(
        f"/api/strategy-runs/{run_id}/start",
        json={"confirm_restart": True},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    restarted: dict[str, Any] = response.json()
    assert restarted["status"] == "running"
    assert restarted["positions"] == []
    assert any(
        "已确认重启" in item["message"] for item in restarted["logs"]
    )

    # A first start also needs no confirmation
    response = client.post("/api/strategy-runs", json={
        "strategy_name": "buy_once",
        "vt_symbols": ["600003.SSE"],
        "interval": "1m",
        "setting": {"volume": 100},
        "risk": {},
    }, headers=headers)
    assert response.status_code == 200, response.text
    fresh_id: str = response.json()["run_id"]
    response = client.post(f"/api/strategy-runs/{fresh_id}/start", headers=headers)
    assert response.status_code == 200, response.text

    # Restarting without residual positions needs no confirmation either
    response = client.post(f"/api/strategy-runs/{fresh_id}/stop", headers=headers)
    assert response.status_code == 200, response.text
    response = client.post(f"/api/strategy-runs/{fresh_id}/start", headers=headers)
    assert response.status_code == 200, response.text
