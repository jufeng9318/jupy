"""
Trend following strategy for SHFE silver (ag).

Silver is a strongly trending commodity, so a moving average crossover
with an ATR based protective stop tends to be more robust than a mean
reversion approach. The strategy is period agnostic: on 1m bars it acts
as a scalper, on daily bars it acts as a swing trend follower.
"""

from collections import deque

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.constant import Offset
from vnpy.trader.object import BarData, TradeData


class SilverTrendStrategy(AlphaStrategy):
    """Moving average crossover trend follower with an ATR stop."""

    # Fast moving average window
    fast: int = 15

    # Slow moving average window
    slow: int = 30

    # ATR window used for the protective stop
    atr_window: int = 14

    # Stop distance expressed as a multiple of the ATR
    atr_mult: float = 5.0

    # Number of contracts per trade
    volume: int = 1

    def on_init(self) -> None:
        """Initialize the per-symbol rolling state."""
        depth: int = max(self.slow, self.atr_window + 1, self.fast)

        self.closes: dict[str, deque] = {
            s: deque(maxlen=depth) for s in self.vt_symbols
        }
        self.highs: dict[str, deque] = {
            s: deque(maxlen=depth) for s in self.vt_symbols
        }
        self.lows: dict[str, deque] = {
            s: deque(maxlen=depth) for s in self.vt_symbols
        }
        self.entry_price: dict[str, float] = {
            s: 0.0 for s in self.vt_symbols
        }

        self.write_log("白银趋势策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Track the reference entry price from opening fills."""
        vt_symbol: str = trade.vt_symbol

        if trade.offset == Offset.OPEN:
            self.entry_price[vt_symbol] = trade.price
        elif abs(self.get_pos(vt_symbol)) < 1e-9:
            self.entry_price[vt_symbol] = 0.0

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Evaluate the crossover and stop on every bar slice."""
        for vt_symbol, bar in bars.items():
            self._update(vt_symbol, bar)
            self._trade(vt_symbol, bar)

    def _update(self, vt_symbol: str, bar: BarData) -> None:
        """Append the bar to the rolling windows."""
        self.closes[vt_symbol].append(bar.close_price)
        self.highs[vt_symbol].append(bar.high_price)
        self.lows[vt_symbol].append(bar.low_price)

    def _sma(self, values: deque, window: int) -> float | None:
        """Return the simple moving average of the last ``window`` values."""
        if len(values) < window:
            return None

        tail: list[float] = list(values)[-window:]
        return sum(tail) / window

    def _atr(self, vt_symbol: str) -> float | None:
        """Return the average true range over the configured window."""
        highs: deque = self.highs[vt_symbol]
        lows: deque = self.lows[vt_symbol]
        closes: deque = self.closes[vt_symbol]

        if len(closes) < self.atr_window + 1:
            return None

        high_list: list[float] = list(highs)[-(self.atr_window + 1):]
        low_list: list[float] = list(lows)[-(self.atr_window + 1):]
        close_list: list[float] = list(closes)[-(self.atr_window + 1):]

        trs: list[float] = []

        for i in range(1, len(close_list)):
            prev_close: float = close_list[i - 1]
            tr: float = max(
                high_list[i] - low_list[i],
                abs(high_list[i] - prev_close),
                abs(low_list[i] - prev_close),
            )
            trs.append(tr)

        return sum(trs) / len(trs)

    def _trade(self, vt_symbol: str, bar: BarData) -> None:
        """Open or manage a position from the crossover signal."""
        fast_ma: float | None = self._sma(self.closes[vt_symbol], self.fast)
        slow_ma: float | None = self._sma(self.closes[vt_symbol], self.slow)

        if fast_ma is None or slow_ma is None:
            return

        pos: float = self.get_pos(vt_symbol)
        long_signal: bool = fast_ma > slow_ma
        short_signal: bool = fast_ma < slow_ma

        if abs(pos) < 1e-9:
            if long_signal:
                self.buy(vt_symbol, bar.close_price, self.volume)
            elif short_signal:
                self.short(vt_symbol, bar.close_price, self.volume)
            return

        atr: float | None = self._atr(vt_symbol)
        entry: float = self.entry_price.get(vt_symbol, 0.0)
        stop_hit: bool = False

        if atr is not None and entry > 0:
            stop_distance: float = self.atr_mult * atr

            if pos > 0 and bar.close_price <= entry - stop_distance:
                stop_hit = True
            elif pos < 0 and bar.close_price >= entry + stop_distance:
                stop_hit = True

        if pos > 0 and (short_signal or stop_hit):
            self.sell(vt_symbol, bar.close_price, abs(pos))
        elif pos < 0 and (long_signal or stop_hit):
            self.cover(vt_symbol, bar.close_price, abs(pos))
