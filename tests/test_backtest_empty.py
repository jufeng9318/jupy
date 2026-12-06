"""
Test backtesting engine behaviour when no trades are generated.
"""

import polars as pl

from vnpy.alpha.strategy.backtesting import BacktestingEngine


class _EmptyLab:
    """Minimal lab stub returning no data."""

    def load_contract_setttings(self) -> dict:
        return {}

    def load_bar_data(self, *args, **kwargs) -> list:
        return []

    def load_signal(self, *args, **kwargs) -> pl.DataFrame:
        return pl.DataFrame()


class _NoTradeStrategy:
    """Strategy that never trades."""

    def __init__(self, engine, name, vt_symbols, setting) -> None:
        self.engine = engine
        self.name = name
        self.vt_symbols = vt_symbols
        self.pos_data: dict = {}
        self.target_data: dict = {}

    def on_init(self) -> None:
        pass

    def on_bars(self, bars: dict) -> None:
        pass

    def on_trade(self, trade) -> None:
        pass

    def update_order(self, order) -> None:
        pass

    def update_trade(self, trade) -> None:
        pass


def test_empty_strategy_daily_df_initialized() -> None:
    """
    daily_df must be bound after construction, otherwise attribute access fails.
    """
    engine = BacktestingEngine(_EmptyLab())

    assert engine.daily_df is not None
    assert isinstance(engine.daily_df, pl.DataFrame)


def test_calculate_statistics_with_empty_daily_df() -> None:
    """
    Statistics calculation must not raise when there is no daily result.
    """
    engine = BacktestingEngine(_EmptyLab())

    stats: dict = engine.calculate_statistics()

    assert stats["total_days"] == 0
    assert stats["end_balance"] == 0
    assert stats["total_return"] == 0


def test_calculate_result_with_no_trades() -> None:
    """
    Result calculation returns None when there is no trade.
    """
    engine = BacktestingEngine(_EmptyLab())

    result = engine.calculate_result()

    assert result is None
