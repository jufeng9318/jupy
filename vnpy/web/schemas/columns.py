"""
Column metadata of the monitoring tables.

This is a Qt free mirror of the monitor definitions found in
``vnpy/trader/ui/widget.py``, so that the web frontend renders exactly
the same tables as the desktop application.
"""

from vnpy.trader.locale import _


# The primary key of each table, empty for the append only tables
MONITOR_DATA_KEYS: dict[str, str] = {
    "tick": "vt_symbol",
    "log": "",
    "trade": "",
    "order": "vt_orderid",
    "position": "vt_positionid",
    "account": "vt_accountid",
    "quote": "vt_quoteid",
}


# The columns of each table, mirroring the headers of the desktop monitors
MONITOR_COLUMNS: dict[str, list[dict[str, str | bool]]] = {
    "tick": [
        {"field": "symbol", "display": _("代码"), "update": False},
        {"field": "exchange", "display": _("交易所"), "update": False},
        {"field": "name", "display": _("名称"), "update": True},
        {"field": "last_price", "display": _("最新价"), "update": True},
        {"field": "volume", "display": _("成交量"), "update": True},
        {"field": "open_price", "display": _("开盘价"), "update": True},
        {"field": "high_price", "display": _("最高价"), "update": True},
        {"field": "low_price", "display": _("最低价"), "update": True},
        {"field": "bid_price_1", "display": _("买1价"), "update": True},
        {"field": "bid_volume_1", "display": _("买1量"), "update": True},
        {"field": "ask_price_1", "display": _("卖1价"), "update": True},
        {"field": "ask_volume_1", "display": _("卖1量"), "update": True},
        {"field": "datetime", "display": _("时间"), "update": True},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
    "log": [
        {"field": "time", "display": _("时间"), "update": False},
        {"field": "msg", "display": _("信息"), "update": False},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
    "trade": [
        {"field": "tradeid", "display": _("成交号"), "update": False},
        {"field": "orderid", "display": _("委托号"), "update": False},
        {"field": "symbol", "display": _("代码"), "update": False},
        {"field": "exchange", "display": _("交易所"), "update": False},
        {"field": "direction", "display": _("方向"), "update": False},
        {"field": "offset", "display": _("开平"), "update": False},
        {"field": "price", "display": _("价格"), "update": False},
        {"field": "volume", "display": _("数量"), "update": False},
        {"field": "datetime", "display": _("时间"), "update": False},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
    "order": [
        {"field": "orderid", "display": _("委托号"), "update": False},
        {"field": "reference", "display": _("来源"), "update": False},
        {"field": "symbol", "display": _("代码"), "update": False},
        {"field": "exchange", "display": _("交易所"), "update": False},
        {"field": "type", "display": _("类型"), "update": False},
        {"field": "direction", "display": _("方向"), "update": False},
        {"field": "offset", "display": _("开平"), "update": False},
        {"field": "price", "display": _("价格"), "update": False},
        {"field": "volume", "display": _("总数量"), "update": True},
        {"field": "traded", "display": _("已成交"), "update": True},
        {"field": "status", "display": _("状态"), "update": True},
        {"field": "datetime", "display": _("时间"), "update": True},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
    "position": [
        {"field": "symbol", "display": _("代码"), "update": False},
        {"field": "exchange", "display": _("交易所"), "update": False},
        {"field": "direction", "display": _("方向"), "update": False},
        {"field": "volume", "display": _("数量"), "update": True},
        {"field": "yd_volume", "display": _("昨仓"), "update": True},
        {"field": "frozen", "display": _("冻结"), "update": True},
        {"field": "price", "display": _("均价"), "update": True},
        {"field": "pnl", "display": _("盈亏"), "update": True},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
    "account": [
        {"field": "accountid", "display": _("账号"), "update": False},
        {"field": "balance", "display": _("余额"), "update": True},
        {"field": "frozen", "display": _("冻结"), "update": True},
        {"field": "available", "display": _("可用"), "update": True},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
    "quote": [
        {"field": "quoteid", "display": _("报价号"), "update": False},
        {"field": "reference", "display": _("来源"), "update": False},
        {"field": "symbol", "display": _("代码"), "update": False},
        {"field": "exchange", "display": _("交易所"), "update": False},
        {"field": "bid_offset", "display": _("买开平"), "update": False},
        {"field": "bid_volume", "display": _("买量"), "update": False},
        {"field": "bid_price", "display": _("买价"), "update": False},
        {"field": "ask_price", "display": _("卖价"), "update": False},
        {"field": "ask_volume", "display": _("卖量"), "update": False},
        {"field": "ask_offset", "display": _("卖开平"), "update": False},
        {"field": "status", "display": _("状态"), "update": True},
        {"field": "datetime", "display": _("时间"), "update": True},
        {"field": "gateway_name", "display": _("接口"), "update": False},
    ],
}


def get_columns(name: str) -> list[dict[str, str | bool]]:
    """
    Return the column definitions of a specific table.
    """
    return MONITOR_COLUMNS.get(name, [])


def get_data_key(name: str) -> str:
    """
    Return the primary key of a specific table.
    """
    return MONITOR_DATA_KEYS.get(name, "")


# Active orders share the columns and primary key of the order table
MONITOR_DATA_KEYS["active_order"] = MONITOR_DATA_KEYS["order"]
MONITOR_COLUMNS["active_order"] = MONITOR_COLUMNS["order"]
