"""
Render the full main window with the strategy manager loaded.

Run with:
    python examples/strategy_manager/preview_app.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from vnpy.event import EventEngine
from vnpy.trader.engine import MainEngine
from vnpy.trader.ui import MainWindow, create_qapp

from vnpy.strategy_manager import StrategyManagerApp


OUTPUT_DIR: Path = Path(__file__).parent.joinpath("preview")


def main() -> int:
    """
    Capture the main window with the strategy manager open.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    qapp = create_qapp()

    event_engine = EventEngine()
    main_engine = MainEngine(event_engine)

    main_engine.add_app(StrategyManagerApp)

    main_window = MainWindow(main_engine, event_engine)
    main_window.resize(1600, 900)
    main_window.show()

    qapp.processEvents()

    # Open the strategy manager window
    from importlib import import_module

    ui_module = import_module(StrategyManagerApp.app_module + ".ui")
    widget_class = getattr(ui_module, StrategyManagerApp.widget_name)

    widget = widget_class(main_engine, event_engine)
    widget.resize(1400, 880)
    widget.show()

    qapp.processEvents()

    path = OUTPUT_DIR.joinpath("05_main_window.png")
    widget.grab().save(str(path))
    print(f"已保存: {path}")

    main_engine.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
