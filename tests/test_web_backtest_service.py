"""
Tests of the backtest scheduling service of the web service.
"""

import asyncio
from datetime import datetime
from unittest.mock import MagicMock, patch

from vnpy.web.services import backtest_service as bs


def test_concurrency_slot_covers_whole_task() -> None:
    """
    The concurrency slot must stay held until the worker finishes.
    """
    async def run() -> None:
        fake_engine = MagicMock()
        fake_engine.read_source.return_value = "class Demo(AlphaStrategy):\n    pass\n"

        with (
            patch.object(bs, "StrategyManagerEngine", return_value=fake_engine),
            patch.object(bs, "assert_safe"),
            patch.object(bs, "get_user_strategy_manager_path", return_value="/tmp"),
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

            service = bs.BacktestService(max_concurrent=1)
            request = bs.build_request(
                name="demo",
                lab_path="/tmp/lab",
                vt_symbols=["600000.SSE"],
                interval="d",
                start=datetime(2020, 1, 1),
                end=datetime(2020, 1, 10),
            )

            first = await asyncio.wait_for(service.start("user-a", request), timeout=2)
            assert first["status"] == "running"
            assert service.get_task(first["task_id"]).slot_held is True

            second_task = asyncio.create_task(service.start("user-a", request))
            await asyncio.sleep(0.2)
            assert not second_task.done()

            service.release_slot(service.get_task(first["task_id"]))
            second = await asyncio.wait_for(second_task, timeout=2)

            assert second["status"] == "running"
            assert first["task_id"] != second["task_id"]

    asyncio.run(run())
