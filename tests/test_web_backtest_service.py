"""
Tests of the backtest scheduling service of the web service.
"""

import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from vnpy.alpha.lab import AlphaLab
from vnpy.web.bridge.hub import EventHub, Subscriber
from vnpy.web.services import backtest_service as bs


@contextmanager
def mocked_service(**kwargs: Any) -> Iterator[bs.BacktestService]:
    """
    Build a backtest service with mocked worker processes.
    """
    fake_engine = MagicMock()
    fake_engine.read_source.return_value = "class Demo(AlphaStrategy):\n    pass\n"

    with (
        patch.object(bs, "StrategyManagerEngine", return_value=fake_engine),
        patch.object(bs, "assert_safe"),
        patch.object(bs, "get_user_strategy_manager_path", return_value="/tmp"),
        patch.object(bs, "validate_contract_settings"),
        patch.object(bs.multiprocessing, "get_context") as get_context,
        patch.object(bs.threading, "Thread") as thread_cls,
    ):
        process = MagicMock()
        process.is_alive.return_value = True
        context = MagicMock()
        context.Queue.return_value = MagicMock()
        context.Event.return_value = MagicMock()
        context.Process.return_value = process
        get_context.return_value = context
        thread_cls.return_value = MagicMock()

        yield bs.BacktestService(**kwargs)


def make_request() -> dict[str, Any]:
    """
    Build a valid backtest request payload.
    """
    return bs.build_request(
        name="demo",
        lab_path="/tmp/lab",
        vt_symbols=["600000.SSE"],
        interval="d",
        start=datetime(2020, 1, 1),
        end=datetime(2020, 1, 10),
    )


def test_queue_returns_pending_and_promotes_in_fifo_order() -> None:
    """
    A busy service queues new tasks in arrival order and reports the position.
    """
    async def run() -> None:
        with mocked_service(max_concurrent=1, max_queued=2) as service:
            first = await service.start("user-a", make_request())
            assert first["status"] == "running"
            assert service.get_task(first["task_id"]).slot_held is True

            second = await service.start("user-a", make_request())
            assert second["status"] == "pending"
            assert second["queue_position"] == 1

            third = await service.start("user-b", make_request())
            assert third["status"] == "pending"
            assert third["queue_position"] == 2

            with pytest.raises(ValueError, match="排队任务过多"):
                await service.start("user-b", make_request())

            service.release_slot(service.get_task(first["task_id"]))

            second_task = service.get_task(second["task_id"])
            assert second_task.status == "running"
            assert second_task.slot_held is True
            assert service.get_task(third["task_id"]).queue_position == 1

            service.release_slot(second_task)

            third_task = service.get_task(third["task_id"])
            assert third_task.status == "running"
            assert third_task.slot_held is True

    asyncio.run(run())


def test_pending_task_can_be_cancelled_before_start() -> None:
    """
    Cancelling a queued task removes it without starting a worker.
    """
    async def run() -> None:
        with mocked_service(max_concurrent=1) as service:
            first = await service.start("user-a", make_request())
            second = await service.start("user-a", make_request())

            assert service.cancel(second["task_id"]) is True
            second_task = service.get_task(second["task_id"])
            assert second_task.status == "cancelled"
            assert second_task.slot_held is False
            assert second_task.process is None

            service.release_slot(service.get_task(first["task_id"]))

            assert second_task.status == "cancelled"
            assert second_task.process is None
            assert service.cancel(second["task_id"]) is False

    asyncio.run(run())


def test_finished_tasks_are_purged_after_ttl() -> None:
    """
    The snapshots of finished tasks are dropped once their retention expires.
    """
    with mocked_service(task_ttl=0.05) as service:
        finished = bs.BacktestTask("finished", "user-a", "demo")
        finished.status = bs.STATUS_FINISHED
        finished.finished_at = time.monotonic() - 1

        running = bs.BacktestTask("running", "user-a", "demo")
        running.status = bs.STATUS_RUNNING
        running.slot_held = True

        service.tasks[finished.task_id] = finished
        service.tasks[running.task_id] = running

        assert service.get_task("finished") is None
        assert service.get_task("running") is running
        assert service.list_tasks("user-a") == [running.snapshot()]


def test_progress_is_broadcast_only_to_task_owner() -> None:
    """
    Backtest progress must never reach the subscribers of another user.
    """
    async def run() -> None:
        hub: EventHub = EventHub()
        alice: Subscriber = Subscriber(user_id="alice")
        bob: Subscriber = Subscriber(user_id="bob")
        hub.subscribe(alice)
        hub.subscribe(bob)

        runtime = MagicMock()
        runtime.hub = hub

        service: bs.BacktestService = bs.BacktestService()
        service.bind_loop(asyncio.get_running_loop())

        task: bs.BacktestTask = bs.BacktestTask("task-1", "alice", "demo")
        task.message = "回测中"

        with patch("vnpy.web.core.runtime.get_runtime", return_value=runtime):
            service.notify(task)
            await asyncio.sleep(0.05)

        assert alice.queue.qsize() == 1

        message: dict[str, Any] = alice.queue.get_nowait()
        assert message["type"] == "backtest_progress"
        assert message["task_id"] == "task-1"
        assert message["queue_position"] == 0
        assert bob.queue.qsize() == 0

    asyncio.run(run())


def test_task_access_is_limited_to_owner() -> None:
    """
    A task snapshot and its cancellation are only visible to its owner.
    """
    from fastapi import HTTPException

    from vnpy.web.routers import backtest_router

    task: bs.BacktestTask = bs.BacktestTask("task-1", "alice", "demo")
    fake_service = MagicMock()
    fake_service.get_task.return_value = task
    fake_runtime = MagicMock()
    fake_runtime.backtest_service = fake_service

    with patch.object(backtest_router, "get_runtime", return_value=fake_runtime):
        assert backtest_router.get_task("task-1", user_id="alice")["task_id"] == "task-1"

        with pytest.raises(HTTPException) as exc_info:
            backtest_router.get_task("task-1", user_id="bob")
        assert exc_info.value.status_code == 404

        with pytest.raises(HTTPException) as cancel_exc:
            backtest_router.cancel_task("task-1", user_id="bob")
        assert cancel_exc.value.status_code == 404
        fake_service.cancel.assert_not_called()


def test_validate_contract_settings(tmp_path: Path) -> None:
    """
    Missing or incomplete contract settings must be rejected before running.
    """
    with pytest.raises(ValueError, match="缺少合约参数配置"):
        bs.validate_contract_settings(str(tmp_path), ["600000.SSE"])

    lab: AlphaLab = AlphaLab(str(tmp_path))
    lab.add_contract_setting("600000.SSE", 0.0001, 0.0001, 100, 0.01)
    bs.validate_contract_settings(str(tmp_path), ["600000.SSE"])

    path: Path = tmp_path / "contract.json"
    contracts: dict = json.loads(path.read_text(encoding="UTF-8"))
    contracts["600000.SSE"].pop("pricetick")
    path.write_text(json.dumps(contracts), encoding="UTF-8")

    with pytest.raises(ValueError, match="合约参数配置不完整"):
        bs.validate_contract_settings(str(tmp_path), ["600000.SSE"])
