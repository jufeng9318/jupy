"""
Conversion of the trading platform events into json payloads.
"""

from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

from vnpy.trader.event import (
    EVENT_ACCOUNT,
    EVENT_CONTRACT,
    EVENT_LOG,
    EVENT_ORDER,
    EVENT_POSITION,
    EVENT_QUOTE,
    EVENT_TICK,
    EVENT_TRADE
)
from vnpy.trader.object import BarData


# Mapping of the event type to the channel name used by the frontend
EVENT_CHANNELS: dict[str, str] = {
    EVENT_TICK: "tick",
    EVENT_LOG: "log",
    EVENT_TRADE: "trade",
    EVENT_ORDER: "order",
    EVENT_POSITION: "position",
    EVENT_ACCOUNT: "account",
    EVENT_QUOTE: "quote",
    EVENT_CONTRACT: "contract",
}


def get_channel(event_type: str) -> str:
    """
    Return the channel name of an event type.
    """
    return EVENT_CHANNELS.get(event_type, event_type)


def to_jsonable(value: Any) -> Any:
    """
    Convert a value into a json serializable type.
    """
    if value is None or isinstance(value, (str, bool, int, float)):
        return value

    if isinstance(value, Enum):
        return value.value

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}

    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(v) for v in value]

    if is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: to_jsonable(getattr(value, f.name))
            for f in fields(value)
        }

    return str(value)


def to_payload(data: Any) -> dict[str, Any]:
    """
    Convert the data of an event into a json payload.
    """
    if is_dataclass(data) and not isinstance(data, type):
        payload: dict[str, Any] = {
            f.name: to_jsonable(getattr(data, f.name))
            for f in fields(data)
        }

        # The primary keys are derived in __post_init__ and are not fields
        for key in ("vt_symbol", "vt_orderid", "vt_tradeid", "vt_positionid", "vt_accountid", "vt_quoteid"):
            value: Any = getattr(data, key, None)
            if value is not None:
                payload[key] = value

        return payload

    return {"value": to_jsonable(data)}


def get_vt_symbol(data: Any) -> str:
    """
    Return the symbol of the event data.
    """
    value: Any = getattr(data, "vt_symbol", "")
    return str(value) if value else ""


def get_row_key(channel: str, payload: dict[str, Any], vt_symbol: str = "") -> str:
    """
    Return the primary key used by the monitoring tables.

    Tick and quote style channels are keyed by contract. Order, trade and
    similar channels must use their own identifiers, otherwise multiple
    rows of the same contract overwrite each other in the frontend.
    """
    from ..schemas.columns import get_data_key

    data_key: str = get_data_key(channel)

    if data_key:
        value: Any = payload.get(data_key)
        if value is not None and value != "":
            return str(value)

    if channel == "trade":
        trade_id: Any = payload.get("vt_tradeid") or payload.get("tradeid")
        if trade_id:
            return str(trade_id)

    return vt_symbol


def bar_to_kline(bar: BarData) -> dict[str, Any]:
    """
    Convert a bar into the payload format of the kline charts.
    """
    return {
        "timestamp": int(bar.datetime.timestamp() * 1000),
        "datetime": bar.datetime.isoformat(),
        "vt_symbol": bar.vt_symbol,
        "interval": bar.interval.value if bar.interval else "",
        "open": bar.open_price,
        "high": bar.high_price,
        "low": bar.low_price,
        "close": bar.close_price,
        "volume": bar.volume,
        "turnover": bar.turnover,
        "open_interest": bar.open_interest,
    }
