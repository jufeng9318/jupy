"""
Tests of the backtest worker process of the web service.

The worker runs the backtest in a dedicated process, so that the module
level state of the strategy loader never leaks between two tasks.
"""

import multiprocessing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from vnpy.alpha.lab import AlphaLab
from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.trader.constant import Interval

from vnpy.web.core import paths as web_paths
from vnpy.web.workers.backtest_worker import (
    MESSAGE_DONE,
    MESSAGE_FAILED,
    MESSAGE_PROGRESS,
    backtest_worker_entry,
    build_payload
)


SYMBOLS: list[str] = ["600000.SSE", "600001.SSE"]
DAYS: int = 40
START_STR: str = "2020-01-01T00:00:00"

STRATEGY_SOURCE: str = '''"""
Demo strategy for the worker test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class WorkerStrategy(AlphaStrategy):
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


@pytest.fixture(autouse=True)
def isolated_data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    Point the web paths to an isolated directory.
    """
    data_root: Path = tmp_path.joinpath("web_data")
    data_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(web_paths, "get_data_root", lambda: data_root)

    return data_root


def build_lab(lab_path: Path) -> None:
    """
    Create a synthetic lab with deterministic bars.
    """
    lab: AlphaLab = AlphaLab(str(lab_path))

    base_date: datetime = datetime(2020, 1, 1)

    for symbol in SYMBOLS:
        code: str = symbol.split(".")[0]
        rows: list[dict] = []

        for i in range(DAYS):
            price: float = 100.0 + (i % 5) * 0.5 + (1 if code.endswith("1") else 0)

            rows.append({
                "datetime": base_date + timedelta(days=i),
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "turnover": 100000 * price,
                "open_interest": 0.0,
            })

        pl.DataFrame(rows).write_parquet(
            lab.daily_path.joinpath(f"{symbol}.parquet")
        )

    for symbol in SYMBOLS:
        lab.add_contract_setting(
            vt_symbol=symbol,
            long_rate=0.0005,
            short_rate=0.0005,
            size=1,
            pricetick=0.01
        )


def prepare_strategy(user_id: str) -> None:
    """
    Register a strategy for the given user.
    """
    engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path(user_id)
    )

    path = engine.create_strategy_file("worker_demo", STRATEGY_SOURCE)
    engine.register_strategy(
        name="worker_demo",
        module_name="worker_demo",
        class_name="WorkerStrategy",
        file_path=str(path)
    )


def run_worker(payload: dict[str, Any], timeout: float = 120.0) -> list[tuple]:
    """
    Run the worker in a dedicated process and collect its messages.
    """
    context = multiprocessing.get_context("spawn")

    queue = context.Queue()
    stop_event = context.Event()

    process = context.Process(
        target=backtest_worker_entry,
        args=(payload, queue, stop_event),
        daemon=True
    )
    process.start()

    messages: list[tuple] = []

    try:
        while True:
            try:
                message = queue.get(timeout=timeout)
            except Exception:
                break

            messages.append(message)

            if message[0] in {MESSAGE_DONE, MESSAGE_FAILED}:
                break
    finally:
        if process.is_alive():
            process.terminate()
        process.join(timeout=10)

    return messages


def test_worker_runs_backtest(tmp_path: Path) -> None:
    """
    The worker must run a backtest and report the result.
    """
    user_id: str = "worker-user"
    lab_path: Path = tmp_path.joinpath("lab")

    build_lab(lab_path)
    prepare_strategy(user_id)

    payload: dict[str, Any] = build_payload(
        user_id=user_id,
        name="worker_demo",
        lab_path=str(lab_path),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY.value,
        start=START_STR,
        end="2020-12-31T00:00:00",
        setting={"volume": 10},
        base_path=str(web_paths.get_user_strategy_manager_path(user_id))
    )

    messages: list[tuple] = run_worker(payload)

    assert messages, "回测进程没有返回任何消息"

    kinds: list[str] = [message[0] for message in messages]
    assert MESSAGE_DONE in kinds, f"回测未成功完成：{messages[-1][1] if messages else ''}"

    meta: dict = messages[-1][1]
    assert meta["status"] == "success"
    assert meta["run_id"]

    # The run must be archived in the user directory
    recorder = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path(user_id)
    ).recorder

    index: list[dict] = recorder.load_index()
    assert len(index) == 1

    run_dir: Path = recorder.get_run_dir(meta["run_id"])
    assert run_dir.joinpath("meta.json").exists()
    assert run_dir.joinpath("stats.json").exists()


def test_worker_reports_progress(tmp_path: Path) -> None:
    """
    The worker must report the progress of the backtest.
    """
    user_id: str = "progress-user"
    lab_path: Path = tmp_path.joinpath("lab")

    build_lab(lab_path)
    prepare_strategy(user_id)

    payload: dict[str, Any] = build_payload(
        user_id=user_id,
        name="worker_demo",
        lab_path=str(lab_path),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY.value,
        start=START_STR,
        end="2020-12-31T00:00:00",
        setting={"volume": 10},
        base_path=str(web_paths.get_user_strategy_manager_path(user_id))
    )

    messages: list[tuple] = run_worker(payload)

    progress: list[tuple] = [m for m in messages if m[0] == MESSAGE_PROGRESS]

    assert progress, "回测未上报任何进度"
    assert progress[-1][1] == 100


def test_worker_reports_failure(tmp_path: Path) -> None:
    """
    A failing backtest must report the traceback.
    """
    user_id: str = "failure-user"
    lab_path: Path = tmp_path.joinpath("lab")

    build_lab(lab_path)
    prepare_strategy(user_id)

    # The strategy is not registered, so loading it must fail
    payload: dict[str, Any] = build_payload(
        user_id=user_id,
        name="missing_strategy",
        lab_path=str(lab_path),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY.value,
        start=START_STR,
        end="2020-12-31T00:00:00",
        setting={"volume": 10},
        base_path=str(web_paths.get_user_strategy_manager_path(user_id))
    )

    messages: list[tuple] = run_worker(payload)

    assert messages
    assert messages[-1][0] == MESSAGE_FAILED
    assert isinstance(messages[-1][1], str)
    assert "missing_strategy" in messages[-1][1]


def test_two_workers_do_not_interfere(tmp_path: Path) -> None:
    """
    Two workers running the same strategy name must not share state.
    """
    user_a: str = "worker-a"
    user_b: str = "worker-b"
    lab_path: Path = tmp_path.joinpath("lab")

    build_lab(lab_path)
    prepare_strategy(user_a)
    prepare_strategy(user_b)

    payload_a: dict[str, Any] = build_payload(
        user_id=user_a,
        name="worker_demo",
        lab_path=str(lab_path),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY.value,
        start=START_STR,
        end="2020-12-31T00:00:00",
        setting={"volume": 10},
        base_path=str(web_paths.get_user_strategy_manager_path(user_a))
    )

    payload_b: dict[str, Any] = build_payload(
        user_id=user_b,
        name="worker_demo",
        lab_path=str(lab_path),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY.value,
        start=START_STR,
        end="2020-12-31T00:00:00",
        setting={"volume": 20},
        base_path=str(web_paths.get_user_strategy_manager_path(user_b))
    )

    context = multiprocessing.get_context("spawn")

    queue_a = context.Queue()
    queue_b = context.Queue()

    process_a = context.Process(
        target=backtest_worker_entry,
        args=(payload_a, queue_a, context.Event()),
        daemon=True
    )
    process_b = context.Process(
        target=backtest_worker_entry,
        args=(payload_b, queue_b, context.Event()),
        daemon=True
    )

    process_a.start()
    process_b.start()

    results: list[dict] = []

    for queue in [queue_a, queue_b]:
        while True:
            try:
                message = queue.get(timeout=120)
            except Exception:
                break

            if message[0] in {MESSAGE_DONE, MESSAGE_FAILED}:
                results.append(message)
                break

    for process in [process_a, process_b]:
        if process.is_alive():
            process.terminate()
        process.join(timeout=10)

    assert len(results) == 2
    assert all(result[0] == MESSAGE_DONE for result in results), results

    # The records must be archived under the directory of each user
    for user_id in [user_a, user_b]:
        recorder = StrategyManagerEngine(
            base_path=web_paths.get_user_strategy_manager_path(user_id)
        ).recorder

        assert len(recorder.load_index()) == 1
