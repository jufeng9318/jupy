"""
Bar data operations exposed to the web frontend.

The historical bars are read either from the alpha lab of the current
user or from the database of the trading platform. The bars of a
contract are then aggregated into the requested period, so that the
frontend always renders a consistent candle series.
"""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from vnpy.trader.constant import Exchange, Interval
from vnpy.trader.object import BarData
from vnpy.trader.utility import extract_vt_symbol

from ..bridge.payloads import bar_to_kline


# The periods supported by the frontend chart
SUPPORTED_INTERVALS: tuple[str, ...] = (
    Interval.MINUTE.value,
    "5m",
    "15m",
    Interval.HOUR.value,
    Interval.DAILY.value,
)

# The source of the historical bars
SOURCE_LAB: str = "lab"
SOURCE_DATABASE: str = "database"

# The number of bars returned to the frontend at most
MAX_BAR_COUNT: int = 3000

# The length of a period in minutes
PERIOD_MINUTES: dict[str, int] = {
    Interval.MINUTE.value: 1,
    "5m": 5,
    "15m": 15,
    Interval.HOUR.value: 60,
    Interval.DAILY.value: 24 * 60,
}

# The number of one minute bars of a trading day, used to convert the
# requested bar count into the time span needed to collect them
TRADING_MINUTES_PER_DAY: int = 240

# The number of hours of a trading day
TRADING_HOURS_PER_DAY: int = 4

# The number of minutes of a whole day
WALL_MINUTES_PER_DAY: int = 24 * 60


def normalize_interval(interval: str) -> str:
    """
    Validate the period requested by the frontend.
    """
    value: str = interval.strip().lower()

    if value not in SUPPORTED_INTERVALS:
        raise ValueError("仅支持1分钟、5分钟、15分钟、1小时和日线")

    return value


def normalize_source(source: str) -> str:
    """
    Validate the data source requested by the frontend.
    """
    value: str = source.strip().lower()

    if value not in (SOURCE_LAB, SOURCE_DATABASE):
        raise ValueError("数据来源仅支持lab和database")

    return value


def validate_vt_symbol(vt_symbol: str) -> tuple[str, Exchange]:
    """
    Validate a vt_symbol and return the symbol and the exchange.
    """
    name: str = vt_symbol.strip()

    if not name or "." not in name:
        raise ValueError("合约代码格式错误，应为 代码.交易所，如 IF888.CFFEX")

    try:
        symbol, exchange = extract_vt_symbol(name)
    except ValueError as e:
        raise ValueError(f"交易所代码无效：{name}") from e

    return symbol, exchange


def get_base_interval(interval: str, source: str) -> Interval:
    """
    Return the interval of the stored bars used for aggregation.

    The alpha lab only stores the one minute and the daily bars, while
    the database also keeps the hour bars, so the base interval depends
    on the source of the data.
    """
    if interval == Interval.DAILY.value:
        return Interval.DAILY

    if interval == Interval.HOUR.value and source == SOURCE_DATABASE:
        return Interval.HOUR

    return Interval.MINUTE


def get_lab_base_interval(lab_path: str, vt_symbol: str, interval: str) -> Interval:
    """
    Return the base interval of the bars stored in the alpha lab.

    The lab only keeps the one minute and the daily bars, so a contract
    without minute bars is aggregated from its daily bars.
    """
    from vnpy.alpha.lab import AlphaLab

    lab: AlphaLab = AlphaLab(lab_path)

    if interval == Interval.DAILY.value:
        return Interval.DAILY

    if lab.minute_path.joinpath(f"{vt_symbol}.parquet").exists():
        return Interval.MINUTE

    return Interval.DAILY


def get_period_minutes(interval: str) -> int:
    """
    Return the length of a period in minutes.
    """
    return PERIOD_MINUTES.get(interval, 1)


def load_lab_bars(
    lab_path: str,
    vt_symbol: str,
    base: Interval,
    start: datetime,
    end: datetime
) -> list[BarData]:
    """
    Load the bars of a contract from the alpha lab of a user.
    """
    from vnpy.alpha.lab import AlphaLab

    lab: AlphaLab = AlphaLab(lab_path)

    return lab.load_bar_data(vt_symbol, base, start, end)


def load_database_bars(
    vt_symbol: str,
    base: Interval,
    start: datetime,
    end: datetime
) -> list[BarData]:
    """
    Load the bars of a contract from the database of the platform.
    """
    from vnpy.trader.database import get_database

    symbol, exchange = validate_vt_symbol(vt_symbol)
    database = get_database()

    return database.load_bar_data(symbol, exchange, base, start, end)


def aggregate_bars(bars: list[BarData], minutes: int) -> list[BarData]:
    """
    Aggregate the base bars into the requested period.

    The bars are grouped by the start of the period they belong to, and
    the open price of the first bar is kept as the open price of the
    aggregated bar.
    """
    items: list[BarData] = []

    for bar in bars:
        bucket: datetime = bar.datetime.replace(
            minute=(bar.datetime.minute // minutes) * minutes,
            second=0,
            microsecond=0
        )

        if items and items[-1].datetime == bucket:
            last: BarData = items[-1]
            last.high_price = max(last.high_price, bar.high_price)
            last.low_price = min(last.low_price, bar.low_price)
            last.close_price = bar.close_price
            last.volume += bar.volume
            last.turnover += bar.turnover
            last.open_interest = bar.open_interest
            continue

        items.append(
            BarData(
                symbol=bar.symbol,
                exchange=bar.exchange,
                datetime=bucket,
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
        )

    return items


def get_lab_bar_end(lab_path: str, vt_symbol: str, base: Interval) -> datetime | None:
    """
    Return the time of the last bar of a contract in the alpha lab.
    """
    from vnpy.alpha.lab import AlphaLab

    lab: AlphaLab = AlphaLab(lab_path)
    folder: Path = lab.daily_path if base == Interval.DAILY else lab.minute_path
    file_path: Path = folder.joinpath(f"{vt_symbol}.parquet")

    if not file_path.exists():
        return None

    frame: pl.DataFrame = pl.read_parquet(file_path, columns=["datetime"])
    if frame.is_empty():
        return None

    value: Any = frame["datetime"].max()

    if not isinstance(value, datetime):
        return None

    return value


def get_database_bar_end(vt_symbol: str, base: Interval) -> datetime | None:
    """
    Return the time of the last bar of a contract in the database.
    """
    from vnpy.trader.database import get_database

    symbol, exchange = validate_vt_symbol(vt_symbol)
    database = get_database()

    for overview in database.get_bar_overview():
        if (
            overview.symbol == symbol
            and overview.exchange == exchange
            and overview.interval == base
        ):
            return overview.end

    return None


def load_bars(
    vt_symbol: str,
    interval: str = Interval.MINUTE.value,
    source: str = SOURCE_LAB,
    lab_path: str = "",
    count: int = 500
) -> list[dict[str, Any]]:
    """
    Return the bars of a contract in the format of the frontend chart.

    The window ends at the last bar of the contract, so that the history
    of a contract which is no longer traded is still shown.
    """
    validate_vt_symbol(vt_symbol)

    value: str = normalize_interval(interval)
    origin: str = normalize_source(source)

    if origin == SOURCE_DATABASE:
        base: Interval = get_base_interval(value, origin)
    else:
        base = get_lab_base_interval(lab_path, vt_symbol, value)

    minutes: int = get_period_minutes(value)

    count = max(1, min(count, MAX_BAR_COUNT))

    if origin == SOURCE_DATABASE:
        end: datetime | None = get_database_bar_end(vt_symbol, base)
    else:
        end = get_lab_bar_end(lab_path, vt_symbol, base)

    if end is None:
        return []

    # The time span needed to collect the requested number of bars. The
    # minute bars only exist during the trading sessions, so the span is
    # stretched by the ratio of a whole day and a trading day.
    span: int = max(count, 1) * minutes
    if base == Interval.MINUTE:
        span = span * WALL_MINUTES_PER_DAY // TRADING_MINUTES_PER_DAY
    elif base == Interval.HOUR:
        span = span * WALL_MINUTES_PER_DAY // TRADING_HOURS_PER_DAY

    start: datetime = end - timedelta(minutes=span)

    if origin == SOURCE_DATABASE:
        bars: list[BarData] = load_database_bars(vt_symbol, base, start, end)
    else:
        bars = load_lab_bars(lab_path, vt_symbol, base, start, end)

    base_minutes: int = get_period_minutes(base.value)

    if base_minutes < minutes:
        # The stored bars are merged into the requested period
        bars = aggregate_bars(bars, minutes)
    elif base_minutes > minutes:
        # The stored bars are already longer than the requested period,
        # so they cannot be split and are shown as they are
        minutes = base_minutes

    # Keep the most recent bars of the series
    if len(bars) > count:
        bars = bars[-count:]

    payloads: list[dict[str, Any]] = []
    for bar in bars:
        payload: dict[str, Any] = bar_to_kline(bar)
        payload["interval"] = value
        payloads.append(payload)

    return payloads
