"""
Read only tools inspecting the data of the platform.

The tools answer the questions a researcher asks before a backtest: which
labs exist, which contracts are available, how complete is the data and
which bar periods can be built from it.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from ..errors import ToolError
from ..profiling import ProfileError, build_profile
from .registry import ToolContext, ToolRegistry


class LabNameArgs(BaseModel):
    """
    The arguments of the lab tools.
    """

    lab_name: str = Field(default="default", description="数据目录名称，默认 default")


class ContractArgs(BaseModel):
    """
    The arguments of the contract list tool.
    """

    lab_name: str = Field(default="default", description="数据目录名称")


class ProfileArgs(BaseModel):
    """
    The arguments of the profiling tool.
    """

    vt_symbols: list[str] = Field(
        default_factory=list,
        description="需要分析的合约代码列表，例如 IF888.CFFEX"
    )
    lab_name: str = Field(default="default", description="数据目录名称")
    interval: str = Field(default="d", description="K线周期：d / 1m / 5m / 15m / 1h")
    start: str = Field(default="", description="开始时间，格式 2024-01-01 或 2024-01-01 09:00:00")
    end: str = Field(default="", description="结束时间，留空表示至今")


class SignalArgs(BaseModel):
    """
    The arguments of the signal list tool.
    """

    lab_name: str = Field(default="default", description="数据目录名称")


def parse_datetime_arg(text: str, default: datetime | None = None) -> datetime:
    """
    Parse a datetime argument of a tool.
    """
    value: str = text.strip()

    if not value:
        if default is None:
            raise ToolError("invalid_arguments", "时间不能为空")
        return default

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue

    raise ToolError("invalid_arguments", f"无法解析时间：{value}")


def list_labs(context: ToolContext, lab_name: str = "default") -> dict[str, Any]:
    """
    List the data directories available to the current user.
    """
    from ..platform import get_user_root

    root = get_user_root(context.user_id)
    lab_root = root.joinpath("lab")

    if not lab_root.exists():
        return {"labs": []}

    labs: list[dict[str, Any]] = []

    for item in sorted(lab_root.iterdir()):
        if not item.is_dir():
            continue

        labs.append({
            "lab_name": item.name,
            "has_daily": item.joinpath("daily").exists(),
            "has_minute": item.joinpath("minute").exists(),
            "has_signal": item.joinpath("signal").exists(),
        })

    return {"labs": labs}


def list_contracts(context: ToolContext, lab_name: str = "default") -> dict[str, Any]:
    """
    List the contracts and the bar periods stored in a data directory.
    """
    from ..platform import get_user_lab_path

    lab_path = str(get_user_lab_path(context.user_id, lab_name))

    try:
        from vnpy.web.services.lab_service import list_bars

        daily: list[str] = list_bars(lab_path, "d")
        minute: list[str] = list_bars(lab_path, "1m")
    except Exception as e:
        raise ToolError("tool_failed", f"读取数据目录失败：{e}") from e

    return {
        "lab_name": lab_name,
        "daily_contracts": daily,
        "minute_contracts": minute,
        "total": len(set(daily) | set(minute)),
    }


def profile_data(
    context: ToolContext,
    vt_symbols: list[str],
    lab_name: str = "default",
    interval: str = "d",
    start: str = "",
    end: str = ""
) -> dict[str, Any]:
    """
    Build the data profile of the given contracts.
    """
    from ..platform import get_user_lab_path

    if not vt_symbols:
        raise ToolError("invalid_arguments", "请至少提供一个合约代码")

    start_dt: datetime = parse_datetime_arg(start, datetime(1990, 1, 1))
    end_dt: datetime = parse_datetime_arg(end, datetime.now())

    lab_path = str(get_user_lab_path(context.user_id, lab_name))

    try:
        report: dict[str, Any] = build_profile(
            lab_path, vt_symbols, interval, start_dt, end_dt
        )
    except ProfileError as e:
        raise ToolError("invalid_arguments", str(e)) from e

    return report


def list_signals(context: ToolContext, lab_name: str = "default") -> dict[str, Any]:
    """
    List the signal files stored in a data directory.
    """
    from ..platform import get_user_lab_path

    lab_path = str(get_user_lab_path(context.user_id, lab_name))

    try:
        from vnpy.web.services.lab_service import list_signals as web_list_signals

        signals: list[str] = web_list_signals(lab_path)
    except Exception as e:
        raise ToolError("tool_failed", f"读取信号文件失败：{e}") from e

    return {"lab_name": lab_name, "signals": signals}


def register_data_tools(registry: ToolRegistry) -> None:
    """
    Register the data tools.
    """
    registry.register(
        name="list_labs",
        description=(
            "列出当前用户可用的数据目录（AlphaLab）。"
            "返回每个目录的名称，以及是否包含日线、分钟线和信号文件。"
            "在选择回测数据集之前调用。"
        ),
        args_model=LabNameArgs,
        handler=list_labs,
    )
    registry.register(
        name="list_contracts",
        description=(
            "列出指定数据目录中已有的合约代码与可用K线周期。"
            "数据目录只存日线和1分钟线，更长周期由分钟线聚合。"
            "在分析数据或配置回测之前调用。"
        ),
        args_model=ContractArgs,
        handler=list_contracts,
    )
    registry.register(
        name="profile_data",
        description=(
            "分析指定合约在某个区间内的数据质量，返回覆盖率、缺失区间、"
            "价格与成交统计、无效K线数量、可用的K线周期，以及合约参数是否齐全。"
            "在判断某个回测区间是否可用之前调用，结论必须基于本工具的真实计算。"
        ),
        args_model=ProfileArgs,
        handler=profile_data,
        timeout=120.0,
    )
    registry.register(
        name="list_signals",
        description=(
            "列出指定数据目录中可用的模型信号文件。"
            "信号文件可以作为回测的输入，需要先知道有哪些信号可选。"
        ),
        args_model=SignalArgs,
        handler=list_signals,
    )
