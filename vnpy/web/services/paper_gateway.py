"""
Built-in paper trading gateway of the web service.

The gateway keeps a local ledger in memory and matches orders against
simulated ticks injected through the web interface or cached from any
other gateway. It never talks to a real trading counter or broker.
"""

from __future__ import annotations

import copy
import threading
from datetime import datetime
from typing import Any

from vnpy.event import Event, EventEngine
from vnpy.trader.constant import Direction, Exchange, Offset, OrderType, Product, Status
from vnpy.trader.event import EVENT_CONTRACT, EVENT_TICK
from vnpy.trader.gateway import BaseGateway
from vnpy.trader.locale import _
from vnpy.trader.utility import extract_vt_symbol, round_to
from vnpy.trader.object import (
    AccountData,
    CancelRequest,
    ContractData,
    OrderData,
    OrderRequest,
    PositionData,
    SubscribeRequest,
    TickData,
    TradeData,
)


PAPER_GATEWAY_NAME: str = "PAPER"
DEFAULT_INITIAL_CAPITAL: float = 1_000_000.0
DEFAULT_FEE_RATE: float = 0.0003
DEFAULT_PRICE_LIMIT: float = 0.10
RULE_FIELDS: tuple[str, ...] = (
    "price_limit",
    "slippage",
    "long_rate",
    "short_rate",
    "size",
    "pricetick",
)

EQUITY_EXCHANGES: set[Exchange] = {Exchange.SSE, Exchange.SZSE, Exchange.BSE}


class PaperGateway(BaseGateway):
    """
    In-memory simulated trading gateway.

    Simplifications: short selling does not reserve margin, there is no
    T+1 or daily settlement, and resting orders only match on newly
    published ticks. Price limits, slippage and per side fee rates can
    be configured per contract to mirror the stage A backtest model.
    """

    default_name: str = PAPER_GATEWAY_NAME

    default_setting: dict[str, str | int | float | bool] = {
        "初始资金": DEFAULT_INITIAL_CAPITAL,
        "手续费率": DEFAULT_FEE_RATE,
    }

    exchanges: list[Exchange] = [
        Exchange.SSE,
        Exchange.SZSE,
        Exchange.BSE,
        Exchange.SHFE,
        Exchange.DCE,
        Exchange.CZCE,
        Exchange.CFFEX,
        Exchange.INE,
        Exchange.GFEX,
    ]

    def __init__(self, event_engine: EventEngine, gateway_name: str) -> None:
        """"""
        super().__init__(event_engine, gateway_name)

        self._lock: threading.RLock = threading.RLock()
        self.connected: bool = False
        self._subscribed: bool = False

        self.initial_capital: float = DEFAULT_INITIAL_CAPITAL
        self.fee_rate: float = DEFAULT_FEE_RATE
        self.balance: float = DEFAULT_INITIAL_CAPITAL
        self.frozen: float = 0.0
        self.fees: float = 0.0
        self.realized_pnl: float = 0.0

        self.order_count: int = 0
        self.trade_count: int = 0

        self.orders: dict[str, OrderData] = {}
        self.trades: dict[str, TradeData] = {}
        self.positions: dict[str, PositionData] = {}
        self.ticks: dict[str, TickData] = {}
        self.contracts: dict[str, ContractData] = {}
        self.pre_closes: dict[str, float] = {}
        self.contract_rules: dict[str, dict[str, float]] = {}

        self.order_action: dict[str, str] = {}
        self.order_frozen_cash: dict[str, float] = {}
        self.order_frozen_volume: dict[str, float] = {}
        self.order_frozen_position: dict[str, str] = {}

    def connect(self, setting: dict) -> None:
        """"""
        with self._lock:
            if self.connected:
                self.write_log(_("模拟盘已经连接"))
                return

            initial_capital: float = self._parse_float(
                setting.get("初始资金"), self.initial_capital
            )
            if initial_capital <= 0:
                initial_capital = DEFAULT_INITIAL_CAPITAL

            fee_rate: float = self._parse_float(
                setting.get("手续费率"), self.fee_rate
            )
            if fee_rate < 0:
                fee_rate = 0.0

            self.initial_capital = initial_capital
            self.fee_rate = fee_rate

            if not self.orders and not self.trades and not self.positions:
                self.balance = initial_capital
                self.frozen = 0.0

            if not self._subscribed:
                self.event_engine.register(EVENT_TICK, self._process_tick_event)
                self.event_engine.register(EVENT_CONTRACT, self._process_contract_event)
                self._subscribed = True

            self.connected = True
            self._emit_account()

        self.write_log(
            _("模拟盘已连接，初始资金{}，手续费率{}").format(initial_capital, fee_rate)
        )

    def close(self) -> None:
        """"""
        with self._lock:
            if self._subscribed:
                self.event_engine.unregister(EVENT_TICK, self._process_tick_event)
                self.event_engine.unregister(EVENT_CONTRACT, self._process_contract_event)
                self._subscribed = False

            self.connected = False

        self.write_log(_("模拟盘已断开"))

    def subscribe(self, req: SubscribeRequest) -> None:
        """"""
        self.write_log(_("模拟盘订阅行情：{}").format(req.vt_symbol))

    def query_account(self) -> None:
        """"""
        with self._lock:
            self._emit_account()

    def query_position(self) -> None:
        """"""
        with self._lock:
            for position in self.positions.values():
                self._emit_position(position)

    def send_order(self, req: OrderRequest) -> str:
        """"""
        with self._lock:
            self.order_count += 1
            order: OrderData = req.create_order_data(str(self.order_count), self.gateway_name)
            order.datetime = datetime.now()
            self.orders[order.vt_orderid] = order

            if not self.connected:
                return self._reject_order(order, _("模拟盘尚未连接"))

            self._ensure_contract(order.symbol, order.exchange)

            error: str = self._prepare_order(order)
            if error:
                return self._reject_order(order, error)

            order.status = Status.NOTTRADED
            self._emit_order(order)

            tick: TickData | None = self.ticks.get(order.vt_symbol)
            self._match_order(order, tick)
            return order.vt_orderid

    def cancel_order(self, req: CancelRequest) -> None:
        """"""
        with self._lock:
            vt_orderid: str = f"{self.gateway_name}.{req.orderid}"
            order: OrderData | None = self.orders.get(vt_orderid)

            if order is None:
                self.write_log(_("模拟盘找不到委托：{}").format(req.orderid))
                return

            if not order.is_active():
                self.write_log(_("模拟盘委托已结束，无法撤单：{}").format(req.orderid))
                return

            self._finish_cancelled(order, _("用户撤单"))

    def publish_tick(
        self,
        symbol: str,
        exchange: Exchange,
        price: float,
        bid_price: float | None = None,
        ask_price: float | None = None,
        bid_volume: float = 0,
        ask_volume: float = 0,
        tick_time: datetime | None = None
    ) -> TickData:
        """
        Publish a simulated tick and match the resting orders.
        """
        if price <= 0:
            raise ValueError(_("模拟行情价格必须大于0"))

        bid: float = float(bid_price) if bid_price is not None and bid_price > 0 else float(price)
        ask: float = float(ask_price) if ask_price is not None and ask_price > 0 else float(price)

        tick: TickData = TickData(
            gateway_name=self.gateway_name,
            symbol=symbol,
            exchange=exchange,
            datetime=tick_time or datetime.now(),
            name=symbol,
            last_price=float(price),
            bid_price_1=bid,
            ask_price_1=ask,
            bid_volume_1=float(bid_volume),
            ask_volume_1=float(ask_volume),
        )

        with self._lock:
            if not self.connected:
                raise ValueError(_("模拟盘尚未连接"))

            self._ensure_contract(symbol, exchange)
            self._store_tick_locked(tick)
            self.on_tick(tick)
            self._match_active_orders(tick.vt_symbol)

        return tick

    def reset(self, initial_capital: float | None = None) -> None:
        """
        Clear the simulated ledger and restore the initial capital.
        """
        with self._lock:
            if initial_capital is not None and initial_capital > 0:
                self.initial_capital = float(initial_capital)

            self.balance = self.initial_capital
            self.frozen = 0.0
            self.fees = 0.0
            self.realized_pnl = 0.0
            self.order_count = 0
            self.trade_count = 0

            self.orders.clear()
            self.trades.clear()
            self.order_action.clear()
            self.order_frozen_cash.clear()
            self.order_frozen_volume.clear()
            self.order_frozen_position.clear()

            for position in self.positions.values():
                position.volume = 0.0
                position.frozen = 0.0
                position.price = 0.0
                position.pnl = 0.0
                position.yd_volume = 0.0
                self._emit_position(position)

            self.positions.clear()
            self.ticks.clear()
            self.pre_closes.clear()
            self._emit_account()

        self.write_log(_("模拟账户已重置，初始资金{}").format(self.initial_capital))

    def get_effective_rule(self, vt_symbol: str) -> dict[str, Any]:
        """
        Return the effective trading rule of a contract.
        """
        with self._lock:
            try:
                symbol, exchange = extract_vt_symbol(vt_symbol)
            except ValueError:
                symbol, exchange = vt_symbol, Exchange.LOCAL

            contract: ContractData | None = self.contracts.get(vt_symbol)
            rule: dict[str, float] = self.contract_rules.get(vt_symbol, {})
            is_equity: bool = exchange in EQUITY_EXCHANGES

            default_price_limit: float = (
                DEFAULT_PRICE_LIMIT if is_equity else 0.0
            )
            default_size: float = 1.0 if is_equity else 10.0
            default_pricetick: float = 0.01 if is_equity else 1.0

            return {
                "vt_symbol": vt_symbol,
                "symbol": symbol,
                "price_limit": float(
                    rule.get("price_limit", default_price_limit)
                ),
                "slippage": float(rule.get("slippage", 0.0)),
                "long_rate": float(rule.get("long_rate", self.fee_rate)),
                "short_rate": float(rule.get("short_rate", self.fee_rate)),
                "size": float(
                    rule.get(
                        "size",
                        contract.size if contract is not None else default_size,
                    )
                ),
                "pricetick": float(
                    rule.get(
                        "pricetick",
                        contract.pricetick
                        if contract is not None
                        else default_pricetick,
                    )
                ),
            }

    def get_contract_rules(self) -> list[dict[str, Any]]:
        """
        Return the effective rules of every known contract.
        """
        with self._lock:
            symbols: set[str] = set(self.contracts)
            symbols.update(self.contract_rules)
            symbols.update(self.ticks)
            symbols.update(position.vt_symbol for position in self.positions.values())
            return [self.get_effective_rule(symbol) for symbol in sorted(symbols)]

    def set_contract_rule(
        self,
        vt_symbol: str,
        overrides: dict[str, float]
    ) -> dict[str, Any]:
        """
        Configure the price limit, slippage or fee rates of a contract.
        """
        with self._lock:
            symbol, exchange = extract_vt_symbol(vt_symbol)
            contract: ContractData = self._ensure_contract(symbol, exchange)
            rule: dict[str, float] = self.contract_rules.setdefault(
                vt_symbol, {}
            )

            for field in RULE_FIELDS:
                if field not in overrides:
                    continue

                value: float = float(overrides[field])
                rule[field] = value

                if field == "size":
                    contract.size = value
                elif field == "pricetick":
                    contract.pricetick = value

            return self.get_effective_rule(vt_symbol)

    def get_state(self) -> dict[str, Any]:
        """
        Return a summary of the simulated ledger for reconciliation.
        """
        with self._lock:
            active_orders: list[OrderData] = [
                order for order in self.orders.values() if order.is_active()
            ]
            positions: list[dict[str, Any]] = []

            for position in self.positions.values():
                if position.volume == 0 and position.frozen == 0:
                    continue

                positions.append({
                    "vt_symbol": position.vt_symbol,
                    "direction": position.direction.value,
                    "volume": position.volume,
                    "frozen": position.frozen,
                    "price": round(position.price, 4),
                    "pnl": round(position.pnl, 4),
                })

            return {
                "connected": self.connected,
                "initial_capital": round(self.initial_capital, 4),
                "balance": round(self.balance, 4),
                "frozen": round(self.frozen, 4),
                "available": round(self.balance - self.frozen, 4),
                "fees": round(self.fees, 4),
                "realized_pnl": round(self.realized_pnl, 4),
                "order_count": self.order_count,
                "trade_count": self.trade_count,
                "active_order_count": len(active_orders),
                "positions": positions,
            }

    def check_consistency(self) -> list[str]:
        """
        Check the internal ledger invariants and return any anomaly text.
        """
        anomalies: list[str] = []

        with self._lock:
            if self.frozen < -1e-6:
                anomalies.append(_("冻结资金为负数：{}").format(self.frozen))

            if self.balance - self.frozen < -1e-6:
                anomalies.append(_("可用资金为负数：{}").format(self.balance - self.frozen))

            frozen_cash_total: float = sum(self.order_frozen_cash.values())
            if abs(frozen_cash_total - self.frozen) > 0.01:
                anomalies.append(
                    _("冻结资金与委托占用不一致：{} / {}").format(
                        round(frozen_cash_total, 4), round(self.frozen, 4)
                    )
                )

            active_ids: set[str] = set()
            for order in self.orders.values():
                if order.is_active():
                    active_ids.add(order.vt_orderid)

                if order.traded < -1e-9 or order.traded > order.volume + 1e-9:
                    anomalies.append(
                        _("委托{}成交量异常：{} / {}").format(
                            order.vt_orderid, order.traded, order.volume
                        )
                    )

                if not order.is_active() and order.vt_orderid in self.order_frozen_cash:
                    anomalies.append(
                        _("非活动委托{}仍占用冻结资金").format(order.vt_orderid)
                    )

            for vt_orderid in self.order_frozen_cash:
                if vt_orderid not in active_ids:
                    anomalies.append(
                        _("冻结资金记录对应不到活动委托：{}").format(vt_orderid)
                    )

            frozen_volume_by_position: dict[str, float] = {}
            for vt_orderid, volume in self.order_frozen_volume.items():
                vt_positionid: str = self.order_frozen_position.get(vt_orderid, "")
                frozen_volume_by_position[vt_positionid] = (
                    frozen_volume_by_position.get(vt_positionid, 0.0) + volume
                )

            for position in self.positions.values():
                if position.volume < -1e-9:
                    anomalies.append(
                        _("持仓{}数量为负数：{}").format(position.vt_positionid, position.volume)
                    )

                if position.frozen < -1e-9:
                    anomalies.append(
                        _("持仓{}冻结数量为负数：{}").format(position.vt_positionid, position.frozen)
                    )

                if position.frozen > position.volume + 1e-9:
                    anomalies.append(
                        _("持仓{}冻结数量超过持仓：{} / {}").format(
                            position.vt_positionid, position.frozen, position.volume
                        )
                    )

                expected_frozen: float = frozen_volume_by_position.get(
                    position.vt_positionid, 0.0
                )
                if abs(expected_frozen - position.frozen) > 1e-6:
                    anomalies.append(
                        _("持仓{}冻结数量与委托占用不一致：{} / {}").format(
                            position.vt_positionid, expected_frozen, position.frozen
                        )
                    )

            for vt_positionid, volume in frozen_volume_by_position.items():
                if volume > 1e-9 and vt_positionid not in self.positions:
                    anomalies.append(
                        _("冻结持仓记录对应不到持仓：{}").format(vt_positionid)
                    )

        return anomalies

    def _store_tick_locked(self, tick: TickData) -> None:
        """
        Cache a tick and remember the previous price as pre close.
        """
        existing: TickData | None = self.ticks.get(tick.vt_symbol)
        if existing is not None and existing.last_price > 0:
            self.pre_closes[tick.vt_symbol] = float(existing.last_price)

        self.ticks[tick.vt_symbol] = tick

    def _fee_rate_for(
        self,
        vt_symbol: str,
        direction: Direction | None
    ) -> float:
        """
        Return the per side fee rate used by the paper account.
        """
        rule: dict[str, Any] = self.get_effective_rule(vt_symbol)
        if direction == Direction.LONG:
            return float(rule["long_rate"])
        return float(rule["short_rate"])

    def _check_price_limit(self, order: OrderData) -> str:
        """
        Validate that a priced order stays inside the daily price limit.
        """
        if order.price <= 0:
            return ""

        pre_close: float = self.pre_closes.get(order.vt_symbol, 0.0)
        if pre_close <= 0:
            return ""

        rule: dict[str, Any] = self.get_effective_rule(order.vt_symbol)
        price_limit: float = float(rule["price_limit"])
        if price_limit <= 0:
            return ""

        pricetick: float = float(rule["pricetick"])
        limit_up: float = round_to(pre_close * (1.0 + price_limit), pricetick)
        limit_down: float = round_to(pre_close * (1.0 - price_limit), pricetick)

        if order.price > limit_up + 1e-9 or order.price < limit_down - 1e-9:
            return _("委托价格超出涨跌停范围：{} - {}").format(
                limit_down, limit_up
            )

        return ""

    def _adjust_fill_price(self, order: OrderData, price: float) -> float:
        """
        Apply slippage, price tick rounding and price limit clamping.
        """
        rule: dict[str, Any] = self.get_effective_rule(order.vt_symbol)
        slippage: float = float(rule["slippage"])
        adjusted: float = float(price)

        if slippage > 0:
            if order.direction == Direction.LONG:
                adjusted = adjusted * (1.0 + slippage)
            else:
                adjusted = adjusted * (1.0 - slippage)

        pricetick: float = float(rule["pricetick"])
        if pricetick > 0:
            adjusted = round_to(adjusted, pricetick)

        pre_close: float = self.pre_closes.get(order.vt_symbol, 0.0)
        price_limit: float = float(rule["price_limit"])
        if pre_close > 0 and price_limit > 0 and pricetick > 0:
            limit_up: float = round_to(
                pre_close * (1.0 + price_limit), pricetick
            )
            limit_down: float = round_to(
                pre_close * (1.0 - price_limit), pricetick
            )
            adjusted = min(max(adjusted, limit_down), limit_up)

        return adjusted

    def _process_tick_event(self, event: Event) -> None:
        """"""
        tick: TickData = event.data

        with self._lock:
            if not self.connected:
                return

            if self.ticks.get(tick.vt_symbol) is tick:
                return

            self._store_tick_locked(tick)
            self._match_active_orders(tick.vt_symbol)

    def _process_contract_event(self, event: Event) -> None:
        """"""
        contract: ContractData = event.data

        with self._lock:
            if contract.vt_symbol not in self.contracts:
                self.contracts[contract.vt_symbol] = contract

    def _prepare_order(self, order: OrderData) -> str:
        """
        Validate a new order, classify it and freeze funds or positions.
        """
        if order.direction not in (Direction.LONG, Direction.SHORT):
            return _("不支持的委托方向")

        if order.volume <= 0:
            return _("委托数量必须大于0")

        if (
            order.type in (OrderType.LIMIT, OrderType.STOP, OrderType.FAK, OrderType.FOK)
            and order.price <= 0
        ):
            return _("委托价格必须大于0")

        if order.type not in (
            OrderType.LIMIT,
            OrderType.MARKET,
            OrderType.STOP,
            OrderType.FAK,
            OrderType.FOK,
        ):
            return _("不支持的委托类型")

        price_error: str = self._check_price_limit(order)
        if price_error:
            return price_error

        tick: TickData | None = self.ticks.get(order.vt_symbol)
        if order.type == OrderType.MARKET:
            if tick is None:
                return _("缺少行情，无法提交市价委托")

            if self._market_price(order, tick) <= 0:
                return _("缺少行情，无法提交市价委托")

        buy: bool = order.direction == Direction.LONG
        closing: bool = order.offset in (
            Offset.CLOSE,
            Offset.CLOSETODAY,
            Offset.CLOSEYESTERDAY,
        )

        if not closing and order.offset == Offset.NONE and not buy:
            long_position: PositionData | None = self.positions.get(
                self._position_id(order.vt_symbol, Direction.LONG)
            )
            if long_position is not None and long_position.volume > 0:
                closing = True

        if closing:
            return self._prepare_closing_order(order, buy, tick)

        return self._prepare_opening_order(order, buy, tick)

    def _prepare_closing_order(
        self,
        order: OrderData,
        buy: bool,
        tick: TickData | None
    ) -> str:
        """"""
        position_direction: Direction = Direction.SHORT if buy else Direction.LONG
        vt_positionid: str = self._position_id(order.vt_symbol, position_direction)
        position: PositionData | None = self.positions.get(vt_positionid)

        available: float = (
            position.volume - position.frozen if position is not None else 0.0
        )
        if position is None or available + 1e-9 < order.volume:
            return _("可平仓位不足")

        required_cash: float = 0.0
        if buy:
            reference_price: float = order.price
            if order.type == OrderType.MARKET:
                if tick is None:
                    return _("缺少行情，无法提交市价委托")
                reference_price = self._market_price(order, tick)

            size: float = self._contract_size(order.symbol, order.exchange)
            fee_rate: float = self._fee_rate_for(order.vt_symbol, order.direction)
            required_cash = reference_price * order.volume * size * (1.0 + fee_rate)

            if required_cash > self.balance - self.frozen + 1e-6:
                return _("可用资金不足")

        if required_cash > 0:
            self.frozen += required_cash
            self.order_frozen_cash[order.vt_orderid] = required_cash

        position.frozen += order.volume
        self._emit_position(position)
        self.order_frozen_volume[order.vt_orderid] = order.volume
        self.order_frozen_position[order.vt_orderid] = vt_positionid
        self.order_action[order.vt_orderid] = (
            "close_long" if position_direction == Direction.LONG else "close_short"
        )
        return ""

    def _prepare_opening_order(
        self,
        order: OrderData,
        buy: bool,
        tick: TickData | None
    ) -> str:
        """"""
        if not buy:
            self.order_action[order.vt_orderid] = "open_short"
            return ""

        reference_price = order.price
        if order.type == OrderType.MARKET:
            if tick is None:
                return _("缺少行情，无法提交市价委托")
            reference_price = self._market_price(order, tick)

        size: float = self._contract_size(order.symbol, order.exchange)
        fee_rate: float = self._fee_rate_for(order.vt_symbol, order.direction)
        required_cash: float = reference_price * order.volume * size * (1.0 + fee_rate)

        if required_cash > self.balance - self.frozen + 1e-6:
            return _("可用资金不足")

        self.frozen += required_cash
        self.order_frozen_cash[order.vt_orderid] = required_cash
        self.order_action[order.vt_orderid] = "open_long"
        return ""

    def _reject_order(self, order: OrderData, reason: str) -> str:
        """"""
        order.status = Status.REJECTED
        order.datetime = datetime.now()
        self._emit_order(order)
        self.write_log(_("模拟盘拒单：{}").format(reason))
        return order.vt_orderid

    def _finish_cancelled(self, order: OrderData, reason: str) -> None:
        """"""
        if not order.is_active():
            return

        order.status = Status.CANCELLED
        order.datetime = datetime.now()
        self._release_frozen(order)
        self._emit_order(order)
        self.write_log(_("模拟盘撤单：{}").format(reason))

    def _match_active_orders(self, vt_symbol: str) -> None:
        """"""
        tick: TickData | None = self.ticks.get(vt_symbol)
        if tick is None:
            return

        for order in list(self.orders.values()):
            if order.vt_symbol != vt_symbol:
                continue
            if not order.is_active():
                continue
            self._match_order(order, tick)

    def _execution_price(self, order: OrderData, tick: TickData) -> float | None:
        """"""
        buy: bool = order.direction == Direction.LONG

        if order.type == OrderType.MARKET:
            price: float = self._market_price(order, tick)
            return price if price > 0 else None

        if order.type == OrderType.STOP:
            reference: float = tick.last_price
            if reference <= 0:
                return None

            if buy and reference + 1e-9 >= order.price:
                return reference
            if not buy and reference - 1e-9 <= order.price:
                return reference
            return None

        if buy:
            ask: float = tick.ask_price_1 if tick.ask_price_1 > 0 else tick.last_price
            if ask > 0 and order.price + 1e-9 >= ask:
                return ask
            return None

        bid: float = tick.bid_price_1 if tick.bid_price_1 > 0 else tick.last_price
        if bid > 0 and order.price - 1e-9 <= bid:
            return bid
        return None

    def _match_order(self, order: OrderData, tick: TickData | None) -> None:
        """"""
        if not order.is_active():
            return

        remaining: float = order.volume - order.traded
        if remaining <= 1e-9:
            return

        if tick is None:
            if order.type in (OrderType.MARKET, OrderType.FAK, OrderType.FOK):
                self._finish_cancelled(order, _("缺少行情，委托撤销"))
            return

        price: float | None = self._execution_price(order, tick)
        if price is None or price <= 0:
            if order.type == OrderType.MARKET:
                self._finish_cancelled(order, _("缺少行情，市价委托撤销"))
            elif order.type in (OrderType.FAK, OrderType.FOK):
                self._finish_cancelled(order, _("委托未成交，已撤销"))
            return

        price = self._adjust_fill_price(order, price)
        if price <= 0:
            return

        buy: bool = order.direction == Direction.LONG
        book_volume: float = tick.ask_volume_1 if buy else tick.bid_volume_1
        available: float = book_volume if book_volume > 0 else remaining

        if order.type == OrderType.FOK and available + 1e-9 < remaining:
            self._finish_cancelled(order, _("FOK委托无法全部成交，已撤销"))
            return

        fill_volume: float = min(remaining, available)
        if fill_volume <= 1e-9:
            if order.type in (OrderType.FAK, OrderType.FOK, OrderType.MARKET):
                self._finish_cancelled(order, _("无可用对手盘，委托撤销"))
            return

        self._execute_fill(order, price, fill_volume)

        if order.is_active() and order.type in (
            OrderType.FAK,
            OrderType.FOK,
            OrderType.MARKET,
        ):
            self._finish_cancelled(order, _("剩余数量已撤销"))

    def _execute_fill(self, order: OrderData, price: float, volume: float) -> None:
        """"""
        if volume <= 0:
            return

        action: str = self.order_action.get(order.vt_orderid, "")
        if not action:
            self._finish_cancelled(order, _("委托状态异常"))
            return

        remaining_before: float = order.volume - order.traded

        frozen_cash: float = self.order_frozen_cash.get(order.vt_orderid, 0.0)
        if frozen_cash > 0 and remaining_before > 0:
            release: float = min(frozen_cash, frozen_cash * volume / remaining_before)
            self.order_frozen_cash[order.vt_orderid] = max(0.0, frozen_cash - release)
            self.frozen = max(0.0, self.frozen - release)

        size: float = self._contract_size(order.symbol, order.exchange)
        amount: float = price * volume * size
        fee: float = amount * self._fee_rate_for(order.vt_symbol, order.direction)
        self.fees += fee

        if action == "open_long":
            position: PositionData = self._get_position(
                order.symbol, order.exchange, Direction.LONG
            )
            total_volume: float = position.volume + volume
            if total_volume > 0:
                position.price = (
                    position.price * position.volume + price * volume
                ) / total_volume
            position.volume = total_volume
            self.balance -= amount + fee
            self._emit_position(position)
        elif action == "open_short":
            position = self._get_position(order.symbol, order.exchange, Direction.SHORT)
            total_volume = position.volume + volume
            if total_volume > 0:
                position.price = (
                    position.price * position.volume + price * volume
                ) / total_volume
            position.volume = total_volume
            self.balance += amount - fee
            self._emit_position(position)
        elif action == "close_long":
            position = self._get_position(order.symbol, order.exchange, Direction.LONG)
            self._release_frozen_volume(order.vt_orderid, volume)
            pnl: float = (price - position.price) * volume * size
            position.pnl += pnl
            self.realized_pnl += pnl
            position.volume = max(0.0, position.volume - volume)
            if position.volume <= 1e-9:
                position.price = 0.0
            self.balance += amount - fee
            self._emit_position(position)
        elif action == "close_short":
            position = self._get_position(order.symbol, order.exchange, Direction.SHORT)
            self._release_frozen_volume(order.vt_orderid, volume)
            pnl = (position.price - price) * volume * size
            position.pnl += pnl
            self.realized_pnl += pnl
            position.volume = max(0.0, position.volume - volume)
            if position.volume <= 1e-9:
                position.price = 0.0
            self.balance -= amount + fee
            self._emit_position(position)

        self.trade_count += 1
        trade: TradeData = TradeData(
            gateway_name=self.gateway_name,
            symbol=order.symbol,
            exchange=order.exchange,
            orderid=order.orderid,
            tradeid=str(self.trade_count),
            direction=order.direction,
            offset=order.offset,
            price=price,
            volume=volume,
            datetime=datetime.now(),
        )
        self.trades[trade.vt_tradeid] = trade
        self.on_trade(copy.copy(trade))

        order.traded += volume
        if order.traded >= order.volume - 1e-9:
            order.traded = order.volume
            order.status = Status.ALLTRADED
        else:
            order.status = Status.PARTTRADED
        order.datetime = datetime.now()

        if not order.is_active():
            leftover_cash: float = self.order_frozen_cash.pop(order.vt_orderid, 0.0)
            if leftover_cash > 0:
                self.frozen = max(0.0, self.frozen - leftover_cash)

            leftover_volume: float = self.order_frozen_volume.pop(order.vt_orderid, 0.0)
            vt_positionid: str = self.order_frozen_position.pop(order.vt_orderid, "")
            if leftover_volume > 0 and vt_positionid:
                leftover_position: PositionData | None = self.positions.get(vt_positionid)
                if leftover_position is not None:
                    leftover_position.frozen = max(
                        0.0, leftover_position.frozen - leftover_volume
                    )
                    self._emit_position(leftover_position)

            self.order_action.pop(order.vt_orderid, None)

        self._emit_order(order)
        self._emit_account()

    def _release_frozen(self, order: OrderData) -> None:
        """"""
        frozen_cash: float = self.order_frozen_cash.pop(order.vt_orderid, 0.0)
        if frozen_cash > 0:
            self.frozen = max(0.0, self.frozen - frozen_cash)

        frozen_volume: float = self.order_frozen_volume.pop(order.vt_orderid, 0.0)
        vt_positionid: str = self.order_frozen_position.pop(order.vt_orderid, "")
        self.order_action.pop(order.vt_orderid, None)

        if frozen_volume > 0 and vt_positionid:
            position: PositionData | None = self.positions.get(vt_positionid)
            if position is not None:
                position.frozen = max(0.0, position.frozen - frozen_volume)
                self._emit_position(position)

    def _release_frozen_volume(self, vt_orderid: str, volume: float) -> None:
        """"""
        frozen: float = self.order_frozen_volume.get(vt_orderid, 0.0)
        if frozen <= 0 or volume <= 0:
            return

        release: float = min(volume, frozen)
        self.order_frozen_volume[vt_orderid] = max(0.0, frozen - release)

        vt_positionid: str = self.order_frozen_position.get(vt_orderid, "")
        position: PositionData | None = self.positions.get(vt_positionid)
        if position is not None:
            position.frozen = max(0.0, position.frozen - release)

    def _market_price(self, order: OrderData, tick: TickData) -> float:
        """"""
        if order.direction == Direction.LONG:
            return tick.ask_price_1 if tick.ask_price_1 > 0 else tick.last_price
        return tick.bid_price_1 if tick.bid_price_1 > 0 else tick.last_price

    def _contract_size(self, symbol: str, exchange: Exchange) -> float:
        """"""
        contract: ContractData = self._ensure_contract(symbol, exchange)
        return float(contract.size)

    def _ensure_contract(self, symbol: str, exchange: Exchange) -> ContractData:
        """"""
        vt_symbol: str = f"{symbol}.{exchange.value}"
        contract: ContractData | None = self.contracts.get(vt_symbol)
        if contract is not None:
            return contract

        if exchange in EQUITY_EXCHANGES:
            product: Product = Product.EQUITY
            size: float = 1.0
            pricetick: float = 0.01
        else:
            product = Product.FUTURES
            size = 10.0
            pricetick = 1.0

        contract = ContractData(
            gateway_name=self.gateway_name,
            symbol=symbol,
            exchange=exchange,
            name=symbol,
            product=product,
            size=size,
            pricetick=pricetick,
        )
        self.contracts[vt_symbol] = contract
        self.on_contract(contract)
        return contract

    def _get_position(self, symbol: str, exchange: Exchange, direction: Direction) -> PositionData:
        """"""
        vt_symbol: str = f"{symbol}.{exchange.value}"
        vt_positionid: str = self._position_id(vt_symbol, direction)
        position: PositionData | None = self.positions.get(vt_positionid)

        if position is None:
            position = PositionData(
                gateway_name=self.gateway_name,
                symbol=symbol,
                exchange=exchange,
                direction=direction,
            )
            self.positions[vt_positionid] = position

        return position

    def _position_id(self, vt_symbol: str, direction: Direction) -> str:
        """"""
        return f"{self.gateway_name}.{vt_symbol}.{direction.value}"

    def _emit_order(self, order: OrderData) -> None:
        """"""
        self.on_order(copy.copy(order))

    def _emit_position(self, position: PositionData) -> None:
        """"""
        self.on_position(copy.copy(position))

    def _emit_account(self) -> None:
        """"""
        account: AccountData = AccountData(
            gateway_name=self.gateway_name,
            accountid=self.gateway_name,
            balance=round(self.balance, 4),
            frozen=round(self.frozen, 4),
        )
        self.on_account(account)

    def _parse_float(self, value: Any, default: float) -> float:
        """"""
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
