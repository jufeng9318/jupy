"""
Trading operations exposed to the web frontend.

The functions of this module adapt the trading platform API to the
json friendly structures used by the REST and websocket interfaces.
"""

from typing import Any

from vnpy.trader.constant import Direction, Exchange, Offset, OrderType
from vnpy.trader.engine import MainEngine
from vnpy.trader.object import (
    CancelRequest,
    ContractData,
    OrderData,
    OrderRequest,
    PositionData,
    SubscribeRequest
)
from vnpy.trader.utility import get_digits

from ..bridge.payloads import to_payload
from .gateway_catalog import (
    build_catalog,
    build_form,
    load_saved_setting,
    save_saved_setting,
)


def coerce_setting(default_setting: dict[str, Any], setting: dict[str, Any]) -> dict[str, Any]:
    """
    Convert the submitted values to the types declared by the gateway.
    """
    coerced: dict[str, Any] = {}

    for field_name, default_value in default_setting.items():
        raw_value: Any = setting.get(field_name, default_value)

        if isinstance(default_value, list):
            coerced[field_name] = str(raw_value)
            continue

        field_type: type = type(default_value)

        try:
            coerced[field_name] = field_type(raw_value)
        except (TypeError, ValueError):
            coerced[field_name] = field_type()

    return coerced


# The data sources of each monitoring channel
CHANNEL_SOURCES: dict[str, str] = {
    "tick": "get_all_ticks",
    "order": "get_all_orders",
    "active_order": "get_all_active_orders",
    "trade": "get_all_trades",
    "position": "get_all_positions",
    "account": "get_all_accounts",
    "quote": "get_all_quotes",
    "contract": "get_all_contracts",
}


def get_gateways(main_engine: MainEngine) -> list[str]:
    """
    Return the names of the registered gateways.
    """
    return list(main_engine.get_all_gateway_names())


def get_gateway_catalog(main_engine: MainEngine) -> list[dict[str, Any]]:
    """
    Return the catalog of supported gateways and their status.
    """
    return build_catalog(main_engine)


def get_gateway_form(main_engine: MainEngine, gateway_name: str) -> dict[str, Any]:
    """
    Return the connection form of a gateway.
    """
    return build_form(main_engine, gateway_name)


def add_gateway(gateway_name: str) -> str:
    """
    Install and register a gateway selected from the web interface.
    """
    from ..core.runtime import get_runtime

    return get_runtime().add_gateway(gateway_name)


def get_exchanges(main_engine: MainEngine) -> list[str]:
    """
    Return the exchanges supported by the gateways.
    """
    return [exchange.value for exchange in main_engine.get_all_exchanges()]


def get_default_setting(main_engine: MainEngine, gateway_name: str) -> dict:
    """
    Return the default connection setting of a gateway.
    """
    setting: dict | None = main_engine.get_default_setting(gateway_name)

    if setting is None:
        form: dict[str, Any] = build_form(main_engine, gateway_name)
        return dict(form.get("setting") or {})

    merged: dict[str, Any] = dict(setting)
    saved: dict[str, Any] = load_saved_setting(gateway_name)

    for key, value in saved.items():
        if key in merged:
            merged[key] = value

    return merged


def connect(main_engine: MainEngine, gateway_name: str, setting: dict) -> None:
    """
    Connect to a gateway with the given setting.
    """
    if gateway_name not in main_engine.gateways:
        raise ValueError(f"接口{gateway_name}尚未添加，请先在交易接口列表中点击添加")

    default_setting: dict[str, Any] = dict(main_engine.get_default_setting(gateway_name) or {})
    coerced: dict[str, Any] = coerce_setting(default_setting, setting) if default_setting else dict(setting)

    save_saved_setting(gateway_name, coerced)
    main_engine.connect(coerced, gateway_name)


def disconnect(main_engine: MainEngine, gateway_name: str) -> None:
    """
    Disconnect from a gateway.
    """
    gateway = main_engine.gateways.get(gateway_name)

    if gateway is None:
        raise ValueError(f"找不到网关{gateway_name}")

    main_engine.write_log(f"断开连接：{gateway_name}", gateway_name)
    gateway.close()


def get_contracts(main_engine: MainEngine, flt: str = "") -> list[dict[str, Any]]:
    """
    Return the contracts of the trading platform.
    """
    contracts: list[ContractData] = main_engine.get_all_contracts()

    if flt:
        keyword: str = flt.strip().lower()
        contracts = [
            c for c in contracts
            if keyword in c.vt_symbol.lower()
            or keyword in c.symbol.lower()
            or keyword in c.name.lower()
        ]

    payloads: list[dict[str, Any]] = []

    for contract in contracts:
        payload: dict[str, Any] = to_payload(contract)
        payload["price_digits"] = get_digits(contract.pricetick)
        payloads.append(payload)

    return payloads


def get_contract(main_engine: MainEngine, vt_symbol: str) -> dict[str, Any] | None:
    """
    Return a single contract with its price digits.
    """
    contract: ContractData | None = main_engine.get_contract(vt_symbol)

    if contract is None:
        return None

    payload: dict[str, Any] = to_payload(contract)
    payload["price_digits"] = get_digits(contract.pricetick)
    return payload


def get_snapshot(main_engine: MainEngine, channel: str) -> list[dict[str, Any]]:
    """
    Return the current snapshot of a monitoring channel.
    """
    source: str = CHANNEL_SOURCES.get(channel, "")

    if not source:
        return []

    getter = getattr(main_engine, source)
    return [to_payload(item) for item in getter()]


def send_order(main_engine: MainEngine, payload: dict[str, Any]) -> str:
    """
    Send a new order manually.
    """
    symbol: str = payload.get("symbol", "")
    if not symbol:
        raise ValueError("请输入合约代码")

    volume: float = float(payload.get("volume", 0))
    if not volume:
        raise ValueError("请输入委托数量")

    price: float = float(payload.get("price", 0) or 0)

    req: OrderRequest = OrderRequest(
        symbol=symbol,
        exchange=Exchange(payload["exchange"]),
        direction=Direction(payload["direction"]),
        type=OrderType(payload.get("type", OrderType.LIMIT.value)),
        volume=volume,
        price=price,
        offset=Offset(payload.get("offset", Offset.NONE.value)),
        reference="WebTrading"
    )

    gateway_name: str = payload.get("gateway_name", "")
    return main_engine.send_order(req, gateway_name)


def cancel_order(main_engine: MainEngine, vt_orderid: str) -> None:
    """
    Cancel a specific order.
    """
    order: OrderData | None = main_engine.get_order(vt_orderid)

    if order is None:
        raise ValueError("找不到该委托")

    req: CancelRequest = order.create_cancel_request()
    main_engine.cancel_order(req, order.gateway_name)


def cancel_all(main_engine: MainEngine) -> int:
    """
    Cancel all the active orders.
    """
    orders: list[OrderData] = main_engine.get_all_active_orders()

    for order in orders:
        req: CancelRequest = order.create_cancel_request()
        main_engine.cancel_order(req, order.gateway_name)

    return len(orders)


def subscribe(main_engine: MainEngine, payload: dict[str, Any]) -> None:
    """
    Subscribe the tick data of a contract.
    """
    req: SubscribeRequest = SubscribeRequest(
        symbol=payload["symbol"],
        exchange=Exchange(payload["exchange"])
    )
    main_engine.subscribe(req, payload["gateway_name"])


def close_position(main_engine: MainEngine, payload: dict[str, Any]) -> dict[str, Any]:
    """
    Build a reverse closing order from a position.

    Mirrors the position backfill rule of the desktop trading widget.
    """
    vt_symbol: str = payload.get("vt_symbol", "")
    position: PositionData | None = None

    for data in main_engine.get_all_positions():
        if data.vt_symbol == vt_symbol:
            position = data
            break

    if position is None:
        raise ValueError("找不到该持仓")

    if position.direction == Direction.SHORT:
        direction: Direction = Direction.LONG
    elif position.direction == Direction.LONG:
        direction = Direction.SHORT
    else:
        direction = Direction.SHORT if position.volume > 0 else Direction.LONG

    return {
        "symbol": position.symbol,
        "exchange": position.exchange.value,
        "direction": direction.value,
        "offset": Offset.CLOSE.value,
        "volume": abs(position.volume),
        "gateway_name": position.gateway_name,
    }
