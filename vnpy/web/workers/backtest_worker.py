"""
Backtest worker running in a separate process.

Each backtest is executed in its own process, so that the module level
state of the strategy loader (``sys.path`` and ``importlib.reload``)
never interferes with another running task.

The progress and the cancellation state are exchanged through a queue
and an event, which are both picklable by the spawn start method.
"""

import traceback
from datetime import datetime
from multiprocessing.synchronize import Event as EventType
from typing import Any

from vnpy.trader.constant import Interval
from vnpy.strategy_manager.engine import StrategyManagerEngine


# Message types exchanged through the queue
MESSAGE_PROGRESS: str = "progress"
MESSAGE_DONE: str = "done"
MESSAGE_FAILED: str = "failed"


def build_payload(
    user_id: str,
    name: str,
    lab_path: str,
    vt_symbols: list[str],
    interval: str,
    start: str,
    end: str,
    signal_name: str = "",
    setting: dict | None = None,
    capital: int = 1_000_000,
    risk_free: float = 0,
    annual_days: int = 240,
    benchmark_symbol: str = "",
    base_path: str = ""
) -> dict[str, Any]:
    """
    Build the payload of a backtest task.
    """
    return {
        "user_id": user_id,
        "name": name,
        "lab_path": lab_path,
        "vt_symbols": list(vt_symbols),
        "interval": interval,
        "start": start,
        "end": end,
        "signal_name": signal_name,
        "setting": dict(setting or {}),
        "capital": capital,
        "risk_free": risk_free,
        "annual_days": annual_days,
        "benchmark_symbol": benchmark_symbol,
        "base_path": base_path,
    }


def backtest_worker_entry(
    payload: dict[str, Any],
    queue: Any,
    stop_event: EventType
) -> None:
    """
    Run a backtest inside the worker process.

    The function is defined at the module level, so that it can be
    pickled by the multiprocessing worker under the spawn start method.
    """
    try:
        # The base path is resolved by the parent process, so that the
        # worker does not depend on the runtime configuration
        base_path: str = payload.get("base_path", "")

        if not base_path:
            from ..core.paths import get_user_strategy_manager_path

            base_path = str(get_user_strategy_manager_path(payload["user_id"]))

        engine: StrategyManagerEngine = StrategyManagerEngine(base_path=base_path)

        meta: dict = engine.run_backtest(
            name=payload["name"],
            lab_path=payload["lab_path"],
            vt_symbols=payload["vt_symbols"],
            interval=Interval(payload["interval"]),
            start=datetime.fromisoformat(payload["start"]),
            end=datetime.fromisoformat(payload["end"]),
            signal_name=payload.get("signal_name", ""),
            setting=payload.get("setting", {}),
            capital=payload.get("capital", 1_000_000),
            risk_free=payload.get("risk_free", 0),
            annual_days=payload.get("annual_days", 240),
            benchmark_symbol=payload.get("benchmark_symbol", ""),
            on_progress=lambda percent, message: queue.put(
                (MESSAGE_PROGRESS, percent, message)
            ),
            should_stop=stop_event.is_set
        )

        queue.put((MESSAGE_DONE, meta))
    except Exception:
        queue.put((MESSAGE_FAILED, traceback.format_exc()))
