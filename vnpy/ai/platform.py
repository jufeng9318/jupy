"""
Platform access layer of the AI assistant.

The tools need the strategy registry, the backtest scheduler and the user
directories of the web service. They are imported lazily, so that the
package stays importable without the web extra and so that no import
cycle is created between the two packages.
"""

from pathlib import Path
from typing import Any

from vnpy.strategy_manager.engine import StrategyManagerEngine


# The MCP server runs outside the web process, so it pins the user root
# explicitly. The override is only used by the tools, never by the web
# runtime itself.
_user_root_override: Path | None = None
_standalone_engines: dict[str, StrategyManagerEngine] = {}


def set_user_root_override(path: str | Path | None) -> None:
    """
    Pin the user root directory used by the tools.
    """
    global _user_root_override

    _user_root_override = Path(path) if path else None


def reset_platform_state() -> None:
    """
    Drop the cached overrides and engines, used by the tests.
    """
    global _user_root_override

    _user_root_override = None
    _standalone_engines.clear()


def get_user_root(user_id: str) -> Path:
    """
    Return the root directory of a specific user.
    """
    if _user_root_override is not None:
        path: Path = _user_root_override
        path.mkdir(parents=True, exist_ok=True)
        return path

    from vnpy.web.core.paths import get_user_root as web_get_user_root

    return web_get_user_root(user_id)


def get_user_ai_path(user_id: str) -> Path:
    """
    Return the directory holding the ai sessions of a specific user.
    """
    if _user_root_override is not None:
        path: Path = get_user_root(user_id).joinpath("ai_sessions")
        path.mkdir(parents=True, exist_ok=True)
        return path

    from vnpy.web.core.paths import get_user_ai_path as web_get_user_ai_path

    return web_get_user_ai_path(user_id)


def get_user_lab_path(user_id: str, lab_name: str = "default") -> Path:
    """
    Return the alpha lab directory of a specific user.
    """
    if _user_root_override is not None:
        from vnpy.web.core.paths import sanitize_lab_name

        path: Path = get_user_root(user_id).joinpath(
            "lab", sanitize_lab_name(lab_name)
        )
        path.mkdir(parents=True, exist_ok=True)
        return path

    from vnpy.web.core.paths import get_user_lab_path as web_get_user_lab_path

    return web_get_user_lab_path(user_id, lab_name)


def get_strategy_engine(user_id: str) -> StrategyManagerEngine:
    """
    Return the strategy manager engine of a specific user.

    Inside the web process the engine is owned by the runtime. Outside
    of it, such as in the MCP server, a standalone engine is created on
    the pinned user root.
    """
    from vnpy.web.core.runtime import peek_runtime

    runtime = peek_runtime()

    if runtime is not None and _user_root_override is None:
        return runtime.get_strategy_engine(user_id)

    engine: StrategyManagerEngine | None = _standalone_engines.get(user_id)

    if engine is None:
        from vnpy.web.security.ast_guard import assert_safe

        base_path: Path = get_user_root(user_id).joinpath("strategy_manager")
        engine = StrategyManagerEngine(
            base_path=base_path,
            safety_validator=assert_safe,
        )
        _standalone_engines[user_id] = engine

    return engine


def get_backtest_service() -> Any:
    """
    Return the backtest scheduler of the web service.

    The scheduler only exists inside the web process, so ``None`` is
    returned when the tools are called from another process.
    """
    from vnpy.web.core.runtime import peek_runtime

    runtime = peek_runtime()

    if runtime is None:
        return None

    return runtime.backtest_service


def sanitize_lab_name(lab_name: str) -> str:
    """
    Validate a lab name used as a single directory name.
    """
    from vnpy.web.core.paths import sanitize_lab_name as web_sanitize_lab_name

    return web_sanitize_lab_name(lab_name)


def validate_vt_symbol(vt_symbol: str) -> str:
    """
    Validate a contract code used as a file name.
    """
    from vnpy.web.services.lab_service import validate_vt_symbol as web_validate

    _symbol, _exchange, name = web_validate(vt_symbol)
    return name
