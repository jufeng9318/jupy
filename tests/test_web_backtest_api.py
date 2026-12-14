"""
End to end test of the backtest interface of the web service.

The test starts a real backtest through the REST interface and verifies
that the task is tracked, that the run is archived and that the result
can be read back.
"""

import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from fastapi.testclient import TestClient

from vnpy.alpha.lab import AlphaLab

from vnpy.web.core import paths as web_paths
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime


SYMBOLS: list[str] = ["600000.SSE", "600001.SSE"]
DAYS: int = 30
BASE_DATE: datetime = datetime(2020, 1, 1)

STRATEGY_SOURCE: str = '''"""
Demo strategy for the backtest api test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class ApiStrategy(AlphaStrategy):
    """Demo strategy"""

    volume: int = 10

    def on_init(self) -> None:
        """Strategy initialization callback"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        for vt_symbol in bars:
            if self.get_pos(vt_symbol) == 0:
                self.set_target(vt_symbol, self.volume)

        self.execute_trading(bars, price_add=0.001)
'''


@pytest.fixture(scope="module")
def setup(tmp_path_factory: pytest.TempPathFactory) -> tuple[TestClient, Path]:
    """
    Create a test client with an isolated data root and a synthetic lab.
    """
    root: Path = tmp_path_factory.mktemp("web_backtest_api")
    data_root: Path = root.joinpath("web_data")
    data_root.mkdir(parents=True, exist_ok=True)

    lab_path: Path = root.joinpath("lab")
    lab: AlphaLab = AlphaLab(str(lab_path))

    for symbol in SYMBOLS:
        code: str = symbol.split(".")[0]
        rows: list[dict] = []

        for i in range(DAYS):
            price: float = 100.0 + (i % 5) * 0.5 + (1 if code.endswith("1") else 0)

            rows.append({
                "datetime": BASE_DATE + timedelta(days=i),
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "turnover": 100000 * price,
                "open_interest": 0.0,
            })

        pl.DataFrame(rows).write_parquet(lab.daily_path.joinpath(f"{symbol}.parquet"))

    for symbol in SYMBOLS:
        lab.add_contract_setting(
            vt_symbol=symbol,
            long_rate=0.0005,
            short_rate=0.0005,
            size=1,
            pricetick=0.01
        )

    config: WebConfig = WebConfig(
        data_root=data_root,
        token_secret="backtest-api-secret",
        max_concurrent_backtests=2
    )

    runtime: Runtime = Runtime(config)
    set_runtime(runtime)

    app = create_app(config)
    app.state.runtime = runtime

    with TestClient(app) as client:
        yield client, lab_path

    runtime.close()
    set_runtime(None)


@pytest.fixture(scope="module")
def headers(setup: tuple[TestClient, Path]) -> dict[str, str]:
    """
    Register a user and return the authorization headers.
    """
    client, _ = setup

    client.post("/api/auth/register", json={
        "username": "btuser",
        "password": "bt-password"
    })
    response = client.post("/api/auth/login", json={
        "username": "btuser",
        "password": "bt-password"
    })

    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_backtest_end_to_end(setup: tuple[TestClient, Path], headers: dict[str, str]) -> None:
    """
    A backtest must be started, tracked and archived.
    """
    client, lab_path = setup

    response = client.post("/api/strategies", json={
        "name": "api_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)
    assert response.status_code == 200, response.text

    response = client.post("/api/backtests", json={
        "strategy_name": "api_demo",
        "lab_path": str(lab_path),
        "vt_symbols": SYMBOLS,
        "interval": "d",
        "start": BASE_DATE.isoformat(),
        "end": (BASE_DATE + timedelta(days=DAYS - 1)).isoformat(),
        "setting": {"volume": 10},
        "capital": 1000000
    }, headers=headers)

    assert response.status_code == 200, response.text

    task: dict[str, Any] = response.json()
    task_id: str = task["task_id"]
    assert task["status"] in {"pending", "running"}

    # Wait for the task to finish
    run_id: str = ""
    deadline: float = time.time() + 180

    while time.time() < deadline:
        response = client.get(f"/api/backtests/tasks/{task_id}", headers=headers)
        assert response.status_code == 200

        state: dict[str, Any] = response.json()

        if state["status"] in {"finished", "failed", "cancelled"}:
            assert state["status"] == "finished", state
            run_id = state["run_id"]
            break

        time.sleep(0.5)

    assert run_id, "回测未在超时前完成"

    # The run must be archived
    response = client.get("/api/backtests/runs", headers=headers)
    assert response.status_code == 200

    runs: list[dict[str, Any]] = response.json()
    assert len(runs) == 1
    assert runs[0]["run_id"] == run_id
    assert runs[0]["status"] == "success"

    response = client.get(f"/api/backtests/runs/{run_id}/stats", headers=headers)
    assert response.status_code == 200

    stats: dict[str, Any] = response.json()
    assert "total_return" in stats
    assert "sharpe_ratio" in stats

    response = client.get(f"/api/backtests/runs/{run_id}/daily", headers=headers)
    assert response.status_code == 200

    daily: list[dict[str, Any]] = response.json()
    assert daily
    assert "balance" in daily[0]

    response = client.get(f"/api/backtests/runs/{run_id}/chart", headers=headers)
    assert response.status_code == 200

    chart: dict[str, Any] = response.json()
    assert chart["rows"]
    assert "balance" in chart["columns"]

    # The csv exports must be available
    response = client.get(f"/api/backtests/runs/{run_id}/orders", headers=headers)
    assert response.status_code == 200
    assert "vt_orderid" in response.text

    response = client.get(f"/api/backtests/runs/{run_id}/trades", headers=headers)
    assert response.status_code == 200

    # Deleting the run must remove it from the index
    response = client.delete(f"/api/backtests/runs/{run_id}", headers=headers)
    assert response.status_code == 200

    response = client.get("/api/backtests/runs", headers=headers)
    assert response.json() == []


def test_backtest_rejects_unsafe_source(
    setup: tuple[TestClient, Path],
    headers: dict[str, str]
) -> None:
    """
    A strategy with an unsafe source must not be executed.
    """
    client, lab_path = setup

    client.post("/api/strategies", json={
        "name": "api_unsafe",
        "source": STRATEGY_SOURCE
    }, headers=headers)

    # Replace the file on disk, bypassing the web frontend
    path: Path = web_paths.get_user_strategy_manager_path(
        _current_user_id(client, headers)
    ).joinpath("strategies", "api_unsafe.py")

    path.write_text("import os\n" + STRATEGY_SOURCE, encoding="UTF-8")

    response = client.post("/api/backtests", json={
        "strategy_name": "api_unsafe",
        "lab_path": str(lab_path),
        "vt_symbols": SYMBOLS,
        "interval": "d",
        "start": BASE_DATE.isoformat(),
        "end": (BASE_DATE + timedelta(days=DAYS - 1)).isoformat(),
        "setting": {"volume": 10}
    }, headers=headers)

    assert response.status_code == 400
    assert "策略源码不安全" in response.json()["detail"]


def _current_user_id(client: TestClient, headers: dict[str, str]) -> str:
    """
    Return the id of the current user.
    """
    response = client.get("/api/auth/me", headers=headers)
    return response.json()["user_id"]


def _write_daily_data(lab: AlphaLab) -> None:
    """
    Write the synthetic daily bars into a lab.
    """
    for symbol in SYMBOLS:
        code: str = symbol.split(".")[0]
        rows: list[dict] = []

        for i in range(DAYS):
            price: float = 100.0 + (i % 5) * 0.5 + (1 if code.endswith("1") else 0)

            rows.append({
                "datetime": BASE_DATE + timedelta(days=i),
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "turnover": 100000 * price,
                "open_interest": 0.0,
            })

        pl.DataFrame(rows).write_parquet(lab.daily_path.joinpath(f"{symbol}.parquet"))


def _wait_task(
    client: TestClient,
    headers: dict[str, str],
    task_id: str,
    timeout: float = 180
) -> dict[str, Any]:
    """
    Wait for a task to reach a final state.
    """
    deadline: float = time.time() + timeout

    while time.time() < deadline:
        response = client.get(f"/api/backtests/tasks/{task_id}", headers=headers)
        assert response.status_code == 200

        state: dict[str, Any] = response.json()

        if state["status"] in {"finished", "failed", "cancelled"}:
            return state

        time.sleep(0.5)

    raise AssertionError("任务未在超时前完成")


def _delete_all_runs(client: TestClient, headers: dict[str, str]) -> None:
    """
    Remove every archived run of the current user.
    """
    response = client.get("/api/backtests/runs", headers=headers)

    for run in response.json():
        client.delete(f"/api/backtests/runs/{run['run_id']}", headers=headers)


def test_backtest_with_lab_name_and_rerun(
    setup: tuple[TestClient, Path],
    headers: dict[str, str]
) -> None:
    """
    A backtest addressed by lab name must resolve the user lab and keep
    the source snapshot and the data fingerprint.
    """
    client, _ = setup
    user_id: str = _current_user_id(client, headers)

    lab: AlphaLab = AlphaLab(str(web_paths.get_user_lab_path(user_id, "userlab")))
    _write_daily_data(lab)

    for symbol in SYMBOLS:
        lab.add_contract_setting(
            vt_symbol=symbol,
            long_rate=0.0005,
            short_rate=0.0005,
            size=1,
            pricetick=0.01
        )

    client.post("/api/strategies", json={
        "name": "repro_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)

    response = client.post("/api/backtests", json={
        "strategy_name": "repro_demo",
        "lab_name": "userlab",
        "vt_symbols": SYMBOLS,
        "interval": "d",
        "start": BASE_DATE.isoformat(),
        "end": (BASE_DATE + timedelta(days=DAYS - 1)).isoformat(),
        "setting": {"volume": 10}
    }, headers=headers)
    assert response.status_code == 200, response.text

    task_id: str = response.json()["task_id"]
    state: dict[str, Any] = _wait_task(client, headers, task_id)
    assert state["status"] == "finished", state

    run_id: str = state["run_id"]
    meta: dict[str, Any] = client.get(
        f"/api/backtests/runs/{run_id}",
        headers=headers
    ).json()

    assert meta["lab_name"] == "userlab"
    assert meta["lab_path"] == str(web_paths.get_user_lab_path(user_id, "userlab"))
    assert meta["source"] == STRATEGY_SOURCE
    assert meta["source_hash"]
    assert meta["data_hash"]

    source: dict[str, str] = client.get(
        f"/api/backtests/runs/{run_id}/source",
        headers=headers
    ).json()
    assert source["source"] == STRATEGY_SOURCE
    assert source["source_hash"] == meta["source_hash"]

    # Rerun the archived configuration
    response = client.post(f"/api/backtests/runs/{run_id}/rerun", headers=headers)
    assert response.status_code == 200, response.text

    rerun_state: dict[str, Any] = _wait_task(client, headers, response.json()["task_id"])
    assert rerun_state["status"] == "finished", rerun_state
    assert rerun_state["run_id"] != run_id

    _delete_all_runs(client, headers)
    assert client.get("/api/backtests/runs", headers=headers).json() == []


def test_optimization_end_to_end(
    setup: tuple[TestClient, Path],
    headers: dict[str, str]
) -> None:
    """
    Every parameter combination must be archived as an independent run.
    """
    client, lab_path = setup

    client.post("/api/strategies", json={
        "name": "optimization_demo",
        "source": STRATEGY_SOURCE
    }, headers=headers)

    response = client.post("/api/backtests/optimize", json={
        "strategy_name": "optimization_demo",
        "lab_path": str(lab_path),
        "vt_symbols": SYMBOLS,
        "interval": "d",
        "start": BASE_DATE.isoformat(),
        "end": (BASE_DATE + timedelta(days=DAYS - 1)).isoformat(),
        "target_name": "total_return",
        "params": {"volume": [10, 20]}
    }, headers=headers)
    assert response.status_code == 200, response.text

    task: dict[str, Any] = response.json()
    assert task["kind"] == "optimization"
    assert task["optimization_id"]

    state: dict[str, Any] = _wait_task(client, headers, task["task_id"])
    assert state["status"] == "finished", state
    assert state["completed"] == 2
    assert state["total"] == 2

    response = client.get(
        f"/api/backtests/optimizations/{task['optimization_id']}",
        headers=headers
    )
    assert response.status_code == 200

    runs: list[dict[str, Any]] = response.json()["runs"]
    assert len(runs) == 2
    assert {run["setting"]["volume"] for run in runs} == {10, 20}

    _delete_all_runs(client, headers)
    assert client.get("/api/backtests/runs", headers=headers).json() == []
