"""
Alpha lab operations exposed to the web frontend.
"""

import csv
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

import vnpy.trader.datafeed as datafeed_module

from vnpy.alpha.lab import AlphaLab
from vnpy.alpha.logger import logger
from vnpy.trader.constant import Exchange, Interval
from vnpy.trader.datafeed import BaseDatafeed, get_datafeed
from vnpy.trader.locale import _
from vnpy.trader.object import BarData, HistoryRequest
from vnpy.trader.setting import SETTINGS, SETTING_FILENAME
from vnpy.trader.utility import extract_vt_symbol, load_json


# The interval values supported by the alpha lab
SUPPORTED_INTERVALS: tuple[str, ...] = (Interval.DAILY.value, Interval.MINUTE.value)

# The maximum size of a single uploaded csv file
MAX_IMPORT_BYTES: int = 50 * 1024 * 1024

# The format of the vt_symbol used as a file name
VT_SYMBOL_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_\-]+\.[A-Za-z0-9_]+$")

# The columns of an exported csv file, kept compatible with the desktop data manager
CSV_FIELDS: list[str] = [
    "symbol",
    "exchange",
    "datetime",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "turnover",
    "open_interest",
]

# The datetime formats accepted by the csv import
DATETIME_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%d",
    "%Y/%m/%d",
)


INTERVAL_MINUTES: dict[str, int] = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "1h": 60,
}


def parse_interval(interval: str) -> tuple[Interval, int]:
    """
    Parse an interval string into the lab interval and its length.

    The lab only stores daily bars and minute bars, so the longer minute
    periods are aggregated from the stored 1 minute bars.
    """
    key: str = interval.strip().lower()

    if key == Interval.DAILY.value:
        return Interval.DAILY, 0

    if key in INTERVAL_MINUTES:
        return Interval.MINUTE, INTERVAL_MINUTES[key]

    raise ValueError(_("仅支持日线(d)、1m、5m、15m和1h"))


def normalize_interval(interval: str) -> Interval:
    """
    Convert an interval string into the interval supported by the lab.
    """
    value, _minutes = parse_interval(interval)
    return value


def aggregate_minute_bars(bars: list[BarData], minutes: int) -> list[BarData]:
    """
    Aggregate 1 minute bars into a longer period.
    """
    if minutes <= 1:
        return bars

    result: list[BarData] = []

    for bar in bars:
        epoch_minute: int = int(bar.datetime.timestamp() // 60)
        bucket: int = epoch_minute - epoch_minute % minutes
        bucket_dt: datetime = datetime.fromtimestamp(
            bucket * 60,
            tz=bar.datetime.tzinfo
        )

        if result and result[-1].datetime == bucket_dt:
            last: BarData = result[-1]
            last.high_price = max(last.high_price, bar.high_price)
            last.low_price = min(last.low_price, bar.low_price)
            last.close_price = bar.close_price
            last.volume += bar.volume
            last.turnover += bar.turnover
            last.open_interest = bar.open_interest
        else:
            result.append(BarData(
                symbol=bar.symbol,
                exchange=bar.exchange,
                datetime=bucket_dt,
                interval=Interval.MINUTE,
                volume=bar.volume,
                turnover=bar.turnover,
                open_interest=bar.open_interest,
                open_price=bar.open_price,
                high_price=bar.high_price,
                low_price=bar.low_price,
                close_price=bar.close_price,
                gateway_name="",
            ))

    return result


def validate_vt_symbol(vt_symbol: str) -> tuple[str, Exchange, str]:
    """
    Validate a vt_symbol and return the symbol, exchange and file name.

    The vt_symbol becomes part of a filesystem path, so it must be
    checked before any read or write operation.
    """
    name: str = vt_symbol.strip()

    if not VT_SYMBOL_PATTERN.fullmatch(name):
        raise ValueError(
            _("合约代码格式错误，应为 代码.交易所，如 IF888.CFFEX")
        )

    try:
        symbol, exchange = extract_vt_symbol(name)
    except ValueError as e:
        raise ValueError(_("交易所代码无效：{}").format(name)) from e

    return symbol, exchange, name


def parse_datetime(text: str) -> datetime:
    """
    Parse a datetime string used by the csv file or the request.
    """
    value: str = text.strip()

    if not value:
        raise ValueError(_("时间不能为空"))

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass

    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue

    raise ValueError(_("无法解析时间：{}").format(value))


def get_bar_folder(lab: AlphaLab, interval: Interval) -> Path:
    """
    Return the folder holding the bars of a specific interval.
    """
    if interval == Interval.DAILY:
        return lab.daily_path

    return lab.minute_path


def get_bar_file(lab: AlphaLab, vt_symbol: str, interval: Interval) -> Path:
    """
    Return the parquet file of a contract.
    """
    return get_bar_folder(lab, interval).joinpath(f"{vt_symbol}.parquet")


def list_signals(lab_path: str) -> list[str]:
    """
    Return the names of the saved signals.
    """
    lab: AlphaLab = AlphaLab(lab_path)
    return lab.list_all_signals()


def list_bars(lab_path: str, interval: str = "d") -> list[str]:
    """
    Return the contracts having bar data in the lab.
    """
    value: Interval = normalize_interval(interval)
    lab: AlphaLab = AlphaLab(lab_path)

    path: Path = get_bar_folder(lab, value)

    if not path.exists():
        return []

    return sorted(file.stem for file in path.glob("*.parquet"))


def list_overview(lab_path: str) -> list[dict[str, Any]]:
    """
    Return the row count and time range of every stored bar file.
    """
    lab: AlphaLab = AlphaLab(lab_path)
    items: list[dict[str, Any]] = []

    for value in (Interval.DAILY, Interval.MINUTE):
        folder: Path = get_bar_folder(lab, value)

        for file in sorted(folder.glob("*.parquet")):
            try:
                frame: pl.DataFrame = pl.read_parquet(file, columns=["datetime"])
            except Exception:
                continue

            item: dict[str, Any] = {
                "vt_symbol": file.stem,
                "interval": value.value,
                "count": frame.height,
                "start": "",
                "end": "",
                "size": file.stat().st_size,
            }

            if not frame.is_empty():
                start: Any = frame["datetime"].min()
                end: Any = frame["datetime"].max()
                item["start"] = start.isoformat() if start else ""
                item["end"] = end.isoformat() if end else ""

            items.append(item)

    return items


def load_bars(
    lab_path: str,
    vt_symbol: str,
    interval: str = "d",
    start: str = "",
    end: str = ""
) -> list[dict[str, Any]]:
    """
    Return the bar data of a contract in the klinecharts format.
    """
    _symbol, _exchange, vt_symbol = validate_vt_symbol(vt_symbol)
    value, minutes = parse_interval(interval)

    start_dt: datetime = parse_datetime(start) if start else datetime(1970, 1, 1)
    end_dt: datetime = parse_datetime(end) if end else datetime.now()

    lab: AlphaLab = AlphaLab(lab_path)

    bars: list[BarData] = lab.load_bar_data(
        vt_symbol,
        value,
        start_dt,
        end_dt
    )

    return [bar_to_kline(bar) for bar in aggregate_minute_bars(bars, minutes)]


def bar_to_kline(bar: BarData) -> dict[str, Any]:
    """
    Convert a bar into the klinecharts format.
    """
    return {
        "timestamp": int(bar.datetime.timestamp() * 1000),
        "datetime": bar.datetime.isoformat(),
        "vt_symbol": bar.vt_symbol,
        "open": bar.open_price,
        "high": bar.high_price,
        "low": bar.low_price,
        "close": bar.close_price,
        "volume": bar.volume,
        "turnover": bar.turnover,
        "open_interest": bar.open_interest,
    }


def download_bars(
    lab_path: str,
    vt_symbol: str,
    interval: str,
    start: str,
    end: str = ""
) -> dict[str, Any]:
    """
    Download the history bars from the datafeed service and save them.
    """
    symbol, exchange, vt_symbol = validate_vt_symbol(vt_symbol)
    value: Interval = normalize_interval(interval)

    start_dt: datetime = parse_datetime(start)
    end_dt: datetime = parse_datetime(end) if end else datetime.now()

    if start_dt > end_dt:
        raise ValueError(_("开始时间不能晚于结束时间"))

    req: HistoryRequest = HistoryRequest(
        symbol=symbol,
        exchange=exchange,
        start=start_dt,
        end=end_dt,
        interval=value
    )

    datafeed: BaseDatafeed = create_datafeed()

    if not datafeed.init(output=logger.info):
        raise ValueError(
            _("数据服务初始化失败，请检查全局配置中的数据服务信息")
        )

    bars: list[BarData] = datafeed.query_bar_history(req, output=logger.info)

    if not bars:
        raise ValueError(
            _("未查询到{}的{}数据").format(vt_symbol, value.value)
        )

    # The datafeed implementations may leave the interval empty
    for bar in bars:
        bar.interval = value

    lab: AlphaLab = AlphaLab(lab_path)
    lab.save_bar_data(bars)

    bars.sort(key=lambda bar: bar.datetime)

    return {
        "vt_symbol": vt_symbol,
        "interval": value.value,
        "count": len(bars),
        "start": bars[0].datetime.isoformat(),
        "end": bars[-1].datetime.isoformat(),
    }


def create_datafeed() -> BaseDatafeed:
    """
    Create a datafeed instance from the latest global settings.

    The settings file is reloaded, so that a data service changed in the
    web settings page takes effect without restarting the process.
    """
    settings: dict = load_json(SETTING_FILENAME)

    for key, value in settings.items():
        if key.startswith("datafeed."):
            SETTINGS[key] = value

    if not SETTINGS.get("datafeed.name"):
        raise ValueError(
            _("尚未配置数据服务，请先在全局配置中填写数据服务信息")
        )

    datafeed_module.datafeed = None
    return get_datafeed()


def import_bars_csv(
    lab_path: str,
    vt_symbol: str,
    interval: str,
    content: str
) -> dict[str, Any]:
    """
    Import the bars of a contract from the content of a csv file.

    The file must contain the datetime, open, high, low and close
    columns, while the volume, turnover and open_interest columns are
    optional.
    """
    symbol, exchange, vt_symbol = validate_vt_symbol(vt_symbol)
    value: Interval = normalize_interval(interval)

    reader: csv.DictReader = csv.DictReader(io.StringIO(content))

    if not reader.fieldnames:
        raise ValueError(_("CSV 文件缺少表头"))

    headers: dict[str, str] = {
        name.strip().lower(): name
        for name in reader.fieldnames
        if name
    }

    missing: list[str] = [
        name for name in ("datetime", "open", "high", "low", "close")
        if name not in headers
    ]

    if missing:
        raise ValueError(
            _("CSV 文件缺少字段：{}").format(", ".join(missing))
        )

    bars: list[BarData] = []

    for line_no, row in enumerate(reader, start=2):
        if not any(str(item or "").strip() for item in row.values()):
            continue

        try:
            bar: BarData = BarData(
                symbol=symbol,
                exchange=exchange,
                datetime=parse_datetime(read_cell(row, headers, "datetime")),
                interval=value,
                open_price=float(read_cell(row, headers, "open")),
                high_price=float(read_cell(row, headers, "high")),
                low_price=float(read_cell(row, headers, "low")),
                close_price=float(read_cell(row, headers, "close")),
                volume=float(read_cell(row, headers, "volume", "0")),
                turnover=float(read_cell(row, headers, "turnover", "0")),
                open_interest=float(read_cell(row, headers, "open_interest", "0")),
                gateway_name="CSV"
            )
        except ValueError as e:
            raise ValueError(
                _("第{}行数据格式错误：{}").format(line_no, e)
            ) from e

        bars.append(bar)

    if not bars:
        raise ValueError(_("CSV 文件中没有有效数据"))

    lab: AlphaLab = AlphaLab(lab_path)
    lab.save_bar_data(bars)

    return {
        "vt_symbol": vt_symbol,
        "interval": value.value,
        "count": len(bars),
    }


def read_cell(
    row: dict[str, str],
    headers: dict[str, str],
    field: str,
    default: str = ""
) -> str:
    """
    Read a cell of a csv row with a normalized field name.
    """
    name: str | None = headers.get(field)

    if name is None:
        return default

    value: str | None = row.get(name)

    if value is None:
        return default

    return value.strip()


def export_bars_csv(lab_path: str, vt_symbol: str, interval: str) -> str:
    """
    Export the bars of a contract into the desktop compatible csv format.
    """
    symbol, exchange, vt_symbol = validate_vt_symbol(vt_symbol)
    value: Interval = normalize_interval(interval)

    lab: AlphaLab = AlphaLab(lab_path)
    file: Path = get_bar_file(lab, vt_symbol, value)

    if not file.exists():
        raise FileNotFoundError(
            _("找不到{}的{}数据").format(vt_symbol, value.value)
        )

    frame: pl.DataFrame = pl.read_parquet(file)

    for name in ("volume", "turnover", "open_interest"):
        if name not in frame.columns:
            frame = frame.with_columns(pl.lit(0.0).alias(name))

    frame = frame.with_columns(
        pl.lit(symbol).alias("symbol"),
        pl.lit(exchange.value).alias("exchange"),
        pl.col("datetime").dt.strftime("%Y-%m-%d %H:%M:%S").alias("datetime"),
    )

    frame = frame.select(CSV_FIELDS)
    return frame.write_csv()


def delete_bars(lab_path: str, vt_symbol: str, interval: str) -> None:
    """
    Delete the bar file of a contract.
    """
    _symbol, _exchange, vt_symbol = validate_vt_symbol(vt_symbol)
    value: Interval = normalize_interval(interval)

    lab: AlphaLab = AlphaLab(lab_path)
    file: Path = get_bar_file(lab, vt_symbol, value)

    if not file.exists():
        raise FileNotFoundError(
            _("找不到{}的{}数据").format(vt_symbol, value.value)
        )

    file.unlink()


def get_contracts(lab_path: str) -> dict:
    """
    Return the contract settings of the lab.
    """
    lab: AlphaLab = AlphaLab(lab_path)
    return lab.load_contract_setttings()


def set_contract(
    lab_path: str,
    vt_symbol: str,
    long_rate: float,
    short_rate: float,
    size: float,
    pricetick: float,
    price_limit: float | None = None,
    slippage: float | None = None
) -> None:
    """
    Save the contract settings of the lab.
    """
    _symbol, _exchange, vt_symbol = validate_vt_symbol(vt_symbol)
    lab: AlphaLab = AlphaLab(lab_path)
    lab.add_contract_setting(
        vt_symbol=vt_symbol,
        long_rate=long_rate,
        short_rate=short_rate,
        size=size,
        pricetick=pricetick,
        price_limit=price_limit,
        slippage=slippage
    )

