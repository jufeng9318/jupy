"""
Strategy management module for alpha style strategies.
"""

from pathlib import Path

from vnpy.trader.app import BaseApp

from .engine import StrategyManagerEngine, StrategyError
from .recorder import BacktestRecorder


class StrategyManagerApp(BaseApp):
    """
    Strategy management app.
    """

    app_name: str = "strategy_manager"
    app_module: str = __module__
    app_path: Path = Path(__file__).parent
    display_name: str = "策略管理"
    engine_class: type = StrategyManagerEngine
    widget_name: str = "StrategyManagerWidget"
    icon_name: str = str(app_path.joinpath("ui", "strategy.ico"))


__all__ = [
    "StrategyManagerApp",
    "StrategyManagerEngine",
    "StrategyError",
    "BacktestRecorder",
]
