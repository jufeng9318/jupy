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
from vnpy.trader.constant import Direction, Exchange, Interval, Offset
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

class _CaptureStrategy:
    """Minimal strategy stub recording order and trade updates."""

    def __init__(self) -> None:
        self.orders: list = []
        self.trades: list[TradeData] = []

    def update_order(self, order: object) -> None:
        self.orders.append(order)

    def update_trade(self, trade: TradeData) -> None:
        self.trades.append(trade)


def build_rule_engine(
    lab_path: Path,
    price_limit: float | None = None,
    slippage: float | None = None,
    default_price_limit: float = 0.10,
    default_slippage: float = 0.0
) -> BacktestingEngine:
    """
    Create an engine with a single contract configured for market rule tests.
    """
    lab: AlphaLab = AlphaLab(str(lab_path))
    lab.add_contract_setting(
        "TEST.SSE",
        long_rate=0.0001,
        short_rate=0.0001,
        size=1,
        pricetick=0.01,
        price_limit=price_limit,
        slippage=slippage
    )

    engine: BacktestingEngine = BacktestingEngine(lab)
    engine.set_parameters(
        ["TEST.SSE"],
        Interval.DAILY,
        datetime(2024, 1, 1),
        datetime(2024, 1, 31),
        price_limit=default_price_limit,
        slippage=default_slippage
    )
    return engine


def make_bar(dt: datetime, open_price: float, high_price: float, low_price: float, close_price: float) -> BarData:
    """
    Build a daily bar of the test contract.
    """
    return BarData(
        symbol="TEST",
        exchange=Exchange.SSE,
        datetime=dt,
        open_price=open_price,
        high_price=high_price,
        low_price=low_price,
        close_price=close_price,
        gateway_name="BACKTESTING"
    )


def test_price_limit_blocks_one_word_boards(tmp_path: Path) -> None:
    """Limit-up buys and limit-down sells must not fill on one word boards."""
    engine: BacktestingEngine = build_rule_engine(tmp_path)
    strategy: _CaptureStrategy = _CaptureStrategy()
    engine.strategy = strategy
    dt: datetime = datetime(2024, 1, 2)

    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 11.0, 11.0, 11.0, 11.0)
    engine.send_order(strategy, "TEST.SSE", Direction.LONG, Offset.OPEN, 11.0, 100)
    engine.cross_order({"TEST.SSE"})
    assert not engine.trades

    # A normal bar afterwards releases the pending buy order
    dt2: datetime = datetime(2024, 1, 3)
    engine.datetime = dt2
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt2, 10.6, 10.8, 10.4, 10.7)
    engine.cross_order({"TEST.SSE"})
    assert len(engine.trades) == 1
    trade: TradeData = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(10.6)

    # Limit-down one word board blocks a sell order
    engine = build_rule_engine(tmp_path / "down")
    strategy = _CaptureStrategy()
    engine.strategy = strategy
    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 9.0, 9.0, 9.0, 9.0)
    engine.send_order(strategy, "TEST.SSE", Direction.SHORT, Offset.CLOSE, 9.0, 100)
    engine.cross_order({"TEST.SSE"})
    assert not engine.trades

    engine.datetime = dt2
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt2, 9.5, 9.8, 9.2, 9.6)
    engine.cross_order({"TEST.SSE"})
    assert len(engine.trades) == 1
    trade = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(9.5)


def test_first_bar_without_pre_close_is_not_limited(tmp_path: Path) -> None:
    """The first bar has no previous close, so no price limit applies."""
    engine: BacktestingEngine = build_rule_engine(tmp_path)
    strategy: _CaptureStrategy = _CaptureStrategy()
    engine.strategy = strategy
    dt: datetime = datetime(2024, 1, 2)

    engine.datetime = dt
    engine.bars["TEST.SSE"] = make_bar(dt, 11.0, 11.0, 11.0, 11.0)
    engine.send_order(strategy, "TEST.SSE", Direction.LONG, Offset.OPEN, 11.0, 100)
    engine.cross_order({"TEST.SSE"})

    assert len(engine.trades) == 1
    trade: TradeData = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(11.0)


def test_contract_rule_overrides_and_disable_limit(tmp_path: Path) -> None:
    """Per contract settings override defaults, and zero disables the limit."""
    dt: datetime = datetime(2024, 1, 2)

    engine: BacktestingEngine = build_rule_engine(tmp_path / "wide", price_limit=0.20)
    strategy: _CaptureStrategy = _CaptureStrategy()
    engine.strategy = strategy
    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 11.0, 11.2, 10.8, 11.0)
    engine.send_order(strategy, "TEST.SSE", Direction.LONG, Offset.OPEN, 11.0, 100)
    engine.cross_order({"TEST.SSE"})
    assert len(engine.trades) == 1

    engine = build_rule_engine(tmp_path / "unlimited", price_limit=0.0)
    strategy = _CaptureStrategy()
    engine.strategy = strategy
    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 11.0, 11.0, 11.0, 11.0)
    engine.send_order(strategy, "TEST.SSE", Direction.LONG, Offset.OPEN, 11.0, 100)
    engine.cross_order({"TEST.SSE"})
    assert len(engine.trades) == 1


def test_slippage_applied_and_clamped_to_price_limit(tmp_path: Path) -> None:
    """Slippage moves the fill price and never exceeds the price limits."""
    dt: datetime = datetime(2024, 1, 2)

    engine: BacktestingEngine = build_rule_engine(tmp_path / "slip", slippage=0.001)
    strategy: _CaptureStrategy = _CaptureStrategy()
    engine.strategy = strategy
    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 10.9, 10.95, 10.8, 10.9)
    engine.send_order(strategy, "TEST.SSE", Direction.LONG, Offset.OPEN, 11.0, 100)
    engine.cross_order({"TEST.SSE"})
    trade: TradeData = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(10.91)

    # Slippage pushing above the limit up price is clamped
    engine = build_rule_engine(tmp_path / "clamp", slippage=0.01)
    strategy = _CaptureStrategy()
    engine.strategy = strategy
    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 10.99, 11.0, 10.98, 11.0)
    engine.send_order(strategy, "TEST.SSE", Direction.LONG, Offset.OPEN, 11.0, 100)
    engine.cross_order({"TEST.SSE"})
    trade = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(11.0)

    # Sell fills use (1 - slippage)
    engine = build_rule_engine(tmp_path / "sell", slippage=0.01)
    strategy = _CaptureStrategy()
    engine.strategy = strategy
    engine.datetime = dt
    engine.pre_closes["TEST.SSE"] = 10.0
    engine.bars["TEST.SSE"] = make_bar(dt, 10.0, 10.1, 9.9, 10.0)
    engine.send_order(strategy, "TEST.SSE", Direction.SHORT, Offset.CLOSE, 9.9, 100)
    engine.cross_order({"TEST.SSE"})
    trade = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(9.9)


def test_set_parameters_reads_contract_rule_overrides(tmp_path: Path) -> None:
    """Contract settings override defaults while others fall back to them."""
    lab: AlphaLab = AlphaLab(str(tmp_path))
    lab.add_contract_setting(
        "AAA.SSE", long_rate=0.0001, short_rate=0.0001, size=1, pricetick=0.01,
        price_limit=0.20, slippage=0.0005
    )
    lab.add_contract_setting(
        "BBB.SSE", long_rate=0.0001, short_rate=0.0001, size=1, pricetick=0.01
    )

    engine: BacktestingEngine = BacktestingEngine(lab)
    engine.set_parameters(
        ["AAA.SSE", "BBB.SSE"],
        Interval.DAILY,
        datetime(2024, 1, 1),
        datetime(2024, 1, 31),
        price_limit=0.05,
        slippage=0.002
    )

    assert engine.price_limits["AAA.SSE"] == pytest.approx(0.20)
    assert engine.slippages["AAA.SSE"] == pytest.approx(0.0005)
    assert engine.price_limits["BBB.SSE"] == pytest.approx(0.05)
    assert engine.slippages["BBB.SSE"] == pytest.approx(0.002)

    engine.set_parameters(
        ["BBB.SSE"],
        Interval.DAILY,
        datetime(2024, 1, 1),
        datetime(2024, 1, 31)
    )
    assert engine.price_limits["BBB.SSE"] == pytest.approx(0.10)
    assert engine.slippages["BBB.SSE"] == pytest.approx(0.0)


def test_known_answer_stock_and_futures_round_trip(tmp_path: Path) -> None:
    """Manual check of fill dates, prices and commissions for stock and futures."""
    dt: datetime = datetime(2024, 1, 2)
    dt2: datetime = datetime(2024, 1, 3)

    # Stock: size 100, rate 0.0003 on both sides
    lab: AlphaLab = AlphaLab(str(tmp_path / "stock"))
    lab.add_contract_setting("STOCK.SSE", 0.0003, 0.0003, 100, 0.01)

    engine: BacktestingEngine = BacktestingEngine(lab)
    engine.set_parameters(["STOCK.SSE"], Interval.DAILY, datetime(2024, 1, 1), datetime(2024, 1, 31))
    strategy: _CaptureStrategy = _CaptureStrategy()
    engine.strategy = strategy
    initial_cash: float = engine.capital

    engine.datetime = dt
    engine.pre_closes["STOCK.SSE"] = 10.0
    engine.bars["STOCK.SSE"] = make_bar(dt, 10.5, 10.8, 10.4, 10.6)
    engine.send_order(strategy, "STOCK.SSE", Direction.LONG, Offset.OPEN, 10.5, 100)
    engine.cross_order({"STOCK.SSE"})
    assert len(engine.trades) == 1
    assert next(iter(engine.trades.values())).datetime == dt
    assert engine.cash == pytest.approx(initial_cash - 10.5 * 100 * 100 - 10.5 * 100 * 100 * 0.0003)

    engine.datetime = dt2
    engine.pre_closes["STOCK.SSE"] = 10.6
    engine.bars["STOCK.SSE"] = make_bar(dt2, 11.5, 11.8, 11.4, 11.6)
    engine.send_order(strategy, "STOCK.SSE", Direction.SHORT, Offset.CLOSE, 11.5, 100)
    engine.cross_order({"STOCK.SSE"})
    assert len(engine.trades) == 2
    assert engine.cash == pytest.approx(
        initial_cash - 10.5 * 100 * 100 - 10.5 * 100 * 100 * 0.0003
        + 11.5 * 100 * 100 - 11.5 * 100 * 100 * 0.0003
    )

    # Futures: size 300, rate 0.000023, price limit disabled
    futures_lab: AlphaLab = AlphaLab(str(tmp_path / "futures"))
    futures_lab.add_contract_setting("FUT.CFFEX", 0.000023, 0.000023, 300, 0.2, price_limit=0.0)

    engine = BacktestingEngine(futures_lab)
    engine.set_parameters(["FUT.CFFEX"], Interval.DAILY, datetime(2024, 1, 1), datetime(2024, 1, 31))
    strategy = _CaptureStrategy()
    engine.strategy = strategy
    initial_cash = engine.capital

    engine.datetime = dt
    engine.bars["FUT.CFFEX"] = make_bar(dt, 3500.0, 3510.0, 3490.0, 3505.0)
    engine.send_order(strategy, "FUT.CFFEX", Direction.LONG, Offset.OPEN, 3500.0, 1)
    engine.cross_order({"FUT.CFFEX"})
    trade: TradeData = next(iter(engine.trades.values()))
    assert trade.price == pytest.approx(3500.0)
    assert engine.cash == pytest.approx(initial_cash - 3500.0 * 300 - 3500.0 * 300 * 0.000023)

    engine.datetime = dt2
    engine.pre_closes["FUT.CFFEX"] = 3505.0
    engine.bars["FUT.CFFEX"] = make_bar(dt2, 3510.0, 3520.0, 3500.0, 3515.0)
    engine.send_order(strategy, "FUT.CFFEX", Direction.SHORT, Offset.CLOSE, 3510.0, 1)
    engine.cross_order({"FUT.CFFEX"})
    assert len(engine.trades) == 2
    assert engine.cash == pytest.approx(
        initial_cash - 3500.0 * 300 - 3500.0 * 300 * 0.000023
        + 3510.0 * 300 - 3510.0 * 300 * 0.000023
    )
