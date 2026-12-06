"""
Verify the strategy manager widget in a real Qt application.
"""

from pathlib import Path

import pytest

from vnpy.trader.ui import QtWidgets

from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import BacktestRecorder
from vnpy.strategy_manager.ui.widget import StrategyManagerWidget


STRATEGY_SOURCE: str = '''"""
Demo strategy for ui test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class DemoStrategy(AlphaStrategy):
    """Demo strategy"""

    top_k: int = 5
    ratio: float = 0.5
    label: str = "demo"
    enabled: bool = True

    def on_init(self) -> None:
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        pass

    def on_trade(self, trade: TradeData) -> None:
        pass
'''


@pytest.fixture(scope="module")
def qapp():
    """
    Create a Qt application instance.
    """
    app = QtWidgets.QApplication.instance()

    if app is None:
        app = QtWidgets.QApplication([])

    return app


@pytest.fixture
def widget(qapp, tmp_path: Path, monkeypatch) -> StrategyManagerWidget:
    """
    Create a strategy manager widget with an isolated storage path.
    """
    from vnpy.trader.engine import MainEngine
    from vnpy.event import EventEngine

    event_engine = EventEngine()
    main_engine = MainEngine(event_engine)

    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)
    engine.base_path = tmp_path
    engine.strategy_dir = tmp_path.joinpath("strategies")
    engine.strategy_dir.mkdir(parents=True, exist_ok=True)
    engine.setting_path = engine.base_path.joinpath("strategies.json")
    engine.recorder = BacktestRecorder(engine.base_path)
    engine.strategies = {}
    engine.load_setting()

    main_engine.engines["strategy_manager"] = engine

    w = StrategyManagerWidget(main_engine, event_engine)

    yield w

    w.close()
    main_engine.close()


def test_widget_constructs(widget: StrategyManagerWidget) -> None:
    """
    The widget must build without error.
    """
    assert widget.windowTitle() == "策略管理"
    assert widget.tabs.count() == 4


def test_create_and_list_strategy(widget: StrategyManagerWidget) -> None:
    """
    A newly created strategy must appear in the list.
    """
    path = widget.engine.create_strategy_file("demo_ui", STRATEGY_SOURCE)

    widget.engine.register_strategy(
        name="demo_ui",
        module_name="demo_ui",
        class_name="DemoStrategy",
        file_path=str(path)
    )

    widget.refresh_strategy_list()

    assert widget.strategy_table.rowCount() == 1
    assert widget.engine.get_strategy_names() == ["demo_ui"]


def test_load_strategy_class_and_params(widget: StrategyManagerWidget) -> None:
    """
    The strategy class must load and its parameters must reflect.
    """
    path = widget.engine.create_strategy_file("demo_ui2", STRATEGY_SOURCE)

    widget.engine.register_strategy(
        name="demo_ui2",
        module_name="demo_ui2",
        class_name="DemoStrategy",
        file_path=str(path)
    )

    cls = widget.engine.load_strategy_class("demo_ui2")
    assert cls.__name__ == "DemoStrategy"

    params = widget.engine.get_strategy_parameters("demo_ui2")

    assert params["top_k"]["type"] == "int"
    assert params["ratio"]["type"] == "float"
    assert params["label"]["type"] == "str"
    assert params["enabled"]["type"] == "bool"


def test_syntax_error_reported(widget: StrategyManagerWidget) -> None:
    """
    A syntax error must raise a StrategyError with the line number.
    """
    from vnpy.strategy_manager.engine import StrategyError

    with pytest.raises(StrategyError) as exc:
        widget.engine.check_syntax("def broken(:\n    pass", "x.py")

    assert "语法错误" in str(exc.value)


def test_editor_save_and_reload(widget: StrategyManagerWidget) -> None:
    """
    Saving edited source must be picked up by a reload.
    """
    path = widget.engine.create_strategy_file("demo_ui3", STRATEGY_SOURCE)

    widget.engine.register_strategy(
        name="demo_ui3",
        module_name="demo_ui3",
        class_name="DemoStrategy",
        file_path=str(path)
    )

    new_source: str = STRATEGY_SOURCE.replace("top_k: int = 5", "top_k: int = 99")
    widget.engine.write_source("demo_ui3", new_source)

    cls = widget.engine.reload_strategy("demo_ui3")
    assert cls.top_k == 99


def test_run_list_shows_records(widget: StrategyManagerWidget) -> None:
    """
    Persisted runs must show up in the run table.
    """
    run_id = widget.engine.recorder.generate_run_id()
    widget.engine.recorder.start_run(run_id, {"strategy_name": "demo_ui"})
    widget.engine.recorder.finish_run(
        run_id,
        stats={"total_return": 12.5, "annual_return": 30.0, "sharpe_ratio": 1.5}
    )

    widget.refresh_run_list()

    assert widget.run_table.rowCount() == 1
    assert widget.run_table.item(0, 0).text() == run_id


def test_backtest_config_validation(widget: StrategyManagerWidget) -> None:
    """
    Missing lab path must be rejected with a clear message.
    """
    from vnpy.strategy_manager.engine import StrategyError

    widget.lab_path_edit.setText("")
    widget.symbols_edit.setText("")

    with pytest.raises(StrategyError, match="数据目录"):
        widget.collect_backtest_config()
