"""
Trading operations exposed to the web frontend.

The functions of this module adapt the trading platform API to the
json friendly structures used by the REST and websocket interfaces.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from vnpy.trader.constant import Direction, Exchange, Offset, OrderType
from vnpy.trader.engine import MainEngine
from vnpy.trader.object import (
    CancelRequest,
    ContractData,
    OrderData,
    OrderRequest,
    PositionData,
    SubscribeRequest,
    TickData
)
from vnpy.trader.utility import extract_vt_symbol, get_digits

from ..bridge.payloads import to_payload
from .gateway_catalog import (
    build_catalog,
    build_form,
    get_spec,
    load_saved_setting,
    save_saved_setting,
)
from .paper_gateway import PAPER_GATEWAY_NAME, PaperGateway

if TYPE_CHECKING:
    from ..core.runtime import Runtime


LIVE_CONFIRM_ACTIONS: frozenset[str] = frozenset({"connect", "order"})


@dataclass(frozen=True)
class LiveConfirmation:
    """
    One time confirmation token of a live trading action.
    """

    token: str
    user_id: str
    action: str
    gateway_name: str
    detail: dict[str, Any]
    expires_at: float


def _cleanup_confirmations_locked(runtime: Runtime) -> None:
    """
    Remove the expired live confirmations of the runtime.
    """
    now: float = time.monotonic()
    expired: list[str] = [
        token
        for token, item in runtime.live_confirmations.items()
        if item.expires_at <= now
    ]

    for token in expired:
        runtime.live_confirmations.pop(token, None)


def issue_live_confirmation(
    runtime: Runtime,
    user_id: str,
    action: str,
    gateway_name: str,
    detail: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    Issue a short lived one time token for a live trading action.
    """
    if action not in LIVE_CONFIRM_ACTIONS:
        raise ValueError("不支持的实盘确认动作")

    if is_paper_gateway(gateway_name):
        raise ValueError("模拟盘操作无需实盘二次确认")

    if gateway_name not in runtime.main_engine.gateways:
        raise ValueError(f"接口{gateway_name}尚未添加，请先在交易接口列表中点击添加")

    ttl: float = max(0.001, float(runtime.config.live_confirm_ttl))
    token: str = secrets.token_urlsafe(18)
    now: float = time.monotonic()
    confirmation: LiveConfirmation = LiveConfirmation(
        token=token,
        user_id=user_id,
        action=action,
        gateway_name=gateway_name,
        detail=dict(detail or {}),
        expires_at=now + ttl,
    )

    with runtime.trading_lock:
        _cleanup_confirmations_locked(runtime)
        runtime.live_confirmations[token] = confirmation

    expires_at: datetime = datetime.now() + timedelta(seconds=ttl)

    return {
        "token": token,
        "action": action,
        "gateway_name": gateway_name,
        "expires_in": ttl,
        "expires_at": expires_at.astimezone().isoformat(timespec="seconds"),
    }


def consume_live_confirmation(
    runtime: Runtime,
    token: str,
    user_id: str,
    action: str,
    gateway_name: str
) -> None:
    """
    Validate and consume a one time live confirmation token.
    """
    value: str = (token or "").strip()

    with runtime.trading_lock:
        _cleanup_confirmations_locked(runtime)

        if not value:
            raise ValueError("实盘操作需要二次确认，请先获取确认令牌")

        confirmation: Any = runtime.live_confirmations.get(value)
        if confirmation is None:
            raise ValueError("实盘确认令牌无效或已过期，请重新确认")

        if confirmation.expires_at <= time.monotonic():
            runtime.live_confirmations.pop(value, None)
            raise ValueError("实盘确认令牌已过期，请重新确认")

        if (
            confirmation.user_id != user_id
            or confirmation.action != action
            or confirmation.gateway_name != gateway_name
        ):
            raise ValueError("实盘确认令牌与当前操作不匹配")

        runtime.live_confirmations.pop(value, None)


def clear_live_confirmations(runtime: Runtime) -> None:
    """
    Discard every pending live confirmation token.
    """
    with runtime.trading_lock:
        runtime.live_confirmations.clear()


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


def is_paper_gateway(gateway_name: str) -> bool:
    """
    Return whether a gateway name refers to the built-in paper gateway.
    """
    if gateway_name == PAPER_GATEWAY_NAME:
        return True

    spec = get_spec(gateway_name)
    return bool(spec is not None and spec.builtin)


def get_paper_gateway(main_engine: MainEngine) -> PaperGateway | None:
    """
    Return the registered paper gateway of the platform.
    """
    gateway = main_engine.gateways.get(PAPER_GATEWAY_NAME)
    if isinstance(gateway, PaperGateway):
        return gateway
    return None


def get_trading_status(
    main_engine: MainEngine,
    runtime: Runtime,
    trading_enabled: bool
) -> dict[str, Any]:
    """
    Return the trading switch, halt flag and paper gateway status.
    """
    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)

    return {
        "trading_enabled": trading_enabled,
        "trading_halted": runtime.trading_halted,
        "paper_registered": PAPER_GATEWAY_NAME in main_engine.gateways,
        "paper_connected": bool(paper_gateway is not None and paper_gateway.connected),
        "gateways": runtime.gateway_monitor.get_status(),
    }


def emergency_stop(main_engine: MainEngine, runtime: Runtime) -> int:
    """
    Halt trading and cancel every active order of all gateways.
    """
    with runtime.trading_lock:
        runtime.trading_halted = True
        runtime.live_confirmations.clear()

    return cancel_all(main_engine)


def emergency_resume(runtime: Runtime) -> None:
    """
    Clear the emergency halt flag.
    """
    with runtime.trading_lock:
        runtime.trading_halted = False


def publish_paper_tick(main_engine: MainEngine, payload: dict[str, Any]) -> dict[str, Any]:
    """
    Publish a simulated tick into the paper gateway.
    """
    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)
    if paper_gateway is None:
        raise ValueError("模拟盘尚未添加")

    symbol: str = str(payload.get("symbol", "")).strip()
    if not symbol:
        raise ValueError("请输入模拟行情合约代码")

    exchange_value: str = str(payload.get("exchange", "")).strip()
    try:
        exchange: Exchange = Exchange(exchange_value)
    except ValueError as e:
        raise ValueError(f"不支持的交易所：{exchange_value}") from e

    price: float = float(payload.get("price", 0) or 0)
    bid_price: float | None = _optional_float(payload.get("bid_price"))
    ask_price: float | None = _optional_float(payload.get("ask_price"))
    bid_volume: float = float(payload.get("bid_volume", 0) or 0)
    ask_volume: float = float(payload.get("ask_volume", 0) or 0)
    tick_time: datetime | None = _parse_tick_time(payload.get("datetime"))

    tick: TickData = paper_gateway.publish_tick(
        symbol=symbol,
        exchange=exchange,
        price=price,
        bid_price=bid_price,
        ask_price=ask_price,
        bid_volume=bid_volume,
        ask_volume=ask_volume,
        tick_time=tick_time,
    )
    return to_payload(tick)


def _parse_tick_time(value: Any) -> datetime | None:
    """
    Parse the optional simulated tick time.
    """
    if value is None or value == "":
        return None

    try:
        parsed: datetime = datetime.fromisoformat(str(value))
    except ValueError as e:
        raise ValueError(f"模拟行情时间格式错误：{value}") from e

    if parsed.tzinfo is not None:
        parsed = parsed.replace(tzinfo=None)
    return parsed


def reset_paper(main_engine: MainEngine, initial_capital: float | None = None) -> dict[str, Any]:
    """
    Reset the ledger of the paper gateway.
    """
    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)
    if paper_gateway is None:
        raise ValueError("模拟盘尚未添加")

    paper_gateway.reset(initial_capital)
    return paper_gateway.get_state()


def get_paper_rules(main_engine: MainEngine) -> list[dict[str, Any]]:
    """
    Return the effective paper trading rules of every known contract.
    """
    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)
    if paper_gateway is None:
        raise ValueError("模拟盘尚未添加")

    return paper_gateway.get_contract_rules()


def set_paper_rule(
    main_engine: MainEngine,
    payload: dict[str, Any]
) -> dict[str, Any]:
    """
    Configure the price limit, slippage or fee rates of a paper contract.
    """
    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)
    if paper_gateway is None:
        raise ValueError("模拟盘尚未添加")

    raw_symbol: str = str(payload.get("vt_symbol", "")).strip()
    if not raw_symbol:
        raise ValueError("请输入合约代码")

    try:
        symbol, exchange = extract_vt_symbol(raw_symbol)
    except ValueError as e:
        raise ValueError(f"合约代码无效：{e}") from e

    vt_symbol: str = f"{symbol}.{exchange.value}"
    overrides: dict[str, float] = {}

    for field in (
        "price_limit",
        "slippage",
        "long_rate",
        "short_rate",
        "size",
        "pricetick",
    ):
        raw_value: Any = payload.get(field)
        if raw_value is None or raw_value == "":
            continue

        try:
            value: float = float(raw_value)
        except (TypeError, ValueError) as e:
            raise ValueError(f"{field}必须是数字") from e

        if field in ("size", "pricetick") and value <= 0:
            raise ValueError(f"{field}必须大于0")

        if field not in ("size", "pricetick") and value < 0:
            raise ValueError(f"{field}不能小于0")

        overrides[field] = value

    return paper_gateway.set_contract_rule(vt_symbol, overrides)


def build_trade_reconciliation(
    main_engine: MainEngine
) -> dict[str, Any]:
    """
    Compare order traded volumes with the received trade reports.
    """
    orders: list[OrderData] = main_engine.get_all_orders()
    trades: list[Any] = main_engine.get_all_trades()
    orders_by_id: dict[str, OrderData] = {
        order.vt_orderid: order for order in orders
    }
    volumes_by_order: dict[str, float] = {}
    anomalies_by_gateway: dict[str, list[str]] = {}

    for trade in trades:
        order: OrderData | None = orders_by_id.get(trade.vt_orderid)

        if order is None:
            message: str = (
                f"成交{trade.vt_tradeid}找不到对应委托{trade.vt_orderid}"
            )
            anomalies_by_gateway.setdefault(
                trade.gateway_name, []
            ).append(message)
            continue

        volumes_by_order[order.vt_orderid] = (
            volumes_by_order.get(order.vt_orderid, 0.0)
            + float(trade.volume)
        )

    for order in orders:
        traded: float = float(order.traded)
        reported: float = volumes_by_order.get(order.vt_orderid, 0.0)

        if abs(traded - reported) > 1e-6:
            message = (
                f"委托{order.vt_orderid}累计成交{round(traded, 4)}"
                f"与成交回报{round(reported, 4)}不一致"
            )
            anomalies_by_gateway.setdefault(
                order.gateway_name, []
            ).append(message)

    anomalies: list[str] = [
        message
        for messages in anomalies_by_gateway.values()
        for message in messages
    ]

    return {
        "consistent": len(anomalies) == 0,
        "order_count": len(orders),
        "trade_count": len(trades),
        "anomalies": anomalies,
        "anomalies_by_gateway": anomalies_by_gateway,
    }


def reconcile(main_engine: MainEngine, runtime: Runtime) -> dict[str, Any]:
    """
    Build a reconciliation summary of every gateway and the paper ledger.
    """
    orders: list[OrderData] = main_engine.get_all_orders()
    active_orders: list[OrderData] = main_engine.get_all_active_orders()
    trades: list[Any] = main_engine.get_all_trades()
    positions: list[PositionData] = main_engine.get_all_positions()
    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)
    trade_reconciliation: dict[str, Any] = build_trade_reconciliation(main_engine)
    anomalies_by_gateway: dict[str, list[str]] = trade_reconciliation[
        "anomalies_by_gateway"
    ]
    gateways: list[dict[str, Any]] = []
    consistent: bool = bool(trade_reconciliation["consistent"])

    for gateway_name in main_engine.get_all_gateway_names():
        anomalies: list[str] = []
        connected: bool = True
        paper: bool = is_paper_gateway(gateway_name)

        if paper and paper_gateway is not None:
            connected = paper_gateway.connected
            anomalies = paper_gateway.check_consistency()

        anomalies = anomalies + list(anomalies_by_gateway.get(gateway_name, []))

        if anomalies:
            consistent = False

        gateways.append({
            "name": gateway_name,
            "connected": connected,
            "paper": paper,
            "orders": sum(1 for order in orders if order.gateway_name == gateway_name),
            "active_orders": sum(
                1 for order in active_orders if order.gateway_name == gateway_name
            ),
            "trades": sum(
                1 for trade in trades
                if trade.gateway_name == gateway_name
            ),
            "positions": sum(
                1 for position in positions
                if position.gateway_name == gateway_name and position.volume != 0
            ),
            "accounts": sum(
                1 for account in main_engine.get_all_accounts()
                if account.gateway_name == gateway_name
            ),
            "anomalies": anomalies,
        })

    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "trading_halted": runtime.trading_halted,
        "consistent": consistent,
        "gateways": gateways,
        "trade_reconciliation": {
            "consistent": trade_reconciliation["consistent"],
            "order_count": trade_reconciliation["order_count"],
            "trade_count": trade_reconciliation["trade_count"],
            "anomalies": trade_reconciliation["anomalies"],
        },
        "paper": paper_gateway.get_state() if paper_gateway is not None else None,
    }


def _optional_float(value: Any) -> float | None:
    """
    Convert an optional form value into a float.
    """
    if value is None or value == "":
        return None

    return float(value)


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
    if gateway_name not in main_engine.gateways:
        raise ValueError(f"接口{gateway_name}尚未添加，请先在交易接口列表中点击添加")

    paper_gateway: PaperGateway | None = get_paper_gateway(main_engine)
    if (
        paper_gateway is not None
        and gateway_name == paper_gateway.gateway_name
        and not paper_gateway.connected
    ):
        raise ValueError("模拟盘尚未连接，请先连接模拟盘")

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
