"""
End to end verification of the strategy manager backtest recording flow.

Uses a synthetic lab so that no external data set is required.
"""

import json
from pathlib import Path
from datetime import datetime, timedelta

import polars as pl
import pytest

from vnpy.alpha.lab import AlphaLab
from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData
from vnpy.trader.constant import Exchange, Interval

from vnpy.strategy_manager.recorder import (
    BacktestRecorder,
    to_jsonable,
    RUN_STATUS_SUCCESS,
)
from vnpy.strategy_manager.engine import (
    AggregatedLab,
    StrategyError,
    StrategyManagerEngine,
    aggregate_bars,
    aggregate_signals,
    resolve_backtest_period,
)
from vnpy.strategy_manager.engine import _extract_target, _evaluate_backtest


# ----------------------------------------------------------------------
# Synthetic lab
# ----------------------------------------------------------------------


class SyntheticLab:
    """
    Lab stub that generates deterministic bars and signals.
    """

    def __init__(self, symbols: list[str], days: int = 60) -> None:
        self.symbols = symbols
        self.days = days
        self.start = datetime(2020, 1, 1)

    def load_contract_setttings(self) -> dict:
        return {
            symbol: {
                "long_rate": 0.0005,
                "short_rate": 0.0005,
                "size": 1,
                "pricetick": 0.01
            }
            for symbol in self.symbols
        }

    def load_bar_data(self, vt_symbol, interval, start, end) -> list[BarData]:
        symbol, exchange = vt_symbol.split(".")

        bars: list[BarData] = []
        for i in range(self.days):
            dt = self.start + timedelta(days=i)
            base = 100 + i

            bars.append(BarData(
                symbol=symbol,
                exchange=__import__(
                    "vnpy.trader.constant", fromlist=["Exchange"]
                ).Exchange(exchange),
                datetime=dt,
                interval=interval,
                open_price=base,
                high_price=base + 1,
                low_price=base - 1,
                close_price=base + 0.5,
                volume=1000,
                turnover=1000 * base,
                gateway_name="SYN"
            ))

        return bars

    def load_signal(self, name: str) -> pl.DataFrame:
        rows: list[dict] = []
        for i in range(self.days):
            dt = self.start + timedelta(days=i)
            for symbol in self.symbols:
                rows.append({
                    "datetime": dt,
                    "vt_symbol": symbol,
                    "signal": float(i % 5)
                })

        return pl.DataFrame(rows)


class BuyAndHoldStrategy(AlphaStrategy):
    """
    Strategy that buys once and holds.
    """

    volume: int = 10

    def on_init(self) -> None:
        pass

    def on_bars(self, bars: dict) -> None:
        if self.get_pos(list(bars)[0]) == 0:
            symbol = list(bars)[0]
            self.set_target(symbol, self.volume)

        self.execute_trading(bars, price_add=0.001)

    def on_trade(self, trade: TradeData) -> None:
        pass


# ----------------------------------------------------------------------
# Recorder tests
# ----------------------------------------------------------------------


def test_to_jsonable_handles_dates() -> None:
    """
    Date objects must not break json serialization.
    """
    data: dict = {
        "d": datetime(2020, 1, 2, 3, 4, 5),
        "day": datetime(2020, 1, 2).date(),
        "nested": [{"x": datetime(2020, 1, 1)}],
    }

    result: dict = to_jsonable(data)

    assert result["d"] == "2020-01-02T03:04:05"
    assert result["day"] == "2020-01-02"
    assert result["nested"][0]["x"] == "2020-01-01T00:00:00"

    # Must be serializable without raising
    json.dumps(result)


def test_recorder_roundtrip(tmp_path: Path) -> None:
    """
    A finished run must be readable from index, meta, stats and daily files.
    """
    recorder = BacktestRecorder(tmp_path)

    run_id: str = recorder.generate_run_id()
    recorder.start_run(run_id, {"strategy_name": "demo", "strategy_class": "Demo"})

    daily_df = pl.DataFrame({
        "date": [datetime(2020, 1, 1).date()],
        "net_pnl": [100.0],
    })

    meta: dict = recorder.finish_run(
        run_id,
        stats={"total_return": 12.5, "total_days": 1},
        daily_df=daily_df,
        orders=[],
        trades=[]
    )

    assert meta["status"] == RUN_STATUS_SUCCESS
    assert meta["total_return"] == 12.5

    index: list[dict] = recorder.load_index()
    assert len(index) == 1
    assert index[0]["run_id"] == run_id

    stats: dict = recorder.load_stats(run_id)
    assert stats["total_return"] == 12.5

    loaded_daily: pl.DataFrame = recorder.load_daily(run_id)
    assert loaded_daily.height == 1

    meta_loaded: dict = recorder.load_run(run_id)
    assert meta_loaded["strategy_name"] == "demo"


def test_recorder_captures_failure(tmp_path: Path) -> None:
    """
    A failed run must leave a record with the error message.
    """
    recorder = BacktestRecorder(tmp_path)

    run_id: str = recorder.generate_run_id()
    recorder.start_run(run_id, {"strategy_name": "demo"})

    recorder.finish_run(run_id, error="boom")

    meta: dict = recorder.load_run(run_id)
    assert meta["status"] == "failed"
    assert meta["error"] == "boom"

    index: list[dict] = recorder.load_index()
    assert index[0]["status"] == "failed"


def test_recorder_delete_run(tmp_path: Path) -> None:
    """
    Deleting a run must remove both the directory and the index entry.
    """
    recorder = BacktestRecorder(tmp_path)

    run_id: str = recorder.generate_run_id()
    recorder.start_run(run_id, {"strategy_name": "demo"})
    recorder.finish_run(run_id, stats={"total_return": 1.0})

    recorder.delete_run(run_id)

    assert not recorder.get_run_dir(run_id).exists()
    assert recorder.load_index() == []


# ----------------------------------------------------------------------
# Engine tests
# ----------------------------------------------------------------------


def test_engine_validate_setting_rejects_unknown(tmp_path: Path) -> None:
    """
    Unknown parameters must be reported instead of silently dropped.
    """
    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)
    engine.base_path = tmp_path
    engine.strategy_dir = tmp_path
    engine.setting_path = tmp_path.joinpath("strategies.json")
    engine.recorder = BacktestRecorder(tmp_path)
    engine.strategies = {
        "demo": {
            "name": "demo",
            "module_name": "demo_strategy",
            "class_name": "DemoStrategy",
            "file_path": "",
            "setting": {},
        }
    }

    class DemoStrategy(AlphaStrategy):
        def on_init(self) -> None:
            pass

        def on_bars(self, bars: dict) -> None:
            pass

        def on_trade(self, trade: TradeData) -> None:
            pass

    engine.load_strategy_class = lambda name: DemoStrategy    # type: ignore

    # Unknown key must raise
    with pytest.raises(StrategyError, match="不支持以下参数"):
        engine.validate_setting("demo", {"unknown_param": 1})

    # Known key must pass
    engine.validate_setting("demo", {})


def test_engine_check_syntax() -> None:
    """
    Syntax errors must be reported with the line number.
    """
    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)

    with pytest.raises(StrategyError, match="语法错误"):
        engine.check_syntax("def broken(:\n    pass")

    # Valid code must pass
    engine.check_syntax("def ok():\n    return 1")


def test_engine_reflects_parameters() -> None:
    """
    Editable parameters must be reflected from class attributes.
    """
    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)

    class DemoStrategy(AlphaStrategy):
        top_k: int = 50
        ratio: float = 0.5
        name: str = "abc"
        flag: bool = True
        _private: int = 1

        def on_init(self) -> None:
            pass

        def on_bars(self, bars: dict) -> None:
            pass

        def on_trade(self, trade: TradeData) -> None:
            pass

    engine.load_strategy_class = lambda name: DemoStrategy    # type: ignore

    params: dict = engine.get_strategy_parameters("demo")

    assert params["top_k"]["type"] == "int"
    assert params["top_k"]["default"] == 50
    assert params["ratio"]["type"] == "float"
    assert params["name"]["type"] == "str"
    assert params["flag"]["type"] == "bool"
    assert "_private" not in params


def test_engine_loads_strategy_named_like_stdlib_module(tmp_path: Path) -> None:
    """
    A strategy named like a standard library module must load its own
    source file instead of that module.
    """
    strategy_dir: Path = tmp_path.joinpath("strategies")
    strategy_dir.mkdir(parents=True, exist_ok=True)

    source: str = '''
from vnpy.alpha.strategy.template import AlphaStrategy


class TestStrategy(AlphaStrategy):
    volume: int = 10

    def on_init(self) -> None:
        pass

    def on_bars(self, bars: dict) -> None:
        pass

    def on_trade(self, trade) -> None:
        pass
'''
    file_path: Path = strategy_dir.joinpath("test.py")
    file_path.write_text(source, encoding="UTF-8")

    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)
    engine.base_path = tmp_path
    engine.strategy_dir = strategy_dir
    engine.setting_path = tmp_path.joinpath("strategies.json")
    engine.recorder = BacktestRecorder(tmp_path)
    engine.strategies = {
        "test": {
            "name": "test",
            "module_name": "test",
            "class_name": "TestStrategy",
            "file_path": str(file_path),
            "setting": {},
        }
    }

    cls = engine.load_strategy_class("test")

    assert cls.__name__ == "TestStrategy"
    assert issubclass(cls, AlphaStrategy)

    parameters: dict = engine.get_strategy_parameters("test")
    assert parameters["volume"]["default"] == 10


# ----------------------------------------------------------------------
# Backtest periods
# ----------------------------------------------------------------------


def build_minute_bars(base: datetime, count: int = 10) -> list[BarData]:
    """
    Build a deterministic minute bar series for the period tests.
    """
    bars: list[BarData] = []

    for i in range(count):
        price: float = 100 + i
        bars.append(BarData(
            symbol="TEST",
            exchange=Exchange.SSE,
            datetime=base + timedelta(minutes=i),
            interval=Interval.MINUTE,
            open_price=price,
            high_price=price + 1,
            low_price=price - 1,
            close_price=price + 0.5,
            volume=10,
            turnover=10 * price,
            gateway_name="TEST",
        ))

    return bars


def test_resolve_backtest_period() -> None:
    """
    Every supported period must map to its stored interval and minutes.
    """
    assert resolve_backtest_period("5m") == ("5m", Interval.MINUTE, 5)
    assert resolve_backtest_period("15m") == ("15m", Interval.MINUTE, 15)
    assert resolve_backtest_period("1h") == ("1h", Interval.MINUTE, 60)
    assert resolve_backtest_period(Interval.MINUTE) == ("1m", Interval.MINUTE, 1)
    assert resolve_backtest_period(Interval.DAILY) == ("d", Interval.DAILY, 1)

    with pytest.raises(StrategyError, match="不支持的K线周期"):
        resolve_backtest_period("3m")


def test_aggregate_bars_merges_minute_bars() -> None:
    """
    Minute bars of the same period must be merged into one bar.
    """
    base: datetime = datetime(2024, 1, 2, 9, 0)
    result: list[BarData] = aggregate_bars(build_minute_bars(base), 5)

    assert len(result) == 2

    first: BarData = result[0]
    assert first.datetime == base
    assert first.open_price == 100
    assert first.high_price == 105
    assert first.low_price == 99
    assert first.close_price == 104.5
    assert first.volume == 50

    second: BarData = result[1]
    assert second.datetime == base + timedelta(minutes=5)
    assert second.open_price == 105
    assert second.close_price == 109.5


def test_aggregated_lab_loads_aggregated_bars(tmp_path: Path) -> None:
    """
    The aggregated lab must aggregate the minute bars stored on disk.
    """
    lab_path: str = str(tmp_path.joinpath("lab"))
    lab = AlphaLab(lab_path)

    base: datetime = datetime(2024, 1, 2, 9, 0)
    lab.save_bar_data(build_minute_bars(base))

    aggregated = AggregatedLab(lab_path, 5)
    loaded: list[BarData] = aggregated.load_bar_data(
        "TEST.SSE",
        Interval.MINUTE,
        base,
        base + timedelta(minutes=9)
    )

    assert len(loaded) == 2
    assert loaded[0].datetime == base
    assert loaded[0].close_price == 104.5
    assert loaded[1].datetime == base + timedelta(minutes=5)
    assert loaded[1].close_price == 109.5


def test_aggregate_signals_aligns_to_period() -> None:
    """
    Signals must be moved to the start of the aggregated period.
    """
    frame: pl.DataFrame = pl.DataFrame({
        "datetime": [
            datetime(2024, 1, 2, 9, 1),
            datetime(2024, 1, 2, 9, 4),
            datetime(2024, 1, 2, 9, 6),
        ],
        "vt_symbol": ["TEST.SSE", "TEST.SSE", "TEST.SSE"],
        "signal": [1.0, 2.0, 3.0],
    })

    result: pl.DataFrame = aggregate_signals(frame, 5)

    assert result.height == 2
    assert result["datetime"].to_list() == [
        datetime(2024, 1, 2, 9, 0),
        datetime(2024, 1, 2, 9, 5),
    ]
    assert result["signal"].to_list() == [2.0, 3.0]


# ----------------------------------------------------------------------
# Optimization helpers
# ----------------------------------------------------------------------


def test_extract_target() -> None:
    """
    The optimization key function must extract the target metric.
    """
    stats: dict = {"total_return": 12.5, "sharpe_ratio": 1.2}

    assert _extract_target("total_return", stats) == 12.5
    assert _extract_target("sharpe_ratio", stats) == 1.2

    # Missing key must return zero, not raise
    assert _extract_target("missing", stats) == 0.0

    # Non numeric value must return zero
    assert _extract_target("total_return", {"total_return": "abc"}) == 0.0


def test_evaluate_backtest_embeds_setting(tmp_path: Path) -> None:
    """
    The worker evaluate function must return the setting for attribution.
    """
    lab = SyntheticLab(["600000.SSE"], days=10)

    # Write a strategy file so it can be imported by module name
    strategy_dir = tmp_path.joinpath("strategies")
    strategy_dir.mkdir(parents=True, exist_ok=True)

    source: str = '''"""
Demo strategy for evaluation test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class EvalStrategy(AlphaStrategy):
    volume: int = 10

    def on_init(self) -> None:
        pass

    def on_bars(self, bars: dict) -> None:
        pass

    def on_trade(self, trade: TradeData) -> None:
        pass
'''
    strategy_dir.joinpath("eval_strategy.py").write_text(source, encoding="UTF-8")

    # Build a lab that the evaluate function can read
    lab_path = tmp_path.joinpath("lab")
    lab_path.mkdir(parents=True, exist_ok=True)

    from vnpy.alpha.lab import AlphaLab

    alpha = AlphaLab(str(lab_path))

    bars = lab.load_bar_data("600000.SSE", Interval.DAILY, None, None)
    alpha.save_bar_data(bars)

    alpha.add_contract_setting(
        vt_symbol="600000.SSE",
        long_rate=0.0005,
        short_rate=0.0005,
        size=1,
        pricetick=0.01
    )

    stats: dict = _evaluate_backtest(
        module_name="eval_strategy",
        class_name="EvalStrategy",
        strategy_dir=str(strategy_dir),
        lab_path=str(lab_path),
        vt_symbols=["600000.SSE"],
        interval_value="d",
        start_iso="2020-01-01",
        end_iso="2020-01-10",
        signal_name="",
        capital=1_000_000,
        risk_free=0,
        annual_days=240,
        setting={"volume": 10},
    )

    assert stats.get("__setting__") == {"volume": 10}
    assert "total_return" in stats

