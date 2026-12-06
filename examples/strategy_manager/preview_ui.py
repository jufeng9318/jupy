"""
Render the strategy manager widget to an image for visual inspection.

Run with:
    python examples/strategy_manager/preview_ui.py
"""

import sys
from pathlib import Path

from vnpy.trader.ui import QtWidgets, QtGui
from vnpy.trader.engine import MainEngine
from vnpy.event import EventEngine

from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import BacktestRecorder
from vnpy.strategy_manager.ui.widget import StrategyManagerWidget


OUTPUT_DIR: Path = Path(__file__).parent.joinpath("preview")

STRATEGY_SOURCE: str = '''"""
Rank demo alpha strategy.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class RankDemoStrategy(AlphaStrategy):
    """Buy the highest ranked symbol and rebalance daily."""

    top_k: int = 2
    volume: int = 100
    cash_ratio: float = 0.95

    def on_init(self) -> None:
        """Strategy initialization callback"""
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        if not bars:
            return

        ranked: list[str] = sorted(
            bars.keys(),
            key=lambda s: bars[s].close_price,
            reverse=True
        )

        for vt_symbol in ranked:
            target = self.volume if vt_symbol in ranked[:self.top_k] else 0
            self.set_target(vt_symbol, target)

        self.execute_trading(bars, price_add=0.001)
'''


def build_widget(base_path: Path) -> StrategyManagerWidget:
    """
    Build a widget populated with sample data.
    """
    event_engine = EventEngine()
    main_engine = MainEngine(event_engine)
    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)
    engine.base_path = base_path
    engine.strategy_dir = base_path.joinpath("strategies")
    engine.strategy_dir.mkdir(parents=True, exist_ok=True)
    engine.setting_path = engine.base_path.joinpath("strategies.json")
    engine.recorder = BacktestRecorder(engine.base_path)
    engine.strategies = {}
    engine.load_setting()

    main_engine.engines["strategy_manager"] = engine

    widget = StrategyManagerWidget(main_engine, event_engine)

    # Register a sample strategy
    path = engine.create_strategy_file("rank_demo", STRATEGY_SOURCE)
    engine.register_strategy(
        name="rank_demo",
        module_name="rank_demo",
        class_name="RankDemoStrategy",
        file_path=str(path)
    )

    # Register a second one for a fuller list
    path2 = engine.create_strategy_file("momentum_demo", STRATEGY_SOURCE.replace("RankDemo", "MomentumDemo"))
    engine.register_strategy(
        name="momentum_demo",
        module_name="momentum_demo",
        class_name="MomentumDemoStrategy",
        file_path=str(path2)
    )

    # Fake some run history
    for i, (name, ret, sharpe, status) in enumerate([
        ("rank_demo", 18.42, 1.82, "success"),
        ("momentum_demo", 9.15, 1.05, "success"),
        ("rank_demo", -3.21, -0.44, "success"),
        ("momentum_demo", 0.0, 0.0, "failed"),
    ]):
        run_id = engine.recorder.generate_run_id()
        engine.recorder.start_run(run_id, {"strategy_name": name})
        engine.recorder.finish_run(
            run_id,
            stats={
                "total_return": ret,
                "annual_return": ret * 2.1,
                "max_ddpercent": -abs(ret) / 2,
                "sharpe_ratio": sharpe,
                "total_trade_count": 120 + i * 37,
            },
            error="RuntimeError: 模拟失败" if status == "failed" else None
        )

    widget.refresh_strategy_list()
    widget.refresh_run_list()
    widget.strategy_table.selectRow(0)

    return widget


def grab(widget: StrategyManagerWidget, name: str, tab: int = 0) -> None:
    """
    Capture a widget tab into an image file.
    """
    widget.tabs.setCurrentIndex(tab)
    QtWidgets.QApplication.processEvents()

    pixmap: QtGui.QPixmap = widget.grab()
    path: Path = OUTPUT_DIR.joinpath(f"{name}.png")
    pixmap.save(str(path))

    print(f"已保存: {path}")


def setup_fonts() -> None:
    """
    Load the CJK font explicitly, as headless Qt platforms may not
    enumerate the system fonts.
    """
    from vnpy.trader.ui import QtGui

    for path in [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simsun.ttc"),
    ]:
        if path.exists():
            QtGui.QFontDatabase.addApplicationFont(str(path))


def main() -> int:
    """
    Render the previews.
    """
    import shutil

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    base_path = OUTPUT_DIR.joinpath("workspace")

    if base_path.exists():
        shutil.rmtree(base_path)

    QtWidgets.QApplication(sys.argv)
    setup_fonts()

    widget = build_widget(base_path)
    widget.resize(1400, 900)
    widget.show()

    QtWidgets.QApplication.processEvents()

    grab(widget, "01_source", 0)
    grab(widget, "02_params", 1)
    grab(widget, "03_backtest", 2)
    grab(widget, "04_runs", 3)

    # Close the engine so that the event thread stops and the process exits
    widget.main_engine.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
