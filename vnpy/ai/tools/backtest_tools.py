"""
Tools reading the backtest records and starting a backtest.

The backtest is started through the existing backtest service, so it runs
in a dedicated process with the same concurrency slots, the same timeout
and the same cancellation as a backtest started from the web page.
"""

from typing import Any

from pydantic import BaseModel, Field

from ..errors import ToolError
from .registry import Access, Danger, ToolContext, ToolRegistry


class RunListArgs(BaseModel):
    """
    The arguments of the run list tool.
    """

    limit: int = Field(default=20, description="返回的记录条数上限")


class RunIdArgs(BaseModel):
    """
    The arguments of the tools addressing a single run.
    """

    run_id: str = Field(description="回测记录编号")
    include_logs: bool = Field(default=True, description="是否返回策略日志")


class RunLogsArgs(BaseModel):
    """
    The arguments of the run log tool.
    """

    run_id: str = Field(description="回测记录编号")
    tail: int = Field(default=100, description="返回最后多少行，0 表示全部")


class BacktestArgs(BaseModel):
    """
    The arguments of the backtest tool.
    """

    name: str = Field(description="要回测的策略名称")
    vt_symbols: list[str] = Field(default_factory=list, description="回测的合约代码列表")
    lab_name: str = Field(default="default", description="数据目录名称")
    interval: str = Field(default="d", description="K线周期：d / 1m / 5m / 15m / 1h")
    start: str = Field(default="", description="开始时间")
    end: str = Field(default="", description="结束时间")
    signal_name: str = Field(default="", description="使用的信号文件名称，可留空")
    setting: dict[str, Any] = Field(default_factory=dict, description="策略参数")
    capital: int = Field(default=1_000_000, description="初始资金")
    timeout: int = Field(default=0, description="超时秒数，0 表示使用服务默认值")


def list_backtest_runs(context: ToolContext, limit: int = 20) -> dict[str, Any]:
    """
    List the backtest records of the current user.
    """
    from ..platform import get_strategy_engine

    engine = get_strategy_engine(context.user_id)
    runs: list[dict[str, Any]] = engine.recorder.load_index()

    return {"runs": runs[:limit], "total": len(runs)}


def get_backtest_result(
    context: ToolContext,
    run_id: str,
    include_logs: bool = True
) -> dict[str, Any]:
    """
    Read the result of a backtest record.

    A failed run reports its error and the tail of the strategy log, so
    that a broken strategy is never presented as a successful one with
    empty metrics.
    """
    from ..platform import get_strategy_engine

    engine = get_strategy_engine(context.user_id)
    recorder = engine.recorder

    meta: dict[str, Any] | None = recorder.load_run(run_id)

    if meta is None:
        raise ToolError("not_found", f"找不到回测记录{run_id}")

    stats: dict[str, Any] = recorder.load_stats(run_id) or {}
    status: str = str(meta.get("status", ""))

    result: dict[str, Any] = {
        "run_id": run_id,
        "status": status,
        "strategy_name": meta.get("strategy_name", ""),
        "interval": meta.get("interval", ""),
        "start": meta.get("start", ""),
        "end": meta.get("end", ""),
        "setting": meta.get("setting", {}),
        "stats": stats,
    }

    if status == "failed":
        error: str = str(meta.get("error", ""))
        result["error"] = error
        result["error_summary"] = error.strip().splitlines()[-1] if error.strip() else ""
        result["logs"] = read_run_logs(recorder, run_id, tail=30) if include_logs else []
        return result

    if status == "cancelled":
        result["error"] = str(meta.get("error", "回测已被用户取消"))
        result["logs"] = read_run_logs(recorder, run_id, tail=30) if include_logs else []
        return result

    daily = recorder.load_daily(run_id)

    if daily is not None and not daily.is_empty():
        result["total_days"] = daily.height

    if include_logs:
        result["logs"] = read_run_logs(recorder, run_id, tail=30)

    return result


def read_run_logs(recorder: Any, run_id: str, tail: int = 0) -> list[str]:
    """
    Read the strategy log of a backtest record.
    """
    path = recorder.get_run_dir(run_id).joinpath("logs.txt")

    if not path.exists():
        return []

    with open(path, encoding="UTF-8") as f:
        lines: list[str] = [line.rstrip("\n") for line in f]

    if tail and len(lines) > tail:
        return lines[-tail:]

    return lines


def read_run_logs_tool(
    context: ToolContext,
    run_id: str,
    tail: int = 100
) -> dict[str, Any]:
    """
    Read the strategy log archived with a backtest record.
    """
    from ..platform import get_strategy_engine

    recorder = get_strategy_engine(context.user_id).recorder

    if recorder.load_run(run_id) is None:
        raise ToolError("not_found", f"找不到回测记录{run_id}")

    lines: list[str] = read_run_logs(recorder, run_id, tail=tail)

    return {
        "run_id": run_id,
        "lines": lines,
        "content": "\n".join(lines),
    }


async def request_backtest(
    context: ToolContext,
    name: str,
    vt_symbols: list[str],
    lab_name: str = "default",
    interval: str = "d",
    start: str = "",
    end: str = "",
    signal_name: str = "",
    setting: dict[str, Any] | None = None,
    capital: int = 1_000_000,
    timeout: int = 0
) -> dict[str, Any]:
    """
    Start a backtest of a registered strategy.

    The backtest runs in a dedicated process, so the call returns as soon
    as the task is started. The result is read with
    ``get_backtest_result``.
    """
    from datetime import datetime

    from ..platform import get_backtest_service, get_strategy_engine
    from .data_tools import parse_datetime_arg

    service = get_backtest_service()

    if service is None:
        raise ToolError(
            "unavailable",
            "当前进程未运行Web服务，无法启动回测，请在Web面板中执行"
        )

    engine = get_strategy_engine(context.user_id)

    if name not in engine.get_strategy_names():
        raise ToolError("not_found", f"策略{name}不存在")

    if not vt_symbols:
        raise ToolError("invalid_arguments", "请至少选择一个回测合约")

    start_dt: datetime = parse_datetime_arg(start, datetime(1990, 1, 1))
    end_dt: datetime = parse_datetime_arg(end, datetime.now())

    payload: dict[str, Any] = {
        "name": name,
        "lab_path": "",
        "lab_name": lab_name,
        "vt_symbols": list(vt_symbols),
        "interval": interval,
        "start": start_dt.isoformat(),
        "end": end_dt.isoformat(),
        "signal_name": signal_name,
        "setting": dict(setting or {}),
        "capital": int(capital),
        "risk_free": 0,
        "annual_days": 240,
        "benchmark_symbol": "",
        "timeout": int(timeout),
    }

    try:
        snapshot: dict[str, Any] = await service.start(context.user_id, payload)
    except Exception as e:
        raise ToolError("backtest_failed", f"回测启动失败：{e}") from e

    return {
        "task_id": snapshot.get("task_id", ""),
        "status": snapshot.get("status", ""),
        "message": snapshot.get("message", ""),
        "note": "回测已在独立进程中启动，请用 get_backtest_result 读取结果",
    }


def register_backtest_tools(registry: ToolRegistry) -> None:
    """
    Register the backtest tools.
    """
    registry.register(
        name="list_backtest_runs",
        description=(
            "列出当前用户的回测记录，包含状态与核心指标。"
            "在分析历史结果或比较不同参数的表现之前调用。"
        ),
        args_model=RunListArgs,
        handler=list_backtest_runs,
    )
    registry.register(
        name="get_backtest_result",
        description=(
            "读取某次回测记录的完整结果，包含统计指标、逐日数据条数、"
            "失败时的错误信息与策略日志。"
            "判断策略是否可用时必须调用本工具，不能凭猜测下结论。"
        ),
        args_model=RunIdArgs,
        handler=get_backtest_result,
    )
    registry.register(
        name="read_run_logs",
        description=(
            "读取某次回测记录归档的策略日志，用于诊断回测失败或分析交易行为。"
        ),
        args_model=RunLogsArgs,
        handler=read_run_logs_tool,
    )
    registry.register(
        name="request_backtest",
        description=(
            "对某个已注册策略启动一次回测。回测在独立子进程中运行，"
            "可以通过 task_id 查询进度与结果。"
            "只有在策略源码已经由用户确认写入策略目录后才能调用。"
        ),
        args_model=BacktestArgs,
        handler=request_backtest,
        access=Access.WRITE,
        danger=Danger.CONFIRM_REQUIRED,
        timeout=300.0,
    )
