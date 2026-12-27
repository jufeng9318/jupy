"""
Read only tools inspecting the platform for the AI customer support.

The support needs to answer questions about the real state of the current
user, so these tools expose the overview of the platform and the status
of the trading gateway catalog. They never change anything.
"""

from typing import Any

from pydantic import BaseModel

from .registry import ToolContext, ToolRegistry


class SupportArgs(BaseModel):
    """
    The arguments of the support tools, which need no argument.
    """


def get_platform_overview(context: ToolContext) -> dict[str, Any]:
    """
    Return the platform overview of the current user.
    """
    from ..config import load_ai_config
    from ..platform import get_strategy_engine, get_user_root
    from vnpy.web.core.runtime import peek_runtime

    user_root = get_user_root(context.user_id)
    engine = get_strategy_engine(context.user_id)
    engine.load_setting()
    strategy_names: list[str] = list(engine.get_strategy_names())

    runs: list[dict[str, Any]] = engine.recorder.load_index()
    by_status: dict[str, int] = {}

    for run in runs:
        status: str = str(run.get("status", "unknown"))
        by_status[status] = by_status.get(status, 0) + 1

    recent: list[dict[str, Any]] = [
        {
            "run_id": run.get("run_id", ""),
            "strategy_name": run.get("strategy_name", ""),
            "status": run.get("status", ""),
            "start_time": run.get("start_time", ""),
        }
        for run in runs[:5]
    ]

    lab_root = user_root.joinpath("lab")
    labs: list[str] = []

    if lab_root.exists():
        labs = sorted(item.name for item in lab_root.iterdir() if item.is_dir())

    registered_gateways: list[str] = []
    trading_enabled: bool = False
    runtime: Any = peek_runtime()

    if runtime is not None:
        main_engine: Any = getattr(runtime, "main_engine", None)

        if main_engine is not None:
            registered_gateways = list(main_engine.get_all_gateway_names())

        trading_enabled = bool(runtime.config.trading_enabled)
    else:
        from vnpy.web.core.config import get_config

        trading_enabled = bool(get_config().trading_enabled)

    ai_config = load_ai_config(user_root)

    return {
        "user_id": context.user_id,
        "strategies": {
            "count": len(strategy_names),
            "names": strategy_names[:20],
        },
        "backtests": {
            "total": len(runs),
            "by_status": by_status,
            "recent": recent,
        },
        "labs": labs,
        "gateways": {
            "registered": registered_gateways,
        },
        "trading_enabled": trading_enabled,
        "ai_configured": ai_config.configured,
        "ai_model": ai_config.model if ai_config.configured else "",
    }


def list_gateway_status(context: ToolContext) -> dict[str, Any]:
    """
    Return the trading gateway catalog with the installation status.
    """
    from vnpy.web.core.runtime import peek_runtime
    from vnpy.web.services.gateway_catalog import (
        GATEWAY_SPECS,
        build_catalog,
        current_platform,
    )

    runtime: Any = peek_runtime()
    main_engine: Any = getattr(runtime, "main_engine", None) if runtime is not None else None
    rows: list[dict[str, Any]] = []

    if main_engine is not None:
        for row in build_catalog(main_engine):
            rows.append(_pick_gateway_fields(row))
    else:
        host_platform: str = current_platform()

        for spec in GATEWAY_SPECS:
            rows.append({
                "name": spec.name,
                "display_name": spec.display_name,
                "package": spec.package,
                "products": list(spec.products),
                "platforms": list(spec.platforms),
                "install_command": f"pip install {spec.package}",
                "installed": False,
                "registered": False,
                "ready": False,
                "platform_supported": host_platform in spec.platforms,
            })

    return {
        "total": len(rows),
        "gateways": rows,
    }


def _pick_gateway_fields(row: dict[str, Any]) -> dict[str, Any]:
    """
    Keep the fields of a catalog row that are useful to the model.
    """
    return {
        "name": row.get("name", ""),
        "display_name": row.get("display_name", ""),
        "package": row.get("package", ""),
        "products": row.get("products", []),
        "platforms": row.get("platforms", []),
        "install_command": row.get("install_command", ""),
        "installed": bool(row.get("installed", False)),
        "registered": bool(row.get("registered", False)),
        "ready": bool(row.get("ready", False)),
        "platform_supported": bool(row.get("platform_supported", False)),
    }


def register_support_tools(registry: ToolRegistry) -> None:
    """
    Register the read only support tools.
    """
    registry.register(
        name="get_platform_overview",
        description=(
            "查看当前用户的平台概况：策略数量与名称、回测记录统计与最近记录、"
            "数据目录、已添加的交易接口、实盘开关与模型配置状态。"
            "回答与用户账户当前状态有关的问题前调用。"
        ),
        args_model=SupportArgs,
        handler=get_platform_overview,
    )
    registry.register(
        name="list_gateway_status",
        description=(
            "列出平台支持的交易接口目录及当前状态（是否安装、是否已添加、是否就绪、"
            "是否支持当前操作系统）。回答交易接口添加或连接问题前调用。"
        ),
        args_model=SupportArgs,
        handler=list_gateway_status,
    )
