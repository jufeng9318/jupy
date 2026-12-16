"""
Tests of the backtest scheduling service of the web service.
"""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from vnpy.alpha.lab import AlphaLab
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
