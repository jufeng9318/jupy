"""
Reliability tests of the alpha backtesting engine.

These cases cover truncated replays, missing bars and empty ranges, so
that incomplete runs are never archived as successful backtests.
"""

from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from vnpy.alpha.lab import AlphaLab
from vnpy.alpha.strategy.backtesting import BacktestingEngine
from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.trader.constant import Interval
from vnpy.trader.object import BarData, TradeData


SYMBOLS: list[str] = ["600000.SSE", "600001.SSE"]
BASE_DATE: datetime = datetime(2020, 1, 1)
DAYS: int = 20


STRATEGY_SOURCE: str = '''"""Demo strategy for reliability tests."""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class ReliabilityStrategy(AlphaStrategy):
    """Demo strategy"""

    volume: int = 10

    def on_init(self) -> None:
        """Strategy initialization callback"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        for vt_symbol in bars:
            if self.get_pos(vt_symbol) == 0:
                self.set_target(vt_symbol, self.volume)

        self.execute_trading(bars, price_add=0.001)
'''


ERROR_SOURCE: str = STRATEGY_SOURCE.replace(
    "        for vt_symbol in bars:",
    "        if next(iter(bars.values())).datetime.day == 10:\n"
    "            raise ValueError('boom')\n"
    "        for vt_symbol in bars:",
)


def build_lab(lab_path: Path, drop_symbol: str = "", drop_day: int | None = None) -> None:
    """
    Create a synthetic lab with deterministic daily bars.
    """
    lab: AlphaLab = AlphaLab(str(lab_path))

    for symbol in SYMBOLS:
        rows: list[dict] = []

        for i in range(DAYS):
            dt: datetime = BASE_DATE + timedelta(days=i)

            if drop_day is not None and symbol == drop_symbol and i == drop_day:
                continue

            price: float = 100.0 + i * 0.5

            rows.append({
                "datetime": dt,
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "turnover": 100000 * price,
                "open_interest": 0.0,
            })

        pl.DataFrame(rows).write_parquet(lab.daily_path.joinpath(f"{symbol}.parquet"))

    for symbol in SYMBOLS:
        lab.add_contract_setting(
            vt_symbol=symbol,
            long_rate=0.0005,
            short_rate=0.0005,
            size=1,
            pricetick=0.01
        )


def register_strategy(engine: StrategyManagerEngine, name: str, source: str) -> None:
    """
    Register a strategy source for the reliability tests.
    """
    path = engine.create_strategy_file(name, source)
    engine.register_strategy(
        name=name,
        module_name=name,
        class_name="ReliabilityStrategy",
        file_path=str(path)
    )


def test_strategy_exception_is_archived_as_failed(tmp_path: Path) -> None:
    """
    A strategy exception must mark the run as failed.
    """
    lab_path: Path = tmp_path.joinpath("lab")
    build_lab(lab_path)

    engine = StrategyManagerEngine(base_path=tmp_path.joinpath("manager"))
    register_strategy(engine, "error_demo", ERROR_SOURCE)

    with pytest.raises(ValueError, match="boom"):
        engine.run_backtest(
            name="error_demo",
            lab_path=str(lab_path),
            vt_symbols=SYMBOLS,
            interval=Interval.DAILY,
            start=BASE_DATE,
            end=BASE_DATE + timedelta(days=DAYS - 1),
            setting={"volume": 10}
        )

    runs: list[dict] = engine.recorder.load_index()
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"

    meta: dict | None = engine.recorder.load_run(runs[0]["run_id"])
    assert meta is not None
    assert meta["error"]
    assert "boom" in str(meta["error"])


def test_empty_range_is_archived_as_failed(tmp_path: Path) -> None:
    """
    A backtest without historical bars must fail instead of succeeding.
    """
    lab_path: Path = tmp_path.joinpath("lab")
    build_lab(lab_path)

    engine = StrategyManagerEngine(base_path=tmp_path.joinpath("manager"))
    register_strategy(engine, "empty_demo", STRATEGY_SOURCE)

    with pytest.raises(ValueError, match="没有可用的历史行情数据"):
        engine.run_backtest(
            name="empty_demo",
            lab_path=str(lab_path),
            vt_symbols=SYMBOLS,
            interval=Interval.DAILY,
            start=datetime(2021, 1, 1),
            end=datetime(2021, 12, 31),
            setting={"volume": 10}
        )

    runs: list[dict] = engine.recorder.load_index()
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"


def test_missing_bar_does_not_cross_orders(tmp_path: Path) -> None:
    """
    Filled bars must not match pending orders of the missing contract.
    """
    lab_path: Path = tmp_path.joinpath("lab")
    # Drop the second day of the first contract
    build_lab(lab_path, drop_symbol="600000.SSE", drop_day=1)

    engine = StrategyManagerEngine(base_path=tmp_path.joinpath("manager"))
    register_strategy(engine, "gap_demo", STRATEGY_SOURCE)

    meta: dict = engine.run_backtest(
        name="gap_demo",
        lab_path=str(lab_path),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY,
        start=BASE_DATE,
        end=BASE_DATE + timedelta(days=DAYS - 1),
        setting={"volume": 10}
    )

    assert meta["status"] == "success"

    daily = engine.recorder.load_daily(meta["run_id"])
    assert daily is not None

    # Day 2 still exists because the second contract has a bar, but only
    # that contract should be able to trade on the filled day.
    day_two = daily.filter(pl.col("date") == (BASE_DATE + timedelta(days=1)).date())
    assert day_two.height == 1
    assert int(day_two["trade_count"][0]) == 1


def test_run_backtesting_raises_on_empty_dts() -> None:
    """
    The engine itself must refuse to finish an empty replay.
    """
    class EmptyLab:
        def load_contract_setttings(self) -> dict:
            return {
                "600000.SSE": {
                    "long_rate": 0.0005,
                    "short_rate": 0.0005,
                    "size": 1,
                    "pricetick": 0.01
                }
            }

        def load_bar_data(self, *args, **kwargs) -> list:
            return []

    class QuietStrategy(AlphaStrategy):
        def on_init(self) -> None:
            pass

        def on_trade(self, trade: TradeData) -> None:
            pass

        def on_bars(self, bars: dict[str, BarData]) -> None:
            pass

    engine = BacktestingEngine(EmptyLab())
    engine.set_parameters(
        vt_symbols=["600000.SSE"],
        interval=Interval.DAILY,
        start=BASE_DATE,
        end=BASE_DATE + timedelta(days=5)
    )
    engine.add_strategy(QuietStrategy, {}, pl.DataFrame())
    engine.load_data()

    with pytest.raises(ValueError, match="没有可用的历史行情数据"):
        engine.run_backtesting()
