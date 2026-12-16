"""
Backtest scheduling of the web service.

Every backtest runs in a dedicated process, the progress is reported
through a queue and the cancellation is signalled through an event.
"""

import asyncio
import multiprocessing
import threading
import time
import uuid
from datetime import datetime
from multiprocessing.synchronize import Event as EventType
from pathlib import Path
from typing import Any

from vnpy.trader.constant import Interval
from vnpy.trader.locale import _
from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import mark_stale_runs

from ..core.paths import get_user_lab_path, get_user_strategy_manager_path
from ..security.ast_guard import assert_safe
from ..workers.backtest_worker import (
    MESSAGE_CANCELLED,
    MESSAGE_DONE,
    MESSAGE_FAILED,
    MESSAGE_PROGRESS,
    backtest_worker_entry,
    build_optimization_payload,
    build_payload,
    optimization_worker_entry
)


# Status of a backtest task
STATUS_PENDING: str = "pending"
STATUS_RUNNING: str = "running"
STATUS_FINISHED: str = "finished"
STATUS_FAILED: str = "failed"
STATUS_CANCELLED: str = "cancelled"

# Kinds of long running task
KIND_BACKTEST: str = "backtest"
KIND_OPTIMIZATION: str = "optimization"

# Required keys of a contract setting
CONTRACT_SETTING_KEYS: tuple[str, ...] = (
    "long_rate",
    "short_rate",
    "size",
    "pricetick"
)


def validate_contract_settings(lab_path: str, vt_symbols: list[str]) -> None:
    """
    Ensure the contract settings required by the backtest exist.
    """
    from vnpy.alpha.lab import AlphaLab

    lab: AlphaLab = AlphaLab(lab_path)
    settings: dict = lab.load_contract_setttings()

    missing: list[str] = []
    invalid: list[str] = []

    for vt_symbol in vt_symbols:
        setting: dict | None = settings.get(vt_symbol)

        if setting is None:
            missing.append(vt_symbol)
        elif any(key not in setting for key in CONTRACT_SETTING_KEYS):
            invalid.append(vt_symbol)

    if missing:
        raise ValueError(
            f"缺少合约参数配置：{'、'.join(missing)}，请先在数据管理-合约参数中补充"
        )

    if invalid:
        raise ValueError(
            f"合约参数配置不完整：{'、'.join(invalid)}，请检查费率和最小变动价位"
        )


class BacktestTask:
    """
    State of a single backtest task.
    """

    def __init__(
        self,
        task_id: str,
        user_id: str,
        name: str,
        kind: str = KIND_BACKTEST
    ) -> None:
        """
        Constructor.
        """
        self.task_id: str = task_id
        self.user_id: str = user_id
        self.name: str = name
        self.kind: str = kind
        self.optimization_id: str = ""

        self.status: str = STATUS_PENDING
        self.percent: int = 0
        self.message: str = ""
        self.run_id: str = ""
        self.error: str = ""

        self.completed: int = 0
        self.total: int = 0

        self.process: Any = None
        self.queue: Any = None
        self.stop_event: EventType | None = None
        self.reader: threading.Thread | None = None
        self.cancelled: bool = False
        # Whether this task currently occupies a concurrency slot
        self.slot_held: bool = False

        self.started_at: float = 0.0
        self.timeout: int = 0

    def snapshot(self) -> dict[str, Any]:
        """
        Return the current state of the task.
        """
        return {
            "task_id": self.task_id,
            "strategy_name": self.name,
            "kind": self.kind,
            "optimization_id": self.optimization_id,
            "status": self.status,
            "percent": self.percent,
            "message": self.message,
            "run_id": self.run_id,
            "error": self.error,
            "completed": self.completed,
            "total": self.total,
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
        # A threading semaphore is used because the slot must stay held
        # until the worker process finishes, which is tracked by a
        # background reader thread rather than an asyncio task.
        self.semaphore: threading.Semaphore = threading.Semaphore(max_concurrent)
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

    def release_slot(self, task: BacktestTask) -> None:
        """
        Release the concurrency slot held by a finished task.
        """
        if not task.slot_held:
            return

        task.slot_held = False
        self.semaphore.release()

    def resolve_lab_path(self, user_id: str, request: dict[str, Any]) -> str:
        """
        Resolve the lab directory of a request.

        The web frontend selects a lab by its name, while the legacy
        ``lab_path`` field is still accepted for compatibility.
        """
        lab_path: str = str(request.get("lab_path", "") or "")

        if lab_path:
            return lab_path

        lab_name: str = str(request.get("lab_name", "") or "default")
        return str(get_user_lab_path(user_id, lab_name))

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

        task: BacktestTask = await self._create_task(
            user_id,
            request["name"],
            KIND_BACKTEST
        )

        if request.get("timeout"):
            task.timeout = int(request["timeout"])

        try:
            lab_path: str = self.resolve_lab_path(user_id, request)
            validate_contract_settings(lab_path, request["vt_symbols"])

            payload: dict[str, Any] = build_payload(
                user_id=user_id,
                name=request["name"],
                lab_path=lab_path,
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
                base_path=str(get_user_strategy_manager_path(user_id)),
                lab_name=str(request.get("lab_name", "") or "")
            )

            self._launch(task, backtest_worker_entry, payload, "正在启动回测")

            return task.snapshot()
        except Exception:
            self.release_slot(task)
            task.status = STATUS_FAILED
            task.message = "回测启动失败"
            raise

    async def start_optimization(
        self,
        user_id: str,
        request: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Start a parameter optimization task in a dedicated process.
        """
        engine: StrategyManagerEngine = StrategyManagerEngine(
            base_path=get_user_strategy_manager_path(user_id)
        )

        source: str = engine.read_source(request["name"])
        assert_safe(source, f"{request['name']}.py")

        task: BacktestTask = await self._create_task(
            user_id,
            request["name"],
            KIND_OPTIMIZATION
        )

        try:
            lab_path: str = self.resolve_lab_path(user_id, request)
            validate_contract_settings(lab_path, request["vt_symbols"])

            payload: dict[str, Any] = build_optimization_payload(
                user_id=user_id,
                name=request["name"],
                lab_path=lab_path,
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
                base_path=str(get_user_strategy_manager_path(user_id)),
                target_name=request["target_name"],
                params=request["params"],
                optimization_id=task.optimization_id,
                lab_name=str(request.get("lab_name", "") or "")
            )

            self._launch(task, optimization_worker_entry, payload, "正在启动参数优化")

            return task.snapshot()
        except Exception:
            self.release_slot(task)
            task.status = STATUS_FAILED
            task.message = "参数优化启动失败"
            raise

    async def _create_task(
        self,
        user_id: str,
        name: str,
        kind: str
    ) -> BacktestTask:
        """
        Wait for a free concurrency slot and register a new task.
        """
        while not self.semaphore.acquire(blocking=False):
            await asyncio.sleep(0.05)

        task_id: str = uuid.uuid4().hex
        task: BacktestTask = BacktestTask(task_id, user_id, name, kind)
        task.slot_held = True
        task.timeout = self.timeout

        if kind == KIND_OPTIMIZATION:
            task.optimization_id = uuid.uuid4().hex[:12]

        self.tasks[task_id] = task
        return task

    def _launch(
        self,
        task: BacktestTask,
        target: Any,
        payload: dict[str, Any],
        message: str
    ) -> None:
        """
        Start the worker process and the reader thread of a task.
        """
        # The spawn context is used explicitly, so that the worker
        # process never inherits the state of the parent process
        context: Any = multiprocessing.get_context("spawn")

        task.queue = context.Queue()
        task.stop_event = context.Event()

        task.process = context.Process(
            target=target,
            args=(payload, task.queue, task.stop_event),
            daemon=True
        )
        task.status = STATUS_RUNNING
        task.message = message
        task.started_at = time.monotonic()

        task.process.start()

        task.reader = threading.Thread(
            target=self.read_messages,
            args=(task,),
            daemon=True
        )
        task.reader.start()

    def read_messages(self, task: BacktestTask) -> None:
        """
        Consume the messages of the worker process.
        """
        assert task.queue is not None

        try:
            while True:
                try:
                    message: tuple = task.queue.get(timeout=0.2)
                except Exception:
                    if task.process and not task.process.is_alive():
                        if task.status == STATUS_RUNNING:
                            task.error = "回测进程异常退出"
                            task.message = "回测失败"
                            task.status = STATUS_FAILED
                            self.notify(task)
                        break

                    if self._check_timeout(task):
                        break

                    continue

                kind: str = message[0]

                if kind == MESSAGE_PROGRESS:
                    percent: int = int(message[1])
                    text: str = str(message[2])
                    task.percent = percent
                    task.message = text

                    if len(message) >= 5:
                        task.completed = int(message[3])
                        task.total = int(message[4])

                    self.notify(task)
                elif kind == MESSAGE_DONE:
                    meta: dict = message[1]
                    task.run_id = str(meta.get("run_id", ""))
                    task.percent = 100
                    task.message = "回测完成" if task.kind == KIND_BACKTEST else "参数优化完成"
                    task.status = STATUS_CANCELLED if task.cancelled else STATUS_FINISHED

                    if len(meta.get("run_ids", [])) > 0:
                        task.completed = len(meta["run_ids"])
                        task.total = task.completed

                    self.notify(task)
                    break
                elif kind == MESSAGE_CANCELLED:
                    meta = message[1] if isinstance(message[1], dict) else {}
                    task.run_id = str(meta.get("run_id", ""))
                    task.message = "回测已取消"
                    task.status = STATUS_CANCELLED
                    self.notify(task)
                    break
                elif kind == MESSAGE_FAILED:
                    task.error = str(message[1])
                    task.message = "回测失败" if task.kind == KIND_BACKTEST else "参数优化失败"
                    task.status = STATUS_FAILED
                    self.notify(task)
                    break
        finally:
            self.release_slot(task)

    def _check_timeout(self, task: BacktestTask) -> bool:
        """
        Fail a task that exceeds its time limit and stop its process.

        Returns True when the task has been stopped by the timeout.
        """
        if task.status != STATUS_RUNNING or not task.timeout:
            return False

        if not task.started_at:
            return False

        if time.monotonic() - task.started_at <= task.timeout:
            return False

        task.error = _("回测超时（超过{}秒）").format(task.timeout)
        task.message = _("回测超时")
        task.status = STATUS_FAILED

        if task.stop_event:
            task.stop_event.set()

        self.notify(task)

        if task.process:
            task.process.join(timeout=5)

            if task.process.is_alive():
                task.process.terminate()

        return True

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
            "kind": task.kind,
            "optimization_id": task.optimization_id,
            "status": task.status,
            "percent": task.percent,
            "message": task.message,
            "run_id": task.run_id,
            "error": task.error,
            "completed": task.completed,
            "total": task.total,
        }

        self.loop.call_soon_threadsafe(runtime.hub.broadcast, message)

    def cancel(self, task_id: str) -> bool:
        """
        Request the cancellation of a running task.
        """
        task: BacktestTask | None = self.tasks.get(task_id)

        if task is None:
            return False

        if task.status in {STATUS_FINISHED, STATUS_FAILED, STATUS_CANCELLED}:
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
            self.release_slot(task)


def recover_stale_runs(data_root: Path | None = None) -> int:
    """
    Mark the runs left in the running state by a previous service as failed.

    The scan covers every user directory, because each user keeps an
    independent strategy manager index. The data root is passed in
    explicitly so that the recovery of a starting runtime never depends
    on the runtime that is still registered globally.
    """
    if data_root is None:
        from ..core.paths import get_data_root

        data_root = get_data_root()

    users_root: Path = Path(data_root).joinpath("users")

    if not users_root.exists():
        return 0

    count: int = 0
    error: str = str(_("服务重启，未完成的任务已标记为失败"))

    for item in users_root.iterdir():
        if not item.is_dir():
            continue

        count += mark_stale_runs(item.joinpath("strategy_manager"), error)

    return count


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
    benchmark_symbol: str = "",
    lab_name: str = "",
    timeout: int = 0
) -> dict[str, Any]:
    """
    Build the request payload of a backtest task.
    """
    return {
        "name": name,
        "lab_path": lab_path,
        "lab_name": lab_name,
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
        "timeout": timeout,
    }
