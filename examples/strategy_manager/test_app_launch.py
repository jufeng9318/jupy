"""
Verify that the strategy manager app is reachable from the main window.

Run with:
    python examples/strategy_manager/test_app_launch.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from vnpy.event import EventEngine
from vnpy.trader.engine import MainEngine
from vnpy.trader.ui import MainWindow, create_qapp
from vnpy.trader.ui.qt import QtWidgets

from vnpy.strategy_manager import StrategyManagerApp


def main() -> int:
    """
    Check the menu wiring and open the widget.
    """
    qapp = create_qapp()

    event_engine = EventEngine()
    main_engine = MainEngine(event_engine)

    main_engine.add_app(StrategyManagerApp)

    main_window = MainWindow(main_engine, event_engine)

    # Check that the app appears in the function menu
    app_menu: QtWidgets.QMenu | None = None
    for action in main_window.menuBar().actions():
        if action.text() == "功能":
            app_menu = action.menu()
            break

    if app_menu is None:
        print("未找到功能菜单")
        return 1

    labels: list[str] = [a.text() for a in app_menu.actions()]
    print("功能菜单:", labels)

    if "策略管理" not in labels:
        print("策略管理未挂载到菜单")
        return 1

    # Open the widget the same way the menu action does
    from importlib import import_module

    ui_module = import_module(StrategyManagerApp.app_module + ".ui")
    widget_class = getattr(ui_module, StrategyManagerApp.widget_name)

    widget = widget_class(main_engine, event_engine)
    widget.resize(1200, 800)
    widget.show()

    qapp.processEvents()

    print("窗口标题:", widget.windowTitle())
    print("Tab 数量:", widget.tabs.count())
    for i in range(widget.tabs.count()):
        print(f"  Tab {i}: {widget.tabs.tabText(i)}")

    print("菜单与窗口挂载正常")

    main_engine.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
