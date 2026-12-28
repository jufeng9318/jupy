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
from collections import deque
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

# Statuses that never change again
TERMINAL_STATUSES: set[str] = {STATUS_FINISHED, STATUS_FAILED, STATUS_CANCELLED}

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
        # Position in the pending queue, 0 when not waiting
        self.queue_position: int = 0

        self.started_at: float = 0.0
        self.finished_at: float = 0.0
        self.timeout: int = 0

        # Launch arguments kept for a pending task until a slot is free
        self._launch_args: tuple[Any, dict[str, Any], str] | None = None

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
            "queue_position": self.queue_position,
        }


class BacktestService:
    """
    Schedule and track the backtest tasks of the web service.
    """

    def __init__(
        self,
        max_concurrent: int = 2,
        timeout: int = 2 * 3600,
        max_queued: int = 20,
        task_ttl: float = 3600
    ) -> None:
        """
        Constructor.
        """
        self.tasks: dict[str, BacktestTask] = {}
        self.max_concurrent: int = max(1, int(max_concurrent))
        self.max_queued: int = max(0, int(max_queued))
        self.timeout: int = timeout
        self.task_ttl: float = float(task_ttl)
        # A threading lock protects the slots and the pending queue, because
        # the slot must stay held until the worker process finishes, which is
        # tracked by a background reader thread rather than an asyncio task.
        self._lock: threading.Lock = threading.Lock()
        self._active_slots: int = 0
        self._pending: deque[BacktestTask] = deque()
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
        self._purge_expired()
        return self.tasks.get(task_id)

    def list_tasks(self, user_id: str) -> list[dict[str, Any]]:
        """
        Return the tasks of a specific user.
        """
        # Drop the finished tasks first, so a long running service does not
        # keep the snapshots of every historical task forever
        self._purge_expired()

        with self._lock:
            tasks: list[BacktestTask] = [
                task for task in self.tasks.values()
                if task.user_id == user_id
            ]

        return [task.snapshot() for task in tasks]

    def _purge_expired(self) -> None:
        """
        Remove the finished tasks whose retention time has expired.
        """
        if self.task_ttl <= 0:
            return

        now: float = time.monotonic()

        with self._lock:
            expired: list[str] = [
                task_id
                for task_id, task in self.tasks.items()
                if task.finished_at and now - task.finished_at > self.task_ttl
            ]

            for task_id in expired:
                self.tasks.pop(task_id, None)

    def _reindex_pending_locked(self) -> list[BacktestTask]:
        """
        Refresh the queue position and message of the pending tasks.

        The caller must hold the lock and notify the returned tasks once the
        lock has been released.
        """
        updated: list[BacktestTask] = []

        for index, task in enumerate(self._pending, start=1):
            if task.queue_position == index:
                continue

            task.queue_position = index
            task.message = f"排队中（第{index}位）"
            updated.append(task)

        return updated

    def release_slot(self, task: BacktestTask) -> None:
        """
        Release the concurrency slot held by a finished task.

        The freed slot is handed to the first pending task in arrival order.
        """
        next_task: BacktestTask | None = None
        next_args: tuple[Any, dict[str, Any], str] | None = None
        updated: list[BacktestTask] = []

        with self._lock:
            if not task.slot_held:
                return

            task.slot_held = False
            self._active_slots = max(0, self._active_slots - 1)

            if self._pending:
                next_task = self._pending.popleft()
                self._active_slots += 1
                next_task.slot_held = True
                next_task.queue_position = 0
                next_args = next_task._launch_args
                next_task._launch_args = None
                updated = self._reindex_pending_locked()

        for pending_task in updated:
            self.notify(pending_task)

        if next_task is not None and next_args is not None:
            self._launch_queued(next_task, next_args)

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

        # Validate before queueing, so an invalid request fails immediately
        lab_path: str = self.resolve_lab_path(user_id, request)
        validate_contract_settings(lab_path, request["vt_symbols"])

        timeout: int = int(request["timeout"]) if request.get("timeout") else self.timeout
        task: BacktestTask = self._new_task(
            user_id,
            request["name"],
            KIND_BACKTEST,
            timeout
        )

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

        return self._submit(task, backtest_worker_entry, payload, "正在启动回测")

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

        lab_path: str = self.resolve_lab_path(user_id, request)
        validate_contract_settings(lab_path, request["vt_symbols"])

        task: BacktestTask = self._new_task(
            user_id,
            request["name"],
            KIND_OPTIMIZATION,
            self.timeout
        )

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

        return self._submit(task, optimization_worker_entry, payload, "正在启动参数优化")

    def _new_task(
        self,
        user_id: str,
        name: str,
        kind: str,
        timeout: int
    ) -> BacktestTask:
        """
        Build the state of a task before it is registered.
        """
        task_id: str = uuid.uuid4().hex
        task: BacktestTask = BacktestTask(task_id, user_id, name, kind)
        task.timeout = timeout

        if kind == KIND_OPTIMIZATION:
            task.optimization_id = uuid.uuid4().hex[:12]

        return task

    def _submit(
        self,
        task: BacktestTask,
        target: Any,
        payload: dict[str, Any],
        message: str
    ) -> dict[str, Any]:
        """
        Start a task in a free slot or append it to the pending queue.

        A queued task returns immediately with its queue position, so the
        request never blocks while an earlier task is still running.
        """
        self._purge_expired()

        with self._lock:
            if self._active_slots < self.max_concurrent:
                self._active_slots += 1
                task.slot_held = True
            else:
                if len(self._pending) >= self.max_queued:
                    raise ValueError(
                        f"排队任务过多（最多{self.max_queued}个），请稍后再试"
                    )

                task.status = STATUS_PENDING
                task.queue_position = len(self._pending) + 1
                task.message = f"排队中（第{task.queue_position}位）"
                task._launch_args = (target, payload, message)
                self._pending.append(task)

            self.tasks[task.task_id] = task

        if task.slot_held:
            try:
                self._launch(task, target, payload, message)
            except Exception:
                self.release_slot(task)
                task.status = STATUS_FAILED
                task.message = "回测启动失败" if task.kind == KIND_BACKTEST else "参数优化启动失败"
                task.finished_at = time.monotonic()
                self.notify(task)
                raise
        else:
            self.notify(task)

        return task.snapshot()

    def _launch_queued(
        self,
        task: BacktestTask,
        args: tuple[Any, dict[str, Any], str]
    ) -> None:
        """
        Launch a pending task that has just been granted a slot.
        """
        if task.cancelled:
            task.status = STATUS_CANCELLED
            task.message = "已取消"
            task.finished_at = time.monotonic()
            self.notify(task)
            self.release_slot(task)
            return

        target, payload, message = args

        try:
            self._launch(task, target, payload, message)
        except Exception as e:
            task.error = str(e)
            task.status = STATUS_FAILED
            task.message = "回测启动失败" if task.kind == KIND_BACKTEST else "参数优化启动失败"
            task.finished_at = time.monotonic()
            self.notify(task)
            self.release_slot(task)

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

        if task.cancelled and task.stop_event:
            task.stop_event.set()

        task.reader = threading.Thread(
            target=self.read_messages,
            args=(task,),
            daemon=True
        )
        task.reader.start()

        self.notify(task)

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
            if task.status in TERMINAL_STATUSES and not task.finished_at:
                task.finished_at = time.monotonic()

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
        Forward the task state to the websocket subscribers of its owner.

        The progress carries the strategy name and the run id, so it must
        never reach the subscribers of another user.
        """
        if not self.loop or self.loop.is_closed():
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
            "queue_position": task.queue_position,
        }

        try:
            self.loop.call_soon_threadsafe(
                runtime.hub.broadcast_to_user,
                task.user_id,
                message
            )
        except RuntimeError:
            pass

    def cancel(self, task_id: str) -> bool:
        """
        Request the cancellation of a pending or running task.
        """
        task: BacktestTask | None = self.tasks.get(task_id)

        if task is None:
            return False

        updated: list[BacktestTask] = []
        cancelled_in_queue: bool = False

        with self._lock:
            if task.status in TERMINAL_STATUSES:
                return False

            if task in self._pending:
                self._pending.remove(task)
                task.cancelled = True
                task.status = STATUS_CANCELLED
                task.message = "已取消排队"
                task.queue_position = 0
                task.finished_at = time.monotonic()
                updated = self._reindex_pending_locked()
                cancelled_in_queue = True
            else:
                task.cancelled = True
                task.message = "正在取消"

        if cancelled_in_queue:
            self.notify(task)

            for pending_task in updated:
                self.notify(pending_task)

            return True

        if task.stop_event:
            task.stop_event.set()

        return True

    def cleanup(self) -> None:
        """
        Terminate the running tasks and cancel the pending ones.
        """
        with self._lock:
            pending: list[BacktestTask] = list(self._pending)
            self._pending.clear()

            for task in pending:
                task.cancelled = True
                task.status = STATUS_CANCELLED
                task.message = "服务关闭，排队任务已取消"
                task.queue_position = 0
                task.finished_at = time.monotonic()

            tasks: list[BacktestTask] = list(self.tasks.values())

        for task in tasks:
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
