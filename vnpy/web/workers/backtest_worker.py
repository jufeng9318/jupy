"""
Backtest worker running in a separate process.

Each backtest is executed in its own process, so that the module level
state of the strategy loader (``sys.path`` and ``importlib.reload``)
never interferes with another running task.

The progress and the cancellation state are exchanged through a queue
and an event, which are both picklable by the spawn start method.
"""

import itertools
import traceback
from datetime import datetime
from multiprocessing.synchronize import Event as EventType
from typing import Any

from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import BacktestCancelled


# Message types exchanged through the queue
MESSAGE_PROGRESS: str = "progress"
MESSAGE_DONE: str = "done"
MESSAGE_FAILED: str = "failed"
MESSAGE_CANCELLED: str = "cancelled"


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
    base_path: str = "",
    lab_name: str = ""
) -> dict[str, Any]:
    """
    Build the payload of a backtest task.
    """
    return {
        "user_id": user_id,
        "name": name,
        "lab_path": lab_path,
        "lab_name": lab_name,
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


def build_optimization_payload(
    user_id: str,
    name: str,
    lab_path: str,
    vt_symbols: list[str],
    interval: str,
    start: str,
    end: str,
    target_name: str,
    params: dict[str, list],
    optimization_id: str,
    signal_name: str = "",
    setting: dict | None = None,
    capital: int = 1_000_000,
    risk_free: float = 0,
    annual_days: int = 240,
    benchmark_symbol: str = "",
    base_path: str = "",
    lab_name: str = ""
) -> dict[str, Any]:
    """
    Build the payload of a parameter optimization task.
    """
    payload: dict[str, Any] = build_payload(
        user_id=user_id,
        name=name,
        lab_path=lab_path,
        vt_symbols=vt_symbols,
        interval=interval,
        start=start,
        end=end,
        signal_name=signal_name,
        setting=setting,
        capital=capital,
        risk_free=risk_free,
        annual_days=annual_days,
        benchmark_symbol=benchmark_symbol,
        base_path=base_path,
        lab_name=lab_name
    )
    payload["target_name"] = target_name
    payload["params"] = {key: list(values) for key, values in params.items()}
    payload["optimization_id"] = optimization_id

    return payload


def _resolve_engine(payload: dict[str, Any]) -> StrategyManagerEngine:
    """
    Build the strategy manager engine inside the worker process.
    """
    # The base path is resolved by the parent process, so that the
    # worker does not depend on the runtime configuration
    base_path: str = payload.get("base_path", "")

    if not base_path:
        from ..core.paths import get_user_strategy_manager_path

        base_path = str(get_user_strategy_manager_path(payload["user_id"]))

    return StrategyManagerEngine(base_path=base_path)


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
        engine: StrategyManagerEngine = _resolve_engine(payload)

        meta: dict = engine.run_backtest(
            name=payload["name"],
            lab_path=payload["lab_path"],
            vt_symbols=payload["vt_symbols"],
            interval=payload["interval"],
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
            should_stop=stop_event.is_set,
            lab_name=payload.get("lab_name", "")
        )

        queue.put((MESSAGE_DONE, meta))
    except BacktestCancelled as exc:
        queue.put((MESSAGE_CANCELLED, {"run_id": getattr(exc, "run_id", "")}))
    except Exception:
        queue.put((MESSAGE_FAILED, traceback.format_exc()))


def optimization_worker_entry(
    payload: dict[str, Any],
    queue: Any,
    stop_event: EventType
) -> None:
    """
    Run a parameter optimization inside the worker process.

    Every parameter combination is archived as an independent run, so
    that the result of each combination can be inspected and reproduced
    in the same way as a single backtest.
    """
    try:
        engine: StrategyManagerEngine = _resolve_engine(payload)

        names: list[str] = list(payload["params"].keys())
        values: list[list] = [list(payload["params"][key]) for key in names]
        combinations: list[tuple] = list(itertools.product(*values))
        total: int = len(combinations)

        if total == 0:
            raise ValueError("参数范围为空，无法执行参数优化")

        queue.put((MESSAGE_PROGRESS, 0, f"参数优化开始，共{total}组", 0, total))

        run_ids: list[str] = []

        for index, combination in enumerate(combinations, start=1):
            if stop_event.is_set():
                raise BacktestCancelled("参数优化已被用户取消")

            setting: dict = dict(payload.get("setting", {}))
            setting.update(dict(zip(names, combination, strict=False)))

            meta: dict = engine.run_backtest(
                name=payload["name"],
                lab_path=payload["lab_path"],
                vt_symbols=payload["vt_symbols"],
                interval=payload["interval"],
                start=datetime.fromisoformat(payload["start"]),
                end=datetime.fromisoformat(payload["end"]),
                signal_name=payload.get("signal_name", ""),
                setting=setting,
                capital=payload.get("capital", 1_000_000),
                risk_free=payload.get("risk_free", 0),
                annual_days=payload.get("annual_days", 240),
                benchmark_symbol=payload.get("benchmark_symbol", ""),
                should_stop=stop_event.is_set,
                lab_name=payload.get("lab_name", ""),
                optimization_id=payload.get("optimization_id", "")
            )
            run_ids.append(meta["run_id"])

            percent: int = int(index / total * 100)
            queue.put((
                MESSAGE_PROGRESS,
                percent,
                f"已完成 {index}/{total} 组参数",
                index,
                total
            ))

        queue.put((MESSAGE_DONE, {"run_ids": run_ids}))
    except BacktestCancelled as exc:
        queue.put((MESSAGE_CANCELLED, {"run_id": getattr(exc, "run_id", "")}))
    except Exception:
        queue.put((MESSAGE_FAILED, traceback.format_exc()))
