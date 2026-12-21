"""
Data profiling layer of the AI assistant.

The profiling answers the questions a researcher asks before running a
backtest: how much data is there, what is missing, what does the price
distribution look like and can the requested period be aggregated into
the requested bar period.

The layer only reads the stored parquet files, it never starts a backtest.
"""

import math
from datetime import datetime, timedelta, date, time as dt_time
from typing import Any

import polars as pl

from vnpy.alpha.lab import AlphaLab
from vnpy.trader.constant import Interval


# The maximum number of rows read from a single contract file
MAX_ROWS_PER_SYMBOL: int = 2_000_000

# The maximum number of rows read from all the contract files of a lab
MAX_TOTAL_ROWS: int = 5_000_000

# The number of gaps returned by a profile report
MAX_GAPS: int = 50

# The intraday periods that can be aggregated from the minute bars
INTRADAY_MINUTES: dict[str, int] = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "1h": 60,
}

# The trading sessions of a regular trading day, approximated with the
# mainland stock market hours
SESSION_RANGES: tuple[tuple[dt_time, dt_time], ...] = (
    (dt_time(9, 30), dt_time(11, 30)),
    (dt_time(13, 0), dt_time(15, 0)),
)


class ProfileError(Exception):
    """
    Raised when the profiling request is invalid.
    """


def _business_days(start: date, end: date) -> int:
    """
    Return the number of weekdays inside a date range.

    The trading calendar is not available in the lab, so the weekdays are
    used as an approximation of the trading days.
    """
    if end < start:
        return 0

    total: int = 0
    current: date = start

    while current <= end:
        if current.weekday() < 5:
            total += 1
        current += timedelta(days=1)

    return total


def _trading_minutes(start: datetime, end: datetime) -> int:
    """
    Return the number of trading minutes inside a datetime range.

    Only the regular sessions of the weekdays are counted, so overnight
    and weekend gaps are never reported as missing bars.
    """
    if end <= start:
        return 0

    total: int = 0
    day: date = start.date()

    while day <= end.date():
        if day.weekday() < 5:
            for begin, finish in SESSION_RANGES:
                segment_start: datetime = max(start, datetime.combine(day, begin))
                segment_end: datetime = min(end, datetime.combine(day, finish))

                if segment_end > segment_start:
                    total += int(
                        (segment_end - segment_start).total_seconds() // 60
                    )

        day += timedelta(days=1)

    return total


def _session_slot(
    dt: datetime,
    interval: str
) -> tuple[date, int, int] | None:
    """
    Return the session and the slot a datetime belongs to.

    Bars outside the regular sessions, for example the night session of
    futures, return None and are excluded from the gap detection.
    """
    minute_of_day: int = dt.hour * 60 + dt.minute
    step: int = INTRADAY_MINUTES.get(interval, 1)

    for index, (begin, finish) in enumerate(SESSION_RANGES):
        begin_minute: int = begin.hour * 60 + begin.minute
        finish_minute: int = finish.hour * 60 + finish.minute

        if begin_minute <= minute_of_day < finish_minute:
            return dt.date(), index, (minute_of_day - begin_minute) // step

    return None


def _find_gaps(
    timestamps: list[datetime],
    interval: str
) -> list[dict[str, Any]]:
    """
    Find the missing slots between the observed bars.

    The daily bars are compared with the weekday calendar, which is only
    an approximation of the trading calendar, so the daily gaps are
    marked as approximate.
    """
    gaps: list[dict[str, Any]] = []

    if len(timestamps) < 2:
        return gaps

    approximate: bool = interval == "d"

    for previous, current in zip(timestamps, timestamps[1:], strict=False):
        if interval == "d":
            expected: int = _business_days(previous.date(), current.date())
            missing = expected - 2
        else:
            previous_slot = _session_slot(previous, interval)
            current_slot = _session_slot(current, interval)

            if previous_slot is None or current_slot is None:
                continue

            if previous_slot[0] != current_slot[0] or previous_slot[1] != current_slot[1]:
                continue

            missing = current_slot[2] - previous_slot[2] - 1

        if missing <= 0:
            continue

        gaps.append({
            "start": previous.isoformat(),
            "end": current.isoformat(),
            "bars": missing,
            "approximate": approximate,
        })

        if len(gaps) >= MAX_GAPS:
            break

    return gaps


def _to_float(value: Any, default: float = 0.0) -> float:
    """
    Convert an aggregate value into a float, falling back to a default.
    """
    if value is None:
        return default

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _calculate_stats(frame: pl.DataFrame, interval: str) -> dict[str, Any]:
    """
    Calculate the price and volume statistics of a contract.
    """
    if frame.is_empty():
        return {}

    stats: dict[str, Any] = {}

    close: pl.Series = frame["close"]
    valid: pl.Series = close.is_not_null() & (close != 0)
    close_valid: pl.Series = close.filter(valid)

    if not close_valid.is_empty():
        stats["close_min"] = _to_float(close_valid.min())
        stats["close_max"] = _to_float(close_valid.max())
        stats["close_mean"] = _to_float(close_valid.mean())
        stats["close_std"] = _to_float(close_valid.std())

        for label, quantile in (
            ("p10", 0.1),
            ("p25", 0.25),
            ("p50", 0.5),
            ("p75", 0.75),
            ("p90", 0.9),
        ):
            stats[f"close_{label}"] = _to_float(close_valid.quantile(quantile))

        returns: pl.Series = close_valid.pct_change().drop_nulls()

        if not returns.is_empty():
            return_std: float = _to_float(returns.std())
            stats["return_std"] = return_std
            stats["return_mean"] = _to_float(returns.mean())

            annual_factor: float = 240 if interval == "d" else 240 * 240
            stats["annual_volatility"] = return_std * math.sqrt(annual_factor)

    if "volume" in frame.columns:
        volume: pl.Series = frame["volume"].fill_null(0)
        stats["volume_mean"] = _to_float(volume.mean())
        stats["volume_max"] = _to_float(volume.max())

    if "turnover" in frame.columns:
        turnover: pl.Series = frame["turnover"].fill_null(0)
        stats["turnover_mean"] = _to_float(turnover.mean())
        stats["turnover_sum"] = _to_float(turnover.sum())

    return stats


def _load_frame(
    path: Any,
    start: datetime,
    end: datetime
) -> tuple[pl.DataFrame, bool]:
    """
    Load the bars of a contract inside a date range.

    Returns the frame and a flag telling whether the file was truncated.
    """
    try:
        frame: pl.DataFrame = pl.read_parquet(path)
    except Exception:
        return pl.DataFrame(), False

    if frame.is_empty() or "datetime" not in frame.columns:
        return pl.DataFrame(), False

    dtype: Any = frame.schema.get("datetime")

    if isinstance(dtype, pl.Datetime) and dtype.time_zone:
        frame = frame.with_columns(pl.col("datetime").dt.replace_time_zone(None))

    truncated: bool = frame.height > MAX_ROWS_PER_SYMBOL

    if truncated:
        frame = frame.tail(MAX_ROWS_PER_SYMBOL)

    frame = frame.filter(
        (pl.col("datetime") >= start) & (pl.col("datetime") <= end)
    )

    return frame, truncated


def _count_invalid(frame: pl.DataFrame) -> int:
    """
    Count the bars without a usable price.
    """
    if frame.is_empty() or "close" not in frame.columns:
        return 0

    close: pl.Series = frame["close"]
    invalid: pl.Series = close.is_null() | (close == 0)

    if "open" in frame.columns:
        invalid = invalid | frame["open"].is_null() | (frame["open"] == 0)

    return int(invalid.sum())


def _distinct_dates(frame: pl.DataFrame) -> int:
    """
    Count the number of trading dates inside the frame.
    """
    if frame.is_empty() or "datetime" not in frame.columns:
        return 0

    return int(frame["datetime"].dt.date().n_unique())


def profile_contract(
    lab_path: str,
    vt_symbol: str,
    interval: str,
    start: datetime,
    end: datetime
) -> dict[str, Any]:
    """
    Build the profile of a single contract.
    """
    lab: AlphaLab = AlphaLab(lab_path)
    value: Interval = Interval.DAILY if interval == "d" else Interval.MINUTE
    folder = lab.daily_path if value == Interval.DAILY else lab.minute_path
    path = folder.joinpath(f"{vt_symbol}.parquet")

    item: dict[str, Any] = {
        "vt_symbol": vt_symbol,
        "interval": interval,
        "exists": path.exists(),
        "count": 0,
        "expected": 0,
        "coverage": 0.0,
        "first": "",
        "last": "",
        "distinct_dates": 0,
        "invalid_count": 0,
        "gaps": [],
        "stats": {},
        "truncated": False,
    }

    if not path.exists():
        return item

    frame, truncated = _load_frame(path, start, end)
    item["truncated"] = truncated

    if interval == "d":
        expected: int = _business_days(start.date(), end.date())
    else:
        step: int = INTRADAY_MINUTES.get(interval, 1)
        expected = _trading_minutes(start, end) // step

    item["expected"] = expected

    if frame.is_empty():
        return item

    count: int = frame.height
    item["count"] = count
    item["invalid_count"] = _count_invalid(frame)
    item["distinct_dates"] = _distinct_dates(frame)

    if expected > 0:
        item["coverage"] = round(min(count / expected, 1.0), 4)

    timestamps: list[datetime] = [
        dt.replace(tzinfo=None) if dt.tzinfo else dt
        for dt in frame["datetime"].to_list()
    ]
    item["first"] = timestamps[0].isoformat()
    item["last"] = timestamps[-1].isoformat()
    item["gaps"] = _find_gaps(timestamps, interval)
    item["stats"] = _calculate_stats(frame, interval)

    return item


def check_contract_settings(
    lab_path: str,
    vt_symbols: list[str]
) -> dict[str, Any]:
    """
    Check the contract settings required by a backtest.

    The judgement is identical to the one applied before a backtest, so
    that the profile never reports a different reason than the one the
    backtest would report.
    """
    lab: AlphaLab = AlphaLab(lab_path)
    settings: dict = lab.load_contract_setttings()

    required: tuple[str, ...] = (
        "long_rate",
        "short_rate",
        "size",
        "pricetick",
    )

    missing: list[str] = []
    incomplete: list[str] = []

    for vt_symbol in vt_symbols:
        setting: dict | None = settings.get(vt_symbol, None)

        if setting is None:
            missing.append(vt_symbol)
        elif any(key not in setting for key in required):
            incomplete.append(vt_symbol)

    return {
        "ok": not missing and not incomplete,
        "missing": missing,
        "incomplete": incomplete,
    }


def detect_usable_periods(
    lab_path: str,
    vt_symbols: list[str]
) -> dict[str, bool]:
    """
    Detect the bar periods that can be built from the stored data.

    The lab only stores the minute and the daily bars, so the longer
    intraday periods are aggregated from the minute bars. A period is
    only usable when at least one contract has the required data.
    """
    lab: AlphaLab = AlphaLab(lab_path)

    has_minute: bool = False
    has_daily: bool = False

    for vt_symbol in vt_symbols:
        if lab.minute_path.joinpath(f"{vt_symbol}.parquet").exists():
            has_minute = True

        if lab.daily_path.joinpath(f"{vt_symbol}.parquet").exists():
            has_daily = True

    usable: dict[str, bool] = {"d": has_daily}

    for period in ("1m", "5m", "15m", "1h"):
        usable[period] = has_minute

    return usable


def build_profile(
    lab_path: str,
    vt_symbols: list[str],
    interval: str,
    start: datetime,
    end: datetime
) -> dict[str, Any]:
    """
    Build the profile of a lab inside a date range.

    The report is the contract shared by the model, the frontend and the
    tests, so its shape must stay stable.
    """
    if not vt_symbols:
        raise ProfileError("请至少选择一个合约")

    if interval != "d" and interval not in INTRADAY_MINUTES:
        raise ProfileError(f"不支持的K线周期：{interval}")

    if start >= end:
        raise ProfileError("开始时间必须早于结束时间")

    contracts: list[dict[str, Any]] = []
    total_rows: int = 0
    truncated: bool = False

    for vt_symbol in vt_symbols:
        item: dict[str, Any] = profile_contract(
            lab_path, vt_symbol, interval, start, end
        )
        contracts.append(item)
        total_rows += int(item.get("count", 0))

        if item.get("truncated"):
            truncated = True

        if total_rows > MAX_TOTAL_ROWS:
            truncated = True
            break

    missing_contracts: list[str] = [
        item["vt_symbol"] for item in contracts if not item["exists"]
    ]

    report: dict[str, Any] = {
        "lab_path": lab_path,
        "interval": interval,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "contracts": contracts,
        "missing_contracts": missing_contracts,
        "usable_periods": detect_usable_periods(lab_path, vt_symbols),
        "contract_issues": check_contract_settings(lab_path, vt_symbols),
        "total_rows": total_rows,
        "truncated": truncated,
    }

    covered: list[float] = [
        float(item["coverage"])
        for item in contracts
        if item["exists"] and item["count"]
    ]

    report["avg_coverage"] = round(
        sum(covered) / len(covered), 4
    ) if covered else 0.0

    return report
