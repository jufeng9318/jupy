"""
Tests of the reliability and reproducibility features of the research
platform.

These tests do not start a worker process, they cover the recorder, the
payload builders and the timeout handling of the backtest service.
"""

import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from vnpy.strategy_manager.recorder import (
    RUN_STATUS_CANCELLED,
    RUN_STATUS_FAILED,
    RUN_STATUS_SUCCESS,
    BacktestCancelled,
    BacktestRecorder,
    mark_stale_runs,
    run_with_recorder
)
from vnpy.web.services import backtest_service
from vnpy.web.workers.backtest_worker import (
    MESSAGE_PROGRESS,
    build_optimization_payload,
    build_payload
)


def _meta(run_id: str, **extra: Any) -> dict:
    """
    Build a minimal run meta.
    """
    meta: dict = {
        "strategy_name": "demo",
        "strategy_class": "DemoStrategy",
        "lab_path": "/tmp/lab",
        "lab_name": "default",
        "signal_name": "",
        "vt_symbols": ["600000.SSE"],
        "interval": "d",
        "start": "2020-01-01T00:00:00",
        "end": "2020-01-31T00:00:00",
        "capital": 1000000,
        "risk_free": 0,
        "annual_days": 240,
        "setting": {},
        "run_id": run_id,
    }
    meta.update(extra)
    return meta


def test_index_updates_are_consistent(tmp_path: Path) -> None:
    """
    Concurrent index updates must not lose entries.
    """
    recorder: BacktestRecorder = BacktestRecorder(tmp_path)
    count: int = 20

    def update(index: int) -> None:
        run_id: str = f"run{index:02d}"
        recorder.update_index(recorder.build_index_entry(_meta(run_id)))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(update, range(count)))

    runs: list[dict] = recorder.load_index()
    assert len(runs) == count
    assert {run["run_id"] for run in runs} == {f"run{i:02d}" for i in range(count)}


def test_mark_stale_runs(tmp_path: Path) -> None:
    """
    A run left in the running state must be marked as failed.
    """
    recorder: BacktestRecorder = BacktestRecorder(tmp_path)
    recorder.start_run("stale", _meta("stale"))

    count: int = mark_stale_runs(tmp_path, "服务重启")

    assert count == 1

    meta: dict = recorder.load_run("stale") or {}
    assert meta["status"] == RUN_STATUS_FAILED
    assert "服务重启" in meta["error"]

    runs: list[dict] = recorder.load_index()
    assert runs[0]["status"] == RUN_STATUS_FAILED


def test_cancelled_run_is_archived(tmp_path: Path) -> None:
    """
    A cancelled run must be archived with the cancelled status.
    """
    recorder: BacktestRecorder = BacktestRecorder(tmp_path)

    def task() -> Any:
        raise BacktestCancelled("cancelled")

    with pytest.raises(BacktestCancelled) as info:
        run_with_recorder(recorder, _meta("cancelled"), task)

    run_id: str = info.value.run_id  # type: ignore[attr-defined]
    meta: dict = recorder.load_run(run_id) or {}
    assert meta["status"] == RUN_STATUS_CANCELLED

    runs: list[dict] = recorder.load_index()
    assert runs[0]["status"] == RUN_STATUS_CANCELLED


def test_successful_run_is_archived(tmp_path: Path) -> None:
    """
    A successful run keeps returning the success status.
    """
    recorder: BacktestRecorder = BacktestRecorder(tmp_path)

    def task() -> Any:
        return {"total_return": 1.0}, None, [], []

    meta: dict = run_with_recorder(recorder, _meta("success"), task)

    assert meta["status"] == RUN_STATUS_SUCCESS


def test_timeout_fails_task() -> None:
    """
    A task exceeding its time limit must be marked as failed.
    """
    service: backtest_service.BacktestService = backtest_service.BacktestService(timeout=1)
    task: backtest_service.BacktestTask = backtest_service.BacktestTask(
        "task",
        "user",
        "demo"
    )
    task.status = backtest_service.STATUS_RUNNING
    task.started_at = time.monotonic() - 10
    task.timeout = 1

    assert service._check_timeout(task) is True
    assert task.status == backtest_service.STATUS_FAILED
    assert "超时" in task.error


def test_resolve_lab_path_prefers_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    The lab name of a request must be resolved into the user directory.
    """
    expected: Path = tmp_path.joinpath("users", "user", "lab", "mylab")

    def fake_get_user_lab_path(user_id: str, lab_name: str) -> Path:
        return tmp_path.joinpath("users", user_id, "lab", lab_name)

    monkeypatch.setattr(
        backtest_service,
        "get_user_lab_path",
        fake_get_user_lab_path
    )

    service: backtest_service.BacktestService = backtest_service.BacktestService()
    path: str = service.resolve_lab_path("user", {"lab_name": "mylab"})

    assert Path(path) == expected

    # An explicit lab path keeps working for the legacy frontend
    assert service.resolve_lab_path("user", {"lab_path": "/tmp/legacy"}) == "/tmp/legacy"


def test_payload_builders() -> None:
    """
    The worker payloads must carry the lab name and the optimization id.
    """
    payload: dict = build_payload(
        user_id="user",
        name="demo",
        lab_path="/tmp/lab",
        vt_symbols=["600000.SSE"],
        interval="d",
        start="2020-01-01T00:00:00",
        end="2020-01-31T00:00:00",
        lab_name="mylab"
    )
    assert payload["lab_name"] == "mylab"

    optimization: dict = build_optimization_payload(
        user_id="user",
        name="demo",
        lab_path="/tmp/lab",
        vt_symbols=["600000.SSE"],
        interval="d",
        start="2020-01-01T00:00:00",
        end="2020-01-31T00:00:00",
        target_name="sharpe_ratio",
        params={"volume": [10, 20]},
        optimization_id="abc",
        lab_name="mylab"
    )
    assert optimization["target_name"] == "sharpe_ratio"
    assert optimization["params"] == {"volume": [10, 20]}
    assert optimization["optimization_id"] == "abc"


def test_progress_message_contract() -> None:
    """
    The progress message type is exported for the service.
    """
    assert MESSAGE_PROGRESS == "progress"


def test_desktop_extra_holds_qt_dependencies() -> None:
    """
    The default installation must not require the desktop user interface.
    """
    root: Path = Path(__file__).resolve().parents[1]
    data: dict = tomllib.loads(root.joinpath("pyproject.toml").read_text(encoding="UTF-8"))

    dependencies: list[str] = data["project"]["dependencies"]
    joined: str = " ".join(dependencies).lower()

    assert "pyside6" not in joined
    assert "pyqtgraph" not in joined

    desktop: list[str] = data["project"]["optional-dependencies"]["desktop"]
    desktop_joined: str = " ".join(desktop).lower()

    assert "pyside6" in desktop_joined
    assert "pyqtgraph" in desktop_joined


def test_backtest_request_defaults() -> None:
    """
    A request built without an explicit lab path must keep its lab name.
    """
    request: dict = backtest_service.build_request(
        name="demo",
        lab_path="",
        lab_name="mylab",
        vt_symbols=["600000.SSE"],
        interval="d",
        start=datetime(2020, 1, 1),
        end=datetime(2020, 1, 31),
        timeout=30
    )
    assert request["lab_name"] == "mylab"
    assert request["timeout"] == 30
    assert request["start"] == "2020-01-01T00:00:00"
