"""
Mean reversion scalping strategy for SHFE silver (ag).

The strategy trades the 1 minute bars of a single silver future, entering
when the price deviates from its short term mean by more than a z-score
threshold and closing when it reverts, hits the hard stop loss or has been
held for too long. It is a research starting point, not a guaranteed
profit machine: the Sharpe target has to be validated out of sample and
with real costs.
"""

from collections import deque
from statistics import mean, stdev

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.constant import Offset
from vnpy.trader.object import BarData, TradeData


class SilverScalpStrategy(AlphaStrategy):
    """Z-score mean reversion scalper for silver futures."""

    # Rolling window used to estimate the local mean and volatility
    window: int = 20

    # Entry threshold: a |z| larger than this triggers an entry
    entry_z: float = 1.8

    # Exit threshold: closing when the z-score shrinks back to this level
    exit_z: float = 0.4

    # Hard stop loss expressed as a fraction of the entry price
    stop_loss: float = 0.0030

    # Maximum number of bars a position may be held
    max_hold_bars: int = 30

    # Order price premium/discount used to improve the fill probability
    price_add: float = 0.0005

    # Number of contracts per trade
    volume: int = 1

    def on_init(self) -> None:
        """Initialize the per-symbol rolling state."""
        self.closes: dict[str, deque] = {
            vt_symbol: deque(maxlen=self.window)
            for vt_symbol in self.vt_symbols
        }
        self.entry_price: dict[str, float] = {}
        self.hold_bars: dict[str, int] = {}

        for vt_symbol in self.vt_symbols:
            self.entry_price[vt_symbol] = 0.0
            self.hold_bars[vt_symbol] = 0

        self.write_log("白银剥头皮策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Track the reference entry price from filled trades."""
        vt_symbol: str = trade.vt_symbol

        if trade.offset == Offset.OPEN:
            previous: float = self.entry_price.get(vt_symbol, 0.0)

            if previous <= 0:
                self.entry_price[vt_symbol] = trade.price
            else:
                # Average in any additional open fills
                self.entry_price[vt_symbol] = (previous + trade.price) / 2

            self.hold_bars[vt_symbol] = 0
        else:
            # A closing trade; clear the reference when the position is flat
            if abs(self.get_pos(vt_symbol)) < 1e-9:
                self.entry_price[vt_symbol] = 0.0
                self.hold_bars[vt_symbol] = 0

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Evaluate the mean reversion signal on every bar slice."""
        for vt_symbol, bar in bars.items():
            self._update_series(vt_symbol, bar)
            self._manage_position(vt_symbol, bar)

    def _update_series(self, vt_symbol: str, bar: BarData) -> None:
        """Append the close price to the rolling window."""
        closes: deque = self.closes[vt_symbol]
        closes.append(bar.close_price)

    def _zscore(self, vt_symbol: str, price: float) -> float | None:
        """Return the z-score of the price against its rolling window."""
        closes: deque = self.closes[vt_symbol]

        if len(closes) < max(3, self.window):
            return None

        std: float = stdev(closes)
        if std <= 0:
            return None

        return (price - mean(closes)) / std

    def _manage_position(self, vt_symbol: str, bar: BarData) -> None:
        """Open or close a position based on the current z-score."""
        pos: float = self.get_pos(vt_symbol)
        z: float | None = self._zscore(vt_symbol, bar.close_price)

        if z is None:
            return

        if abs(pos) < 1e-9:
            self._maybe_enter(vt_symbol, bar, z)
        else:
            self._maybe_exit(vt_symbol, bar, z)

    def _maybe_enter(self, vt_symbol: str, bar: BarData, z: float) -> None:
        """Enter long on an oversold reading and short on an overbought one."""
        if z <= -self.entry_z:
            self.buy(vt_symbol, bar.close_price * (1 + self.price_add), self.volume)
        elif z >= self.entry_z:
            self.short(vt_symbol, bar.close_price * (1 - self.price_add), self.volume)

    def _maybe_exit(self, vt_symbol: str, bar: BarData, z: float) -> None:
        """Close on reversion, stop loss or maximum holding period."""
        pos: float = self.get_pos(vt_symbol)
        self.hold_bars[vt_symbol] = self.hold_bars.get(vt_symbol, 0) + 1

        entry_price: float = self.entry_price.get(vt_symbol, 0.0)

        should_close: bool = False

        if pos > 0:
            reverted: bool = z >= -self.exit_z
            stopped: bool = (
                entry_price > 0
                and bar.close_price <= entry_price * (1 - self.stop_loss)
            )
            expired: bool = self.hold_bars[vt_symbol] >= self.max_hold_bars

            should_close = reverted or stopped or expired
        elif pos < 0:
            reverted = z <= self.exit_z
            stopped = (
                entry_price > 0
                and bar.close_price >= entry_price * (1 + self.stop_loss)
            )
            expired = self.hold_bars[vt_symbol] >= self.max_hold_bars

            should_close = reverted or stopped or expired

        if not should_close:
            return

        if pos > 0:
            self.sell(vt_symbol, bar.close_price * (1 - self.price_add), abs(pos))
        else:
            self.cover(vt_symbol, bar.close_price * (1 + self.price_add), abs(pos))
