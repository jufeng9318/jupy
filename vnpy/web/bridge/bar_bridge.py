"""
Realtime bar generation of the web service.

The tick data pushed by the gateways is aggregated into the candle
series of the frontend. The one minute bars are generated first, and
the longer periods are aggregated from them, so that a contract only
needs a single generator.
"""

from typing import Any

from vnpy.trader.constant import Interval
from vnpy.trader.object import BarData, TickData
from vnpy.trader.utility import BarGenerator

from .hub import EventHub


# The channel carrying the generated bars
BAR_CHANNEL: str = "bar"

# The periods generated from the tick data, mapped to the window size
# of the bar generator
LIVE_INTERVALS: dict[str, int] = {
    Interval.MINUTE.value: 1,
    "5m": 5,
    "15m": 15,
}


class BarBridge:
    """
    Aggregate the tick data into the candle series of the frontend.
    """

    def __init__(self, hub: EventHub) -> None:
        """
        Constructor.
        """
        self.hub: EventHub = hub

        # The one minute generator of every contract
        self.generators: dict[str, BarGenerator] = {}

        # The bar currently forming of every contract and period
        self.forming: dict[tuple[str, str], BarData] = {}

    def get_generator(self, vt_symbol: str) -> BarGenerator:
        """
        Return the one minute generator of a contract.
        """
        generator: BarGenerator | None = self.generators.get(vt_symbol)

        if generator is None:
            generator = BarGenerator(self.on_minute_bar)
            self.generators[vt_symbol] = generator

        return generator

    def on_tick(self, tick: TickData) -> None:
        """
        Push a tick into the generator of its contract.
        """
        generator: BarGenerator = self.get_generator(tick.vt_symbol)
        generator.update_tick(tick)

    def on_minute_bar(self, bar: BarData) -> None:
        """
        Handle a finished one minute bar.
        """
        self.publish(bar, Interval.MINUTE.value)

        # The longer periods are aggregated from the one minute bars
        for interval, window in LIVE_INTERVALS.items():
            if window == 1:
                continue

            key: tuple[str, str] = (bar.vt_symbol, interval)
            last: BarData | None = self.forming.get(key)

            bucket: BarData = BarData(
                symbol=bar.symbol,
                exchange=bar.exchange,
                datetime=bar.datetime.replace(
                    minute=(bar.datetime.minute // window) * window,
                    second=0,
                    microsecond=0
                ),
                interval=bar.interval,
                gateway_name=bar.gateway_name,
                open_price=bar.open_price,
                high_price=bar.high_price,
                low_price=bar.low_price,
                close_price=bar.close_price,
                volume=bar.volume,
                turnover=bar.turnover,
                open_interest=bar.open_interest
            )

            if last is None:
                self.forming[key] = bucket
                self.publish(bucket, interval)
                continue

            if last.datetime != bucket.datetime:
                self.publish(last, interval)
                self.forming[key] = bucket
                self.publish(bucket, interval)
                continue

            last.high_price = max(last.high_price, bar.high_price)
            last.low_price = min(last.low_price, bar.low_price)
            last.close_price = bar.close_price
            last.volume += bar.volume
            last.turnover += bar.turnover
            last.open_interest = bar.open_interest

            self.publish(last, interval)

    def publish(self, bar: BarData, interval: str) -> None:
        """
        Deliver a bar to the subscribers.
        """
        from .payloads import bar_to_kline

        payload: dict[str, Any] = bar_to_kline(bar)
        payload["interval"] = interval

        self.hub.dispatch(BAR_CHANNEL, bar.vt_symbol, payload)
