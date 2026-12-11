"""
Backtest scheduling of the web service.

Every backtest runs in a dedicated process, the progress is reported
through a queue and the cancellation is signalled through an event.
"""

import asyncio
import multiprocessing
import threading
import uuid
from datetime import datetime
from multiprocessing.synchronize import Event as EventType
from typing import Any

from vnpy.trader.constant import Interval
from vnpy.strategy_manager.engine import StrategyManagerEngine

from ..core.paths import get_user_strategy_manager_path
from ..security.ast_guard import assert_safe
from ..workers.backtest_worker import (
    MESSAGE_DONE,
    MESSAGE_FAILED,
    MESSAGE_PROGRESS,
    backtest_worker_entry,
    build_payload
)


# Status of a backtest task
STATUS_PENDING: str = "pending"
STATUS_RUNNING: str = "running"
STATUS_FINISHED: str = "finished"
STATUS_FAILED: str = "failed"
STATUS_CANCELLED: str = "cancelled"


class BacktestTask:
    """
    State of a single backtest task.
    """

    def __init__(self, task_id: str, user_id: str, name: str) -> None:
        """
        Constructor.
        """
        self.task_id: str = task_id
        self.user_id: str = user_id
        self.name: str = name

        self.status: str = STATUS_PENDING
        self.percent: int = 0
        self.message: str = ""
        self.run_id: str = ""
        self.error: str = ""

        self.process: Any = None
        self.queue: Any = None
        self.stop_event: EventType | None = None
        self.reader: threading.Thread | None = None
        self.cancelled: bool = False

    def snapshot(self) -> dict[str, Any]:
        """
        Return the current state of the task.
        """
        return {
            "task_id": self.task_id,
            "strategy_name": self.name,
            "status": self.status,
            "percent": self.percent,
            "message": self.message,
            "run_id": self.run_id,
            "error": self.error,
        }


class BacktestService:
    """
    Schedule and track the backtest tasks of the web service.
    """

    def __init__(self, max_concurrent: int = 2, timeout: int = 2 * 3600) -> None:
        """
        Constructor.
        """
        self.tasks: dict[str, BacktestTask] = {}
        self.max_concurrent: int = max_concurrent
        self.timeout: int = timeout
        self.semaphore: asyncio.Semaphore = asyncio.Semaphore(max_concurrent)
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """
        Bind the event loop used to notify the websocket clients.
        """
        self.loop = loop

    def get_task(self, task_id: str) -> BacktestTask | None:
        """
        Return a specific task.
        """
        return self.tasks.get(task_id)

    def list_tasks(self, user_id: str) -> list[dict[str, Any]]:
        """
        Return the tasks of a specific user.
        """
        return [
            task.snapshot()
            for task in self.tasks.values()
            if task.user_id == user_id
        ]

    async def start(self, user_id: str, request: dict[str, Any]) -> dict[str, Any]:
        """
        Start a backtest task in a dedicated process.
        """
        engine: StrategyManagerEngine = StrategyManagerEngine(
            base_path=get_user_strategy_manager_path(user_id)
        )

        # Validate the source code again, so that a file modified
        # outside of the web frontend cannot bypass the safety rules
        source: str = engine.read_source(request["name"])
        assert_safe(source, f"{request['name']}.py")

        async with self.semaphore:
            task_id: str = uuid.uuid4().hex
            task: BacktestTask = BacktestTask(task_id, user_id, request["name"])
            self.tasks[task_id] = task

            payload: dict[str, Any] = build_payload(
                user_id=user_id,
                name=request["name"],
                lab_path=request["lab_path"],
                vt_symbols=request["vt_symbols"],
                interval=request["interval"],
                start=request["start"],
                end=request["end"],
                signal_name=request.get("signal_name", ""),
                setting=request.get("setting", {}),
                capital=request.get("capital", 1_000_000),
                risk_free=request.get("risk_free", 0),
                annual_days=request.get("annual_days", 240),
                benchmark_symbol=request.get("benchmark_symbol", ""),
                base_path=str(get_user_strategy_manager_path(user_id))
            )

            # The spawn context is used explicitly, so that the worker
            # process never inherits the state of the parent process
            context: Any = multiprocessing.get_context("spawn")

            task.queue = context.Queue()
            task.stop_event = context.Event()

            task.process = context.Process(
                target=backtest_worker_entry,
                args=(payload, task.queue, task.stop_event),
                daemon=True
            )
            task.status = STATUS_RUNNING
            task.message = "正在启动回测"

            task.process.start()

            task.reader = threading.Thread(
                target=self.read_messages,
                args=(task,),
                daemon=True
            )
            task.reader.start()

            return task.snapshot()

    def read_messages(self, task: BacktestTask) -> None:
        """
        Consume the messages of the worker process.
        """
        assert task.queue is not None

        while True:
            try:
                message: tuple = task.queue.get(timeout=0.2)
            except Exception:
                if task.process and not task.process.is_alive():
                    break
                continue

            kind: str = message[0]

            if kind == MESSAGE_PROGRESS:
                percent: int = int(message[1])
                text: str = str(message[2])
                task.percent = percent
                task.message = text
                self.notify(task)
            elif kind == MESSAGE_DONE:
                meta: dict = message[1]
                task.run_id = str(meta.get("run_id", ""))
                task.percent = 100
                task.message = "回测完成"
                task.status = STATUS_CANCELLED if task.cancelled else STATUS_FINISHED
                self.notify(task)
                break
            elif kind == MESSAGE_FAILED:
                task.error = str(message[1])
                task.message = "回测失败"
                task.status = STATUS_FAILED
                self.notify(task)
                break

    def notify(self, task: BacktestTask) -> None:
        """
        Forward the task state to the websocket clients.
        """
        if not self.loop:
            return

        from ..core.runtime import get_runtime

        try:
            runtime = get_runtime()
        except Exception:
            return

        message: dict[str, Any] = {
            "type": "backtest_progress",
            "task_id": task.task_id,
            "status": task.status,
            "percent": task.percent,
            "message": task.message,
            "run_id": task.run_id,
            "error": task.error,
        }

        self.loop.call_soon_threadsafe(runtime.hub.broadcast, message)

    def cancel(self, task_id: str) -> bool:
        """
        Request the cancellation of a running task.
        """
        task: BacktestTask | None = self.tasks.get(task_id)

        if task is None:
            return False

        if task.status in {STATUS_FINISHED, STATUS_FAILED}:
            return False

        task.cancelled = True
        task.message = "正在取消"

        if task.stop_event:
            task.stop_event.set()

        return True

    def cleanup(self) -> None:
        """
        Terminate the tasks that are still running.
        """
        for task in self.tasks.values():
            if task.process and task.process.is_alive():
                task.process.terminate()


def build_request(
    name: str,
    lab_path: str,
    vt_symbols: list[str],
    interval: str,
    start: datetime,
    end: datetime,
    signal_name: str = "",
    setting: dict | None = None,
    capital: int = 1_000_000,
    risk_free: float = 0,
    annual_days: int = 240,
    benchmark_symbol: str = ""
) -> dict[str, Any]:
    """
    Build the request payload of a backtest task.
    """
    return {
        "name": name,
        "lab_path": lab_path,
        "vt_symbols": list(vt_symbols),
        "interval": interval.value if isinstance(interval, Interval) else str(interval),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "signal_name": signal_name,
        "setting": dict(setting or {}),
        "capital": capital,
        "risk_free": risk_free,
        "annual_days": annual_days,
        "benchmark_symbol": benchmark_symbol,
    }
