"""
Launch VeighNa Trader with the strategy manager app.

Run with:
    python examples/strategy_manager/run.py
"""

import sys
from pathlib import Path

# Make sure the local vnpy package is importable
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from vnpy.event import EventEngine
from vnpy.trader.engine import MainEngine
from vnpy.trader.ui import MainWindow, create_qapp

from vnpy_ctastrategy import CtaStrategyApp
from vnpy_ctabacktester import CtaBacktesterApp
from vnpy_datamanager import DataManagerApp
from vnpy.strategy_manager import StrategyManagerApp


def main() -> int:
    """
    Start the trading platform with the strategy manager loaded.
    """
    qapp = create_qapp()

    event_engine = EventEngine()
    main_engine = MainEngine(event_engine)

    main_engine.add_app(CtaStrategyApp)
    main_engine.add_app(CtaBacktesterApp)
    main_engine.add_app(DataManagerApp)
    main_engine.add_app(StrategyManagerApp)

    main_window = MainWindow(main_engine, event_engine)
    main_window.showMaximized()

    qapp.exec()

    return 0


if __name__ == "__main__":
    sys.exit(main())
