"""
Live strategy runner of the web service.

The runner drives AlphaStrategy instances with simulated ticks of the
built-in paper gateway, aggregating the ticks into period bars, keeping
a strategy level ledger and enforcing basic order level risk controls.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import polars as pl

from vnpy.alpha.lab import AlphaLab
from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.event import Event
from vnpy.strategy_manager.engine import aggregate_signals
from vnpy.trader.constant import Direction, Exchange, Interval, Offset, OrderType, Status
from vnpy.trader.event import EVENT_ORDER, EVENT_TICK, EVENT_TRADE
from vnpy.trader.locale import _
from vnpy.trader.object import (
    BarData,
    CancelRequest,
    OrderData,
    OrderRequest,
    TickData,
    TradeData,
)
from vnpy.trader.utility import extract_vt_symbol, round_to

from ..bridge.payloads import to_payload
from ..core.paths import (
    get_user_lab_path,
    get_user_strategy_run_path,
    list_users,
    sanitize_lab_name,
)
from ..security.ast_guard import assert_safe
from .bar_service import validate_vt_symbol
from .paper_gateway import PAPER_GATEWAY_NAME, PaperGateway

if TYPE_CHECKING:
    from ..core.runtime import Runtime


INTERVAL_MINUTES: dict[str, int] = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "1h": 60,
}

ACTIVE_RUN_STATUSES: tuple[str, ...] = ("running", "paused")

ACTIVE_ORDER_STATUS_VALUES: frozenset[str] = frozenset({
    Status.SUBMITTING.value,
    Status.NOTTRADED.value,
    Status.PARTTRADED.value,
})

RUN_ID_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

MAX_LOG_COUNT: int = 500
MAX_ALERT_COUNT: int = 200
MAX_REJECTION_COUNT: int = 200
MAX_TRADE_COUNT: int = 1000

INTERRUPTED_MESSAGE: str = _("服务重启导致策略运行中断，请人工确认后重新启动")


def _now_iso() -> str:
    """
    Return the current local time in iso format.
    """
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _hash_source(source: str) -> str:
    """
    Compute the source hash matching the backtest record format.
    """
    return hashlib.sha1(source.encode("utf-8")).hexdigest()


def _seconds_since(timestamp: str) -> float:
    """
    Return the elapsed seconds since an iso timestamp.
    """
    if not timestamp:
        return 0.0

    try:
        value: datetime = datetime.fromisoformat(timestamp)
    except ValueError:
        return 0.0

    return max(0.0, time.time() - value.timestamp())


def _resolve_record_monitor_alerts(data: dict[str, Any], now: str, reason: str) -> None:
    """
    Resolve the active monitor alerts of a persisted record.
    """
    raw_monitor: Any = data.get("monitor_alerts")
    if not isinstance(raw_monitor, dict):
        return

    raw_alerts: Any = data.get("alerts")
    alerts: list[Any] = list(raw_alerts) if isinstance(raw_alerts, list) else []

    for alert in raw_monitor.values():
        if not isinstance(alert, dict) or alert.get("status") != "active":
            continue

        alert["status"] = "resolved"
        alert["resolved_at"] = now
        alert["resolved_reason"] = reason
        alerts.append({
            "time": now,
            "level": str(alert.get("severity") or "warning"),
            "message": _("告警解除：{}（{}）").format(
                alert.get("message", ""), reason
            ),
            "alert_id": str(alert.get("id") or ""),
            "kind": str(alert.get("kind") or ""),
            "severity": str(alert.get("severity") or "warning"),
            "status": "resolved",
            "acknowledged": bool(alert.get("acknowledged", False)),
        })

    data["monitor_alerts"] = raw_monitor
    data["alerts"] = alerts[-MAX_ALERT_COUNT:]


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """
    Write a json file atomically.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path = path.with_name(f"{path.name}.tmp")

    with open(temp_path, mode="w", encoding="UTF-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    temp_path.replace(path)


def _bucket_start(dt: datetime, minutes: int) -> datetime:
    """
    Return the start of the period a tick belongs to.
    """
    return dt.replace(
        minute=(dt.minute // minutes) * minutes,
        second=0,
        microsecond=0,
    )


def _naive_datetime(dt: datetime) -> datetime:
    """
    Normalize a datetime into a naive local value for period bucketing.
    """
    if dt.tzinfo is not None:
        return dt.replace(tzinfo=None)
    return dt


@dataclass(frozen=True)
class RiskLimits:
    """
    Risk control limits of a strategy run.
    """

    max_order_volume: float = 0.0
    max_position: float = 0.0
    max_daily_loss: float = 0.0
    max_orders_per_minute: int = 0

    def to_dict(self) -> dict[str, float | int]:
        """
        Convert the limits into a json friendly dict.
        """
        return {
            "max_order_volume": self.max_order_volume,
            "max_position": self.max_position,
            "max_daily_loss": self.max_daily_loss,
            "max_orders_per_minute": self.max_orders_per_minute,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RiskLimits:
        """
        Build the limits from a request or persisted dict.
        """
        return cls(
            max_order_volume=max(0.0, float(data.get("max_order_volume", 0) or 0)),
            max_position=max(0.0, float(data.get("max_position", 0) or 0)),
            max_daily_loss=max(0.0, float(data.get("max_daily_loss", 0) or 0)),
            max_orders_per_minute=max(
                0, int(float(data.get("max_orders_per_minute", 0) or 0))
            ),
        )


def load_signal_index(
    user_id: str,
    lab_name: str,
    signal_name: str,
    interval: str
) -> dict[datetime, pl.DataFrame]:
    """
    Load the optional signal file of a user lab and index it by datetime.
    """
    lab_path: str = str(get_user_lab_path(user_id, lab_name))
    lab: AlphaLab = AlphaLab(lab_path)
    loaded: pl.DataFrame | None = lab.load_signal(signal_name)

    if loaded is None:
        raise ValueError(_("找不到信号文件：{}").format(signal_name))

    minutes: int = INTERVAL_MINUTES[interval]
    if minutes > 1:
        loaded = aggregate_signals(loaded, minutes)

    index: dict[datetime, pl.DataFrame] = {}

    if loaded.is_empty():
        return index

    for value in loaded["datetime"].unique().to_list():
        if not isinstance(value, datetime):
            continue

        dt_value: datetime = _naive_datetime(value)
        index[dt_value] = loaded.filter(pl.col("datetime") == value)

    return index


def recover_interrupted_runs(data_root: Path) -> int:
    """
    Mark the runs left active by a previous service process as interrupted.
    """
    root: Path = Path(data_root)
    users_dir: Path = root.joinpath("users")

    if not users_dir.exists():
        return 0

    recovered: int = 0

    for path in users_dir.glob("*/strategy_runs/*.json"):
        try:
            with open(path, encoding="UTF-8") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue

        if not isinstance(data, dict):
            continue

        if data.get("status") not in ACTIVE_RUN_STATUSES:
            continue

        now: str = _now_iso()
        data["status"] = "interrupted"
        data["error"] = INTERRUPTED_MESSAGE
        data["updated_at"] = now
        data["stopped_at"] = data.get("stopped_at") or now
        _resolve_record_monitor_alerts(data, now, _("服务重启导致策略运行中断"))

        raw_alerts: Any = data.get("alerts")
        alerts: list[Any] = list(raw_alerts) if isinstance(raw_alerts, list) else []
        alerts.append({
            "time": now,
            "level": "error",
            "message": INTERRUPTED_MESSAGE,
        })
        data["alerts"] = alerts[-MAX_ALERT_COUNT:]

        try:
            _write_json(path, data)
        except OSError:
            continue

        recovered += 1

    return recovered


class StrategyRun:
    """
    A live AlphaStrategy instance running against the paper gateway.
    """

    def __init__(self, service: StrategyRunService, record: dict[str, Any]) -> None:
        """
        Constructor.
        """
        self.service: StrategyRunService = service
        self.runtime: Runtime = service.runtime
        self.lock: threading.RLock = threading.RLock()

        self.run_id: str = str(record.get("run_id", ""))
        self.user_id: str = str(record.get("user_id", ""))
        self.strategy_name: str = str(record.get("strategy_name", ""))
        self.class_name: str = str(record.get("class_name", ""))
        self.interval: str = str(record.get("interval", "1m"))
        self.lab_name: str = str(record.get("lab_name", "default"))
        self.signal_name: str = str(record.get("signal_name", ""))
        self.vt_symbols: list[str] = [
            str(item) for item in record.get("vt_symbols", []) if str(item)
        ]
        self.setting: dict[str, Any] = dict(record.get("setting") or {})
        self.risk: RiskLimits = RiskLimits.from_dict(
            dict(record.get("risk") or {})
        )

        self.status: str = str(record.get("status") or "created")
        self.error: str = str(record.get("error") or "")
        self.created_at: str = str(record.get("created_at") or _now_iso())
        self.updated_at: str = str(record.get("updated_at") or self.created_at)
        self.started_at: str = str(record.get("started_at") or "")
        self.stopped_at: str = str(record.get("stopped_at") or "")

        self.bars_processed: int = int(record.get("bars_processed", 0) or 0)
        self.last_bar_time: str = str(record.get("last_bar_time") or "")
        self.last_tick_at: str = str(record.get("last_tick_at") or "")
        self.runtime_source_hash: str = str(record.get("runtime_source_hash") or "")
        raw_origin: Any = record.get("origin")
        self.origin: dict[str, Any] | None = (
            dict(raw_origin) if isinstance(raw_origin, dict) else None
        )

        raw_active_since: Any = record.get("order_active_since")
        self.order_active_since: dict[str, str] = {}
        if isinstance(raw_active_since, dict):
            for key, value in raw_active_since.items():
                self.order_active_since[str(key)] = str(value)

        raw_monitor_alerts: Any = record.get("monitor_alerts")
        self.monitor_alerts: dict[str, dict[str, Any]] = {}
        if isinstance(raw_monitor_alerts, dict):
            for key, value in raw_monitor_alerts.items():
                if isinstance(value, dict):
                    self.monitor_alerts[str(key)] = dict(value)

        self.datetime: datetime | None = None
        self.bucket: datetime | None = None
        self.current_bars: dict[str, BarData] = {}

        self.latest_prices: dict[str, float] = _float_dict(
            record.get("latest_prices")
        )
        self.net_positions: dict[str, float] = _float_dict(
            record.get("net_positions")
        )
        self.avg_prices: dict[str, float] = _float_dict(
            record.get("avg_prices")
        )
        self.realized_by_symbol: dict[str, float] = _float_dict(
            record.get("realized_by_symbol")
        )
        self.realized_pnl: float = float(record.get("realized_pnl", 0) or 0)
        self.total_fees: float = float(record.get("total_fees", 0) or 0)
        self.realized_by_date: dict[str, float] = _float_dict(
            record.get("realized_by_date")
        )
        self.fees_by_date: dict[str, float] = _float_dict(
            record.get("fees_by_date")
        )
        self.current_date: str = str(record.get("current_date") or "")

        self.logs: list[dict[str, Any]] = _dict_list(record.get("logs"))
        self.alerts: list[dict[str, Any]] = _dict_list(record.get("alerts"))
        self.risk_rejections: list[dict[str, Any]] = _dict_list(
            record.get("risk_rejections")
        )

        self.orders: dict[str, dict[str, Any]] = {}
        raw_orders: Any = record.get("orders")
        if isinstance(raw_orders, dict):
            for key, value in raw_orders.items():
                if isinstance(value, dict):
                    self.orders[str(key)] = dict(value)

        self.trades: list[dict[str, Any]] = _dict_list(record.get("trades"))
        self.own_orderids: set[str] = {
            str(item) for item in (record.get("own_orderids") or [])
        }
        self.active_orderids: set[str] = {
            str(item) for item in (record.get("active_orderids") or [])
        }
        self.order_timestamps: deque[float] = deque()
        self.signal_index: dict[datetime, pl.DataFrame] = {}
        self.strategy: AlphaStrategy | None = None
        self.deleted: bool = False

    # ------------------------------------------------------------------
    # Persistence and snapshots
    # ------------------------------------------------------------------

    def to_record_locked(self) -> dict[str, Any]:
        """
        Build the persisted json representation of the run.
        """
        return {
            "run_id": self.run_id,
            "user_id": self.user_id,
            "strategy_name": self.strategy_name,
            "class_name": self.class_name,
            "interval": self.interval,
            "lab_name": self.lab_name,
            "signal_name": self.signal_name,
            "vt_symbols": list(self.vt_symbols),
            "setting": dict(self.setting),
            "risk": self.risk.to_dict(),
            "origin": copy.deepcopy(self.origin) if self.origin else None,
            "runtime_source_hash": self.runtime_source_hash,
            "last_tick_at": self.last_tick_at,
            "order_active_since": dict(self.order_active_since),
            "monitor_alerts": {
                key: dict(value) for key, value in self.monitor_alerts.items()
            },
            "status": self.status,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "stopped_at": self.stopped_at,
            "bars_processed": self.bars_processed,
            "last_bar_time": self.last_bar_time,
            "latest_prices": dict(self.latest_prices),
            "net_positions": dict(self.net_positions),
            "avg_prices": dict(self.avg_prices),
            "realized_by_symbol": dict(self.realized_by_symbol),
            "realized_pnl": self.realized_pnl,
            "total_fees": self.total_fees,
            "realized_by_date": dict(self.realized_by_date),
            "fees_by_date": dict(self.fees_by_date),
            "current_date": self.current_date,
            "logs": list(self.logs[-MAX_LOG_COUNT:]),
            "alerts": list(self.alerts[-MAX_ALERT_COUNT:]),
            "risk_rejections": list(self.risk_rejections[-MAX_REJECTION_COUNT:]),
            "orders": {key: dict(value) for key, value in self.orders.items()},
            "trades": list(self.trades[-MAX_TRADE_COUNT:]),
            "own_orderids": sorted(self.own_orderids),
            "active_orderids": sorted(self.active_orderids),
        }

    def persist_locked(self) -> None:
        """
        Persist the run to disk.
        """
        if self.deleted:
            return

        path: Path = get_user_strategy_run_path(self.user_id).joinpath(
            f"{self.run_id}.json"
        )
        _write_json(path, self.to_record_locked())

    def broadcast_locked(self) -> None:
        """
        Push the detailed snapshot to the websocket subscribers of the owner.
        """
        if self.deleted:
            return

        snapshot: dict[str, Any] = self.snapshot_locked(detail=True)
        self.service.broadcast_run(self.user_id, snapshot)

    def snapshot_locked(self, detail: bool = True) -> dict[str, Any]:
        """
        Build the json friendly snapshot of the run.
        """
        positions: list[dict[str, Any]]
        unrealized: float
        positions, unrealized = self._valuation_locked()

        active_count: int = sum(
            1
            for vt_orderid in self.active_orderids
            if self.orders.get(vt_orderid, {}).get("status") in ACTIVE_ORDER_STATUS_VALUES
        )

        current_source_hash: str = self._current_source_hash_locked()
        baseline_hash: str = self._source_baseline_hash_locked()
        source_drift: bool = bool(
            baseline_hash
            and current_source_hash
            and current_source_hash != baseline_hash
        )
        active_alerts: list[dict[str, Any]] = [
            dict(item, run_id=self.run_id)
            for item in self.monitor_alerts.values()
            if item.get("status") == "active"
        ]

        snapshot: dict[str, Any] = {
            "run_id": self.run_id,
            "user_id": self.user_id,
            "strategy_name": self.strategy_name,
            "class_name": self.class_name,
            "interval": self.interval,
            "lab_name": self.lab_name,
            "signal_name": self.signal_name,
            "vt_symbols": list(self.vt_symbols),
            "setting": dict(self.setting),
            "risk": self.risk.to_dict(),
            "origin": copy.deepcopy(self.origin) if self.origin else None,
            "current_source_hash": current_source_hash,
            "source_drift": source_drift,
            "runtime_source_hash": self.runtime_source_hash,
            "last_tick_at": self.last_tick_at,
            "status": self.status,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "stopped_at": self.stopped_at,
            "bars_processed": self.bars_processed,
            "last_bar_time": self.last_bar_time,
            "gateway_name": PAPER_GATEWAY_NAME,
            "paper_connected": self._paper_connected_locked(),
            "positions": positions,
            "realized_pnl": round(self.realized_pnl, 4),
            "unrealized_pnl": round(unrealized, 4),
            "fees": round(self.total_fees, 4),
            "total_pnl": round(
                self.realized_pnl - self.total_fees + unrealized, 4
            ),
            "daily_pnl": round(self._daily_pnl_locked(), 4),
            "order_count": len(self.own_orderids),
            "trade_count": len(self.trades),
            "active_order_count": active_count,
            "alert_count": len(self.alerts),
            "active_alert_count": len(active_alerts),
            "risk_rejection_count": len(self.risk_rejections),
        }

        if detail:
            snapshot["logs"] = list(self.logs[-200:])
            snapshot["alerts"] = list(self.alerts[-100:])
            snapshot["active_alerts"] = active_alerts
            snapshot["monitor_alerts"] = {
                key: dict(value, run_id=self.run_id)
                for key, value in self.monitor_alerts.items()
            }
            snapshot["risk_rejections"] = list(self.risk_rejections[-100:])
            snapshot["orders"] = list(self.orders.values())[-100:]
            snapshot["trades"] = list(self.trades[-100:])

        return snapshot

    def _source_baseline_hash_locked(self) -> str:
        """
        Return the baseline source hash used for drift detection.
        """
        if self.origin:
            baseline: str = str(self.origin.get("source_hash") or "")
            if baseline:
                return baseline

        return self.runtime_source_hash

    def _current_source_hash_locked(self) -> str:
        """
        Compute the current hash of the strategy source file.
        """
        if not self.strategy_name:
            return ""

        try:
            engine = self.runtime.get_strategy_engine(self.user_id)
            source: str = engine.read_source(self.strategy_name)
        except Exception:
            return ""

        return _hash_source(source)

    def _append_alert_history_locked(
        self,
        alert: dict[str, Any],
        message: str,
        status: str | None = None
    ) -> None:
        """
        Append a monitor alert event to the alert history.
        """
        self.alerts.append({
            "time": _now_iso(),
            "level": str(alert.get("severity") or "warning"),
            "message": str(message),
            "alert_id": str(alert.get("id") or ""),
            "kind": str(alert.get("kind") or ""),
            "severity": str(alert.get("severity") or "warning"),
            "status": str(status or alert.get("status") or "active"),
            "acknowledged": bool(alert.get("acknowledged", False)),
        })

        if len(self.alerts) > MAX_ALERT_COUNT:
            self.alerts = self.alerts[-MAX_ALERT_COUNT:]

    def open_monitor_alert_locked(
        self,
        kind: str,
        key: str,
        message: str,
        evidence: dict[str, Any] | None = None,
        severity: str = "warning"
    ) -> dict[str, Any] | None:
        """
        Open a monitor alert unless the same condition is already active.
        """
        existing: dict[str, Any] | None = self.monitor_alerts.get(key)
        if existing is not None and existing.get("status") == "active":
            return None

        alert: dict[str, Any] = {
            "id": f"al_{uuid.uuid4().hex[:10]}",
            "kind": kind,
            "key": key,
            "severity": severity,
            "status": "active",
            "message": str(message),
            "evidence": dict(evidence or {}),
            "created_at": _now_iso(),
            "resolved_at": "",
            "resolved_reason": "",
            "acknowledged": False,
            "ack_by": "",
            "ack_at": "",
        }
        self.monitor_alerts[key] = alert
        self._append_alert_history_locked(alert, alert["message"])
        self.service.broadcast_alert(self.user_id, alert, self.run_id)
        return alert

    def resolve_monitor_alert_locked(
        self,
        key: str,
        reason: str = ""
    ) -> dict[str, Any] | None:
        """
        Resolve an active monitor alert.
        """
        alert: dict[str, Any] | None = self.monitor_alerts.get(key)
        if alert is None or alert.get("status") != "active":
            return None

        alert["status"] = "resolved"
        alert["resolved_at"] = _now_iso()
        alert["resolved_reason"] = str(reason)
        message: str = _("告警解除：{}").format(alert.get("message", ""))
        if reason:
            message = _("{}（{}）").format(message, reason)
        self._append_alert_history_locked(alert, message, "resolved")
        self.service.broadcast_alert(self.user_id, alert, self.run_id)
        return alert

    def resolve_all_monitor_alerts_locked(self, reason: str) -> int:
        """
        Resolve every active monitor alert of this run.
        """
        count: int = 0

        for key in sorted(list(self.monitor_alerts.keys())):
            if self.resolve_monitor_alert_locked(key, reason) is not None:
                count += 1

        return count

    def ack_monitor_alert_locked(
        self,
        alert_id: str,
        user_id: str
    ) -> dict[str, Any]:
        """
        Acknowledge an active monitor alert.
        """
        for alert in self.monitor_alerts.values():
            if str(alert.get("id") or "") != alert_id:
                continue

            if alert.get("status") != "active":
                raise ValueError(_("告警已解除，无法确认"))

            if not alert.get("acknowledged"):
                alert["acknowledged"] = True
                alert["ack_by"] = user_id
                alert["ack_at"] = _now_iso()
                self._append_alert_history_locked(alert, _("告警已确认"), "active")
                self.service.broadcast_alert(self.user_id, alert, self.run_id)

            return dict(alert, run_id=self.run_id)

        raise LookupError(_("找不到该告警"))

    def _paper_net_positions_locked(self) -> dict[str, float]:
        """
        Return the net paper positions keyed by vt_symbol.
        """
        gateway: PaperGateway | None = self._paper_gateway_locked()
        result: dict[str, float] = {}

        if gateway is None:
            return result

        for item in gateway.get_state().get("positions", []):
            vt_symbol: str = str(item.get("vt_symbol", ""))
            direction: str = str(item.get("direction", ""))
            volume: float = float(item.get("volume", 0) or 0)
            if not vt_symbol or volume <= 1e-9:
                continue

            signed: float = volume if direction == Direction.LONG.value else -volume
            result[vt_symbol] = result.get(vt_symbol, 0.0) + signed

        return result

    def _restart_residuals_locked(self) -> list[dict[str, Any]]:
        """
        Return the residual strategy and paper positions before a restart.
        """
        symbols: list[str] = list(self.vt_symbols)
        for vt_symbol, volume in self.net_positions.items():
            if abs(volume) > 1e-9 and vt_symbol not in symbols:
                symbols.append(vt_symbol)

        paper_net: dict[str, float] = self._paper_net_positions_locked()
        rows: list[dict[str, Any]] = []

        for vt_symbol in symbols:
            strategy_volume: float = round(self.net_positions.get(vt_symbol, 0.0), 4)
            paper_volume: float = round(paper_net.get(vt_symbol, 0.0), 4)

            if abs(strategy_volume) > 1e-9 or abs(paper_volume) > 1e-9:
                rows.append({
                    "vt_symbol": vt_symbol,
                    "strategy_volume": strategy_volume,
                    "paper_volume": paper_volume,
                })

        return rows

    def _restart_needs_confirm_locked(self) -> list[dict[str, Any]]:
        """
        Check whether starting the run wipes residual positions.
        """
        previously_started: bool = bool(self.started_at) or self.status in (
            "stopped",
            "risk_stopped",
            "error",
            "interrupted",
        )

        if not previously_started:
            return []

        return self._restart_residuals_locked()

    def _flatten_reference_locked(self) -> str:
        """
        Return the order reference used by flatten orders of this run.
        """
        return f"strategy_flatten:{self.run_id}"

    def _set_order_active_locked(self, vt_orderid: str, active: bool) -> None:
        """
        Track how long an order stays active and resolve its alert when done.
        """
        if active:
            if vt_orderid not in self.order_active_since:
                self.order_active_since[vt_orderid] = _now_iso()
            return

        self.order_active_since.pop(vt_orderid, None)
        self.resolve_monitor_alert_locked(
            f"stale_order:{vt_orderid}",
            _("委托已结束")
        )

    def reconciliation_locked(self) -> dict[str, Any]:
        """
        Compare the strategy ledger with the paper account ledger.
        """
        positions: list[dict[str, Any]]
        unrealized: float
        positions, unrealized = self._valuation_locked()

        gateway: PaperGateway | None = self._paper_gateway_locked()
        paper_state: dict[str, Any] | None = None
        paper_net: dict[str, float] = {}
        anomalies: list[str] = []

        if gateway is not None:
            paper_state = gateway.get_state()

            for item in paper_state.get("positions", []):
                vt_symbol: str = str(item.get("vt_symbol", ""))
                direction: str = str(item.get("direction", ""))
                volume: float = float(item.get("volume", 0) or 0)
                signed: float = volume if direction == Direction.LONG.value else -volume
                paper_net[vt_symbol] = paper_net.get(vt_symbol, 0.0) + signed

            for message in gateway.check_consistency():
                anomalies.append(_("模拟盘账本异常：{}").format(message))
        else:
            anomalies.append(_("模拟盘未注册"))

        symbols: set[str] = set(self.vt_symbols)
        symbols.update(
            key for key, value in self.net_positions.items() if abs(value) > 1e-9
        )
        symbols.update(
            key for key, value in paper_net.items() if abs(value) > 1e-9
        )

        matches: list[dict[str, Any]] = []

        for vt_symbol in sorted(symbols):
            strategy_volume: float = self.net_positions.get(vt_symbol, 0.0)
            paper_volume: float = paper_net.get(vt_symbol, 0.0)
            diff: float = strategy_volume - paper_volume

            matches.append({
                "vt_symbol": vt_symbol,
                "strategy_volume": strategy_volume,
                "paper_volume": paper_volume,
                "diff": round(diff, 4),
            })

            if gateway is not None and abs(diff) > 1e-6:
                anomalies.append(
                    _("策略{}持仓{}与模拟盘账户持仓{}不一致").format(
                        vt_symbol, strategy_volume, paper_volume
                    )
                )

        return {
            "run_id": self.run_id,
            "generated_at": _now_iso(),
            "paper_connected": self._paper_connected_locked(),
            "consistent": len(anomalies) == 0,
            "anomalies": anomalies,
            "matches": matches,
            "strategy": {
                "positions": positions,
                "realized_pnl": round(self.realized_pnl, 4),
                "unrealized_pnl": round(unrealized, 4),
                "fees": round(self.total_fees, 4),
                "total_pnl": round(
                    self.realized_pnl - self.total_fees + unrealized, 4
                ),
                "order_count": len(self.own_orderids),
                "trade_count": len(self.trades),
            },
            "paper": paper_state,
        }

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start_locked(self, confirm_restart: bool = False) -> dict[str, Any]:
        """
        Start or restart the strategy run from a fresh trading state.
        """
        if self.status in ACTIVE_RUN_STATUSES:
            raise ValueError(_("策略正在运行或暂停中，请先停止策略"))

        gateway: PaperGateway | None = self._paper_gateway_locked()
        if gateway is None:
            raise ValueError(_("模拟盘未注册，无法启动策略"))
        if not gateway.connected:
            raise ValueError(_("模拟盘尚未连接，请先在交易页连接模拟盘"))
        if self.runtime.trading_halted:
            raise ValueError(_("已触发紧急停止，无法启动策略"))

        residuals: list[dict[str, Any]] = self._restart_needs_confirm_locked()
        if residuals and not confirm_restart:
            detail: str = "；".join(
                _("{} 策略持仓{} 模拟盘持仓{}").format(
                    row["vt_symbol"],
                    row["strategy_volume"],
                    row["paper_volume"]
                )
                for row in residuals
            )
            raise ValueError(
                _("实例存在残留持仓，重启将清空策略级状态，请确认后重试：{}").format(
                    detail
                )
            )

        confirmed_restart: bool = bool(residuals and confirm_restart)

        engine = self.runtime.get_strategy_engine(self.user_id)
        source: str = engine.read_source(self.strategy_name)
        assert_safe(source, f"{self.strategy_name}.py")
        strategy_class: type[AlphaStrategy] = engine.load_strategy_class(
            self.strategy_name
        )
        engine.validate_setting(self.strategy_name, self.setting)

        signal_index: dict[datetime, pl.DataFrame] = {}
        if self.signal_name:
            signal_index = load_signal_index(
                self.user_id,
                self.lab_name,
                self.signal_name,
                self.interval,
            )

        source_hash: str = _hash_source(source)
        self._reset_runtime_state_locked()
        now: str = _now_iso()
        self.status = "running"
        self.error = ""
        self.started_at = now
        self.stopped_at = ""
        self.updated_at = now
        self.signal_index = signal_index
        self.runtime_source_hash = source_hash
        self._add_log_locked(_("策略启动"))
        self._add_alert_locked("info", _("策略已启动，使用模拟盘PAPER"))

        if confirmed_restart:
            self._add_log_locked(_("已确认重启（存在残留持仓）"))

        try:
            strategy: AlphaStrategy = strategy_class(
                self,  # type: ignore[arg-type]
                self.strategy_name,
                list(self.vt_symbols),
                dict(self.setting),
            )
            self.strategy = strategy
            strategy.on_init()
        except Exception as e:
            self._fail_locked(_("策略初始化异常：{}").format(e))
            return self.snapshot_locked(detail=True)

        baseline_hash: str = self._source_baseline_hash_locked()
        if baseline_hash and source_hash and baseline_hash != source_hash:
            self.open_monitor_alert_locked(
                "source_drift",
                "source_drift",
                _("策略源码与基准回测不一致"),
                {
                    "current_hash": source_hash,
                    "baseline_hash": baseline_hash,
                },
            )

        self.persist_locked()
        self.broadcast_locked()
        return self.snapshot_locked(detail=True)

    def pause_locked(self, reason: str = "", level: str = "info") -> dict[str, Any]:
        """
        Pause a running strategy and cancel its active orders.
        """
        if self.status != "running":
            raise ValueError(_("只有运行中的策略可以暂停"))

        now: str = _now_iso()
        self.status = "paused"
        self.updated_at = now
        self.bucket = None
        self.current_bars = {}
        self._cancel_active_orders_locked()

        message: str = reason or _("策略已暂停")
        self._add_log_locked(message)
        self._add_alert_locked(level, message)
        self.resolve_monitor_alert_locked("stale_feed", _("策略已暂停"))
        self.persist_locked()
        self.broadcast_locked()
        return self.snapshot_locked(detail=True)

    def resume_locked(self) -> dict[str, Any]:
        """
        Resume a paused strategy run.
        """
        if self.status != "paused":
            raise ValueError(_("只有暂停中的策略可以恢复"))

        gateway: PaperGateway | None = self._paper_gateway_locked()
        if gateway is None or not gateway.connected:
            raise ValueError(_("模拟盘尚未连接，请先连接模拟盘"))
        if self.runtime.trading_halted:
            raise ValueError(_("已触发紧急停止，无法恢复策略"))

        now: str = _now_iso()
        self.status = "running"
        self.updated_at = now
        self.bucket = None
        self.current_bars = {}
        self._add_log_locked(_("策略恢复运行"))
        self._add_alert_locked("info", _("策略已恢复运行"))
        self.persist_locked()
        self.broadcast_locked()
        return self.snapshot_locked(detail=True)

    def stop_locked(self) -> dict[str, Any]:
        """
        Stop the strategy run and cancel its active orders.
        """
        if self.status not in ACTIVE_RUN_STATUSES:
            raise ValueError(_("策略当前不在运行或暂停状态"))

        now: str = _now_iso()
        # Mark the run as non active before cancelling, so no new order
        # can be submitted while the cancellation is being processed
        self.status = "stopped"
        self.error = ""
        self.stopped_at = now
        self.updated_at = now
        self.bucket = None
        self.current_bars = {}
        self._cancel_active_orders_locked()
        self.strategy = None
        self.resolve_all_monitor_alerts_locked(_("策略已停止"))

        self._add_log_locked(_("策略已停止"))
        self._add_alert_locked("info", _("策略已停止"))
        self.persist_locked()
        self.broadcast_locked()
        return self.snapshot_locked(detail=True)

    def interrupt_on_close_locked(self) -> None:
        """
        Mark an active run as interrupted when the runtime shuts down.
        """
        if self.status not in ACTIVE_RUN_STATUSES:
            return

        now: str = _now_iso()
        self.status = "interrupted"
        self.error = INTERRUPTED_MESSAGE
        self.stopped_at = now
        self.updated_at = now
        self.bucket = None
        self.current_bars = {}
        self._cancel_active_orders_locked()
        self.strategy = None
        self.resolve_all_monitor_alerts_locked(_("策略运行中断"))
        self._add_log_locked(INTERRUPTED_MESSAGE)
        self._add_alert_locked("error", INTERRUPTED_MESSAGE)
        self.persist_locked()

    def _reset_runtime_state_locked(self) -> None:
        """
        Clear the trading state before a new start.
        """
        self.strategy = None
        self.signal_index = {}
        self.datetime = None
        self.bucket = None
        self.current_bars = {}
        self.bars_processed = 0
        self.last_bar_time = ""
        self.latest_prices = {}
        self.net_positions = {}
        self.avg_prices = {}
        self.realized_by_symbol = {}
        self.realized_pnl = 0.0
        self.total_fees = 0.0
        self.realized_by_date = {}
        self.fees_by_date = {}
        self.current_date = ""
        self.last_tick_at = ""
        self.runtime_source_hash = ""
        self.order_active_since = {}
        self.monitor_alerts = {}
        self.logs = []
        self.alerts = []
        self.risk_rejections = []
        self.orders = {}
        self.trades = []
        self.own_orderids = set()
        self.active_orderids = set()
        self.order_timestamps.clear()

    def _fail_locked(self, message: str) -> None:
        """
        Stop the run after an unhandled strategy callback exception.
        """
        now: str = _now_iso()
        self.status = "error"
        self.error = message
        self.stopped_at = now
        self.updated_at = now
        self.bucket = None
        self.current_bars = {}
        self._cancel_active_orders_locked()
        self.strategy = None
        self.resolve_all_monitor_alerts_locked(_("策略异常停止"))
        self._add_log_locked(_("策略异常：{}").format(message))
        self._add_alert_locked("error", _("策略异常停止：{}").format(message))
        self.persist_locked()
        self.broadcast_locked()

    # ------------------------------------------------------------------
    # Event handling
    # ------------------------------------------------------------------

    def owns_order(self, order: OrderData) -> bool:
        """
        Check whether an order belongs to this run.
        """
        with self.lock:
            return order.vt_orderid in self.own_orderids

    def handle_tick(self, tick: TickData) -> None:
        """
        Aggregate a paper tick into the current period bar.
        """
        with self.lock:
            if self.deleted:
                return
            if self.status not in ACTIVE_RUN_STATUSES:
                return
            if tick.gateway_name != PAPER_GATEWAY_NAME:
                return

            vt_symbol: str = tick.vt_symbol
            if vt_symbol not in self.vt_symbols:
                return

            price: float = float(tick.last_price)
            if price <= 0:
                return

            dt: datetime = _naive_datetime(tick.datetime)
            self.current_date = dt.date().isoformat()
            self.latest_prices[vt_symbol] = price
            self.last_tick_at = _now_iso()

            if self.resolve_monitor_alert_locked("stale_feed", _("收到新行情")) is not None:
                self.updated_at = _now_iso()
                self.persist_locked()
                self.broadcast_locked()

            if self.status == "paused":
                return

            if self._check_daily_loss_locked():
                return

            bucket: datetime = _bucket_start(dt, INTERVAL_MINUTES[self.interval])

            if self.bucket is None:
                self.bucket = bucket
                self.datetime = bucket
                self.current_bars = {vt_symbol: self._make_bar(tick, bucket)}
                return

            if bucket == self.bucket:
                self._update_bar_locked(tick, bucket)
                return

            if bucket < self.bucket:
                return

            previous_bucket: datetime = self.bucket
            bars_to_deliver: dict[str, BarData] = {
                key: copy.copy(bar) for key, bar in self.current_bars.items()
            }
            for bar in bars_to_deliver.values():
                bar.datetime = previous_bucket

            self.bucket = bucket
            self.datetime = previous_bucket
            self.current_bars = {vt_symbol: self._make_bar(tick, bucket)}
            self.bars_processed += 1
            self.last_bar_time = previous_bucket.isoformat(timespec="seconds")
            self.updated_at = _now_iso()

            strategy: AlphaStrategy | None = self.strategy
            if strategy is not None:
                try:
                    strategy.on_bars(bars_to_deliver)
                except Exception as e:
                    self._fail_locked(_("策略on_bars异常：{}").format(e))
                    return

            self.datetime = bucket
            self.updated_at = _now_iso()
            self.persist_locked()
            self.broadcast_locked()

    def handle_order(self, order: OrderData) -> None:
        """
        Track an order event of this run.
        """
        with self.lock:
            if self.deleted:
                return
            if order.gateway_name != PAPER_GATEWAY_NAME:
                return
            if order.vt_orderid not in self.own_orderids:
                if order.reference != self._flatten_reference_locked():
                    return
                self.own_orderids.add(order.vt_orderid)

            self.orders[order.vt_orderid] = to_payload(order)

            if order.is_active():
                self.active_orderids.add(order.vt_orderid)
                self._set_order_active_locked(order.vt_orderid, True)
            else:
                self.active_orderids.discard(order.vt_orderid)
                self._set_order_active_locked(order.vt_orderid, False)

            strategy: AlphaStrategy | None = self.strategy
            if strategy is not None and self.status in ACTIVE_RUN_STATUSES:
                try:
                    strategy.update_order(copy.copy(order))
                except Exception as e:
                    self._fail_locked(_("策略委托回调异常：{}").format(e))
                    return

            self.updated_at = _now_iso()
            self.persist_locked()
            self.broadcast_locked()

    def handle_trade(self, trade: TradeData) -> None:
        """
        Attribute a trade to the strategy ledger.
        """
        with self.lock:
            if self.deleted:
                return
            if trade.gateway_name != PAPER_GATEWAY_NAME:
                return
            if trade.vt_orderid not in self.own_orderids:
                gateway: PaperGateway | None = self._paper_gateway_locked()
                gateway_order: OrderData | None = (
                    gateway.orders.get(trade.vt_orderid)
                    if gateway is not None
                    else None
                )
                if (
                    gateway_order is None
                    or gateway_order.reference != self._flatten_reference_locked()
                ):
                    return
                self.own_orderids.add(trade.vt_orderid)

            payload: dict[str, Any] = to_payload(trade)
            trade_id: str = str(payload.get("vt_tradeid", ""))

            if any(
                str(item.get("vt_tradeid", "")) == trade_id
                for item in self.trades
            ):
                return

            self._apply_trade_locked(trade, payload)

            strategy: AlphaStrategy | None = self.strategy
            if strategy is not None and self.status in ACTIVE_RUN_STATUSES:
                try:
                    strategy.update_trade(copy.copy(trade))
                except Exception as e:
                    self._fail_locked(_("策略成交回调异常：{}").format(e))
                    return

            if self.status == "running":
                if self._check_daily_loss_locked():
                    return

            self.updated_at = _now_iso()
            self.persist_locked()
            self.broadcast_locked()

    def _apply_trade_locked(self, trade: TradeData, payload: dict[str, Any]) -> None:
        """
        Update the strategy level position, pnl and fee ledger.
        """
        vt_symbol: str = trade.vt_symbol
        price: float = float(trade.price)
        volume: float = float(trade.volume)

        if price <= 0 or volume <= 0:
            return

        signed: float = volume if trade.direction == Direction.LONG else -volume
        previous: float = self.net_positions.get(vt_symbol, 0.0)
        average: float = self.avg_prices.get(vt_symbol, 0.0)
        size: float = self._contract_size_locked(vt_symbol)
        current: float = previous + signed
        day: str = self._current_day_locked(trade.datetime)

        if previous != 0 and (previous > 0) != (signed > 0):
            closing: float = min(abs(previous), abs(signed))
            pnl: float = (
                (price - average) * closing * size
                if previous > 0
                else (average - price) * closing * size
            )
            self.realized_pnl += pnl
            self.realized_by_symbol[vt_symbol] = (
                self.realized_by_symbol.get(vt_symbol, 0.0) + pnl
            )
            self.realized_by_date[day] = self.realized_by_date.get(day, 0.0) + pnl

            if abs(current) < 1e-9:
                current = 0.0
                average = 0.0
            elif (current > 0) != (previous > 0):
                average = price
        else:
            if abs(current) > 1e-9:
                average = (
                    average * abs(previous) + price * abs(signed)
                ) / abs(current)
            else:
                current = 0.0
                average = 0.0

        self.net_positions[vt_symbol] = current
        self.avg_prices[vt_symbol] = average

        fee: float = price * volume * size * self._fee_rate_locked(
            vt_symbol, trade.direction
        )
        self.total_fees += fee
        self.fees_by_date[day] = self.fees_by_date.get(day, 0.0) + fee

        self.trades.append(payload)
        if len(self.trades) > MAX_TRADE_COUNT:
            self.trades = self.trades[-MAX_TRADE_COUNT:]

    def _valuation_locked(self) -> tuple[list[dict[str, Any]], float]:
        """
        Return the strategy positions and their unrealized pnl.
        """
        positions: list[dict[str, Any]] = []
        unrealized: float = 0.0

        symbols: set[str] = set(self.net_positions)
        symbols.update(self.avg_prices)

        for vt_symbol in sorted(symbols):
            quantity: float = self.net_positions.get(vt_symbol, 0.0)
            average: float = self.avg_prices.get(vt_symbol, 0.0)

            if abs(quantity) < 1e-9 and abs(average) < 1e-9:
                continue

            last_price: float = self.latest_prices.get(vt_symbol, average)
            size: float = self._contract_size_locked(vt_symbol)
            pnl: float = (
                (last_price - average) * quantity * size
                if abs(quantity) > 1e-9
                else 0.0
            )
            unrealized += pnl

            positions.append({
                "vt_symbol": vt_symbol,
                "volume": round(quantity, 4),
                "direction": (
                    Direction.LONG.value
                    if quantity > 0
                    else Direction.SHORT.value
                    if quantity < 0
                    else ""
                ),
                "avg_price": round(average, 4),
                "last_price": round(last_price, 4),
                "unrealized_pnl": round(pnl, 4),
                "realized_pnl": round(
                    self.realized_by_symbol.get(vt_symbol, 0.0), 4
                ),
            })

        return positions, unrealized

    def _daily_pnl_locked(self) -> float:
        """
        Return the daily realized pnl minus fees plus unrealized pnl.
        """
        day: str = self._current_day_locked()
        _, unrealized = self._valuation_locked()
        realized: float = self.realized_by_date.get(day, 0.0)
        fees: float = self.fees_by_date.get(day, 0.0)
        return realized - fees + unrealized

    def _current_day_locked(self, trade_time: datetime | None = None) -> str:
        """
        Return the current run day used by the daily loss check.
        """
        if self.current_date:
            return self.current_date

        if trade_time is not None:
            return _naive_datetime(trade_time).date().isoformat()

        return datetime.now().date().isoformat()

    def _paper_gateway_locked(self) -> PaperGateway | None:
        """
        Return the paper gateway of the runtime.
        """
        gateway = self.runtime.main_engine.gateways.get(PAPER_GATEWAY_NAME)

        if isinstance(gateway, PaperGateway):
            return gateway

        return None

    def _paper_connected_locked(self) -> bool:
        """
        Return whether the paper gateway is connected.
        """
        gateway: PaperGateway | None = self._paper_gateway_locked()
        return bool(gateway is not None and gateway.connected)

    def _contract_size_locked(self, vt_symbol: str) -> float:
        """
        Return the contract size of a symbol.
        """
        gateway: PaperGateway | None = self._paper_gateway_locked()
        if gateway is not None:
            rule: dict[str, Any] = gateway.get_effective_rule(vt_symbol)
            return float(rule["size"])

        try:
            _, exchange = extract_vt_symbol(vt_symbol)
        except ValueError:
            return 1.0

        if exchange in (Exchange.SSE, Exchange.SZSE, Exchange.BSE):
            return 1.0

        return 10.0

    def _fee_rate_locked(
        self,
        vt_symbol: str,
        direction: Direction | None
    ) -> float:
        """
        Return the per side fee rate of the paper gateway.
        """
        gateway: PaperGateway | None = self._paper_gateway_locked()
        if gateway is None:
            return 0.0

        rule: dict[str, Any] = gateway.get_effective_rule(vt_symbol)
        if direction == Direction.LONG:
            return float(rule["long_rate"])
        return float(rule["short_rate"])

    # ------------------------------------------------------------------
    # AlphaStrategy engine interface
    # ------------------------------------------------------------------

    def get_signal(self) -> pl.DataFrame:
        """
        Return the signal dataframe of the current bar.
        """
        with self.lock:
            if self.datetime is None:
                self._add_log_locked(_("尚未开始运行，无法加载模型预测值"))
                return pl.DataFrame()

            dt: datetime = _naive_datetime(self.datetime)
            signal: pl.DataFrame | None = self.signal_index.get(dt)

            if signal is None or signal.is_empty():
                self._add_log_locked(
                    _("找不到{}对应的信号模型预测值").format(dt)
                )
                return pl.DataFrame()

            return signal

    def write_log(self, msg: str, strategy: AlphaStrategy | None = None) -> None:
        """
        Append a strategy log entry.
        """
        with self.lock:
            if self.deleted:
                return

            self._add_log_locked(msg)
            self.updated_at = _now_iso()
            self.persist_locked()
            self.broadcast_locked()

    def get_cash_available(self) -> float:
        """
        Return the available cash of the paper account.
        """
        with self.lock:
            gateway: PaperGateway | None = self._paper_gateway_locked()
            if gateway is None:
                return 0.0

            available: float = float(gateway.get_state().get("available", 0.0))
            return max(0.0, available)

    def get_holding_value(self) -> float:
        """
        Return the market value of the strategy positions.
        """
        with self.lock:
            total: float = 0.0

            for vt_symbol, quantity in self.net_positions.items():
                if abs(quantity) < 1e-9:
                    continue

                price: float = self.latest_prices.get(
                    vt_symbol, self.avg_prices.get(vt_symbol, 0.0)
                )
                size: float = self._contract_size_locked(vt_symbol)
                total += quantity * price * size

            return total

    def send_order(
        self,
        strategy: AlphaStrategy,
        vt_symbol: str,
        direction: Direction,
        offset: Any,
        price: float,
        volume: float
    ) -> list[str]:
        """
        Submit a paper order after checking the risk limits.
        """
        with self.lock:
            return self._send_order_locked(
                strategy, vt_symbol, direction, offset, price, volume
            )

    def _send_order_locked(
        self,
        strategy: AlphaStrategy,
        vt_symbol: str,
        direction: Direction,
        offset: Any,
        price: float,
        volume: float
    ) -> list[str]:
        """
        Risk checked order submission.
        """
        if strategy is not self.strategy or self.status != "running":
            return []

        context: dict[str, Any] = {
            "vt_symbol": vt_symbol,
            "direction": direction.value,
            "volume": volume,
            "price": price,
        }

        if vt_symbol not in self.vt_symbols:
            return self._reject_locked(
                "symbol",
                _("合约{}不在运行配置中").format(vt_symbol),
                context,
            )

        if self.runtime.trading_halted:
            return self._reject_locked(
                "emergency_halt",
                _("已触发紧急停止，禁止策略下单"),
                context,
            )

        gateway: PaperGateway | None = self._paper_gateway_locked()
        if gateway is None or not gateway.connected:
            return self._reject_locked(
                "gateway",
                _("模拟盘尚未连接，拒绝策略下单"),
                context,
            )

        try:
            symbol, exchange = extract_vt_symbol(vt_symbol)
        except ValueError as e:
            return self._reject_locked(
                "symbol",
                _("合约代码无效：{}").format(e),
                context,
            )

        if volume <= 0:
            return self._reject_locked(
                "volume",
                _("委托数量必须大于0"),
                context,
            )

        if self.risk.max_order_volume > 0 and volume > self.risk.max_order_volume + 1e-9:
            return self._reject_locked(
                "max_order_volume",
                _("单笔数量{}超过限额{}").format(volume, self.risk.max_order_volume),
                context,
            )

        if self.risk.max_position > 0:
            current: float = (
                self.net_positions.get(vt_symbol, 0.0)
                + self._signed_active_volume_locked(vt_symbol)
            )
            signed: float = volume if direction == Direction.LONG else -volume

            if abs(current + signed) > self.risk.max_position + 1e-9:
                return self._reject_locked(
                    "max_position",
                    _("持仓将达到{}，超过限额{}").format(
                        current + signed, self.risk.max_position
                    ),
                    context,
                )

        if self._daily_loss_breached_locked():
            self._trigger_risk_stop_locked(
                _("当日亏损达到限额{}").format(self.risk.max_daily_loss)
            )
            return []

        if self.risk.max_orders_per_minute > 0:
            mono_now: float = time.monotonic()
            while (
                self.order_timestamps
                and mono_now - self.order_timestamps[0] > 60
            ):
                self.order_timestamps.popleft()

            if len(self.order_timestamps) >= self.risk.max_orders_per_minute:
                return self._reject_locked(
                    "max_orders_per_minute",
                    _("每分钟下单次数超过限额{}").format(
                        self.risk.max_orders_per_minute
                    ),
                    context,
                )

        contract = gateway.contracts.get(vt_symbol)
        if contract is not None and contract.pricetick > 0:
            price = round_to(price, contract.pricetick)

        if price <= 0:
            return self._reject_locked(
                "price",
                _("委托价格必须大于0"),
                context,
            )

        request: OrderRequest = OrderRequest(
            symbol=symbol,
            exchange=exchange,
            direction=direction,
            type=OrderType.LIMIT,
            volume=volume,
            price=price,
            offset=offset,
            reference=f"strategy:{self.run_id}",
        )

        try:
            vt_orderid: str = self.runtime.main_engine.send_order(
                request, PAPER_GATEWAY_NAME
            )
        except Exception as e:
            return self._reject_locked(
                "order_error",
                _("委托发送失败：{}").format(e),
                context,
            )

        self.own_orderids.add(vt_orderid)
        self.active_orderids.add(vt_orderid)
        self._set_order_active_locked(vt_orderid, True)
        self.order_timestamps.append(time.monotonic())

        gateway_order: OrderData | None = gateway.orders.get(vt_orderid)
        if gateway_order is not None:
            self.orders[vt_orderid] = to_payload(gateway_order)
            if not gateway_order.is_active():
                self.active_orderids.discard(vt_orderid)
                self._set_order_active_locked(vt_orderid, False)

        self._add_log_locked(
            _("策略委托：{} {} {} {}@{}").format(
                vt_symbol,
                direction.value,
                offset.value if hasattr(offset, "value") else str(offset),
                volume,
                price,
            )
        )
        self.updated_at = _now_iso()
        self.persist_locked()
        self.broadcast_locked()
        return [vt_orderid]

    def cancel_order(self, strategy: AlphaStrategy, vt_orderid: str) -> None:
        """
        Cancel one of the active orders of this run.
        """
        with self.lock:
            if strategy is not self.strategy:
                return
            if self.status not in ACTIVE_RUN_STATUSES:
                return

            self._cancel_order_locked(vt_orderid)
            self.updated_at = _now_iso()
            self.persist_locked()
            self.broadcast_locked()

    def _signed_active_volume_locked(self, vt_symbol: str) -> float:
        """
        Return the signed remaining volume of the active orders.
        """
        total: float = 0.0

        for vt_orderid in self.active_orderids:
            order: dict[str, Any] | None = self.orders.get(vt_orderid)
            if order is None:
                continue
            if str(order.get("vt_symbol", "")) != vt_symbol:
                continue
            if str(order.get("status", "")) not in ACTIVE_ORDER_STATUS_VALUES:
                continue

            remaining: float = float(order.get("volume", 0) or 0) - float(
                order.get("traded", 0) or 0
            )
            if remaining <= 0:
                continue

            direction: str = str(order.get("direction", ""))
            if direction == Direction.LONG.value:
                total += remaining
            elif direction == Direction.SHORT.value:
                total -= remaining

        return total

    def _cancel_order_locked(self, vt_orderid: str) -> None:
        """
        Send a cancel request for an own order.
        """
        if vt_orderid not in self.own_orderids:
            return

        gateway: PaperGateway | None = self._paper_gateway_locked()
        order_payload: dict[str, Any] | None = self.orders.get(vt_orderid)
        symbol: str = ""
        exchange_value: str = ""
        orderid: str = (
            vt_orderid.split(".", 1)[1] if "." in vt_orderid else vt_orderid
        )

        if order_payload is not None:
            symbol = str(order_payload.get("symbol", ""))
            exchange_value = str(order_payload.get("exchange", ""))

        if gateway is not None:
            gateway_order: OrderData | None = gateway.orders.get(vt_orderid)
            if gateway_order is not None:
                symbol = gateway_order.symbol or symbol
                exchange_value = (
                    gateway_order.exchange.value or exchange_value
                )
                orderid = gateway_order.orderid or orderid

        try:
            exchange: Exchange = Exchange(exchange_value)
        except ValueError:
            exchange = Exchange.LOCAL

        request: CancelRequest = CancelRequest(
            orderid=orderid,
            symbol=symbol,
            exchange=exchange,
        )
        self.runtime.main_engine.cancel_order(request, PAPER_GATEWAY_NAME)

    def _cancel_active_orders_locked(self) -> None:
        """
        Cancel every active order of the run and sync the local state.
        """
        for vt_orderid in sorted(self.active_orderids):
            self._cancel_order_locked(vt_orderid)

        gateway: PaperGateway | None = self._paper_gateway_locked()
        for vt_orderid in list(self.active_orderids):
            if gateway is None:
                break

            order: OrderData | None = gateway.orders.get(vt_orderid)
            if order is None:
                continue

            self.orders[vt_orderid] = to_payload(order)
            if not order.is_active():
                self.active_orderids.discard(vt_orderid)
                self._set_order_active_locked(vt_orderid, False)

    # ------------------------------------------------------------------
    # Risk controls
    # ------------------------------------------------------------------

    def _daily_loss_breached_locked(self) -> bool:
        """
        Check whether the daily loss limit has been reached.
        """
        if self.risk.max_daily_loss <= 0:
            return False

        daily_pnl: float = self._daily_pnl_locked()
        return daily_pnl <= -self.risk.max_daily_loss - 1e-9

    def _check_daily_loss_locked(self) -> bool:
        """
        Trigger a risk stop when the daily loss limit is reached.
        """
        if not self._daily_loss_breached_locked():
            return False

        daily_pnl: float = self._daily_pnl_locked()
        self._trigger_risk_stop_locked(
            _("当日亏损{}达到限额{}").format(
                round(daily_pnl, 4), self.risk.max_daily_loss
            )
        )
        return True

    def _trigger_risk_stop_locked(self, message: str) -> None:
        """
        Stop the run after a risk control triggers.
        """
        if self.status != "running":
            return

        now: str = _now_iso()
        self.status = "risk_stopped"
        self.error = message
        self.stopped_at = now
        self.updated_at = now
        self.bucket = None
        self.current_bars = {}
        self._record_rejection_locked(
            "max_daily_loss",
            message,
            {"daily_pnl": round(self._daily_pnl_locked(), 4)},
        )
        self._add_log_locked(_("风控停机：{}").format(message))
        self._add_alert_locked("error", _("风控停机：{}").format(message))
        self._cancel_active_orders_locked()
        self.strategy = None
        self.resolve_all_monitor_alerts_locked(_("策略风控停机"))
        self.persist_locked()
        self.broadcast_locked()

    def _reject_locked(
        self,
        rule: str,
        message: str,
        context: dict[str, Any] | None = None
    ) -> list[str]:
        """
        Record a risk rejection and notify the owner.
        """
        self._record_rejection_locked(rule, message, context)
        self._add_log_locked(_("风控拒单：{}").format(message))
        self._add_alert_locked("warning", _("风控拒单：{}").format(message))
        self.updated_at = _now_iso()
        self.persist_locked()
        self.broadcast_locked()
        return []

    def _record_rejection_locked(
        self,
        rule: str,
        message: str,
        context: dict[str, Any] | None = None
    ) -> None:
        """
        Append a risk rejection entry.
        """
        self.risk_rejections.append({
            "time": _now_iso(),
            "rule": rule,
            "message": message,
            "detail": dict(context or {}),
        })

        if len(self.risk_rejections) > MAX_REJECTION_COUNT:
            self.risk_rejections = self.risk_rejections[-MAX_REJECTION_COUNT:]

    def _add_log_locked(self, message: str) -> None:
        """
        Append a run log entry.
        """
        self.logs.append({
            "time": _now_iso(),
            "message": str(message),
        })

        if len(self.logs) > MAX_LOG_COUNT:
            self.logs = self.logs[-MAX_LOG_COUNT:]

    def _add_alert_locked(self, level: str, message: str) -> None:
        """
        Append a run alert entry.
        """
        self.alerts.append({
            "time": _now_iso(),
            "level": level,
            "message": str(message),
        })

        if len(self.alerts) > MAX_ALERT_COUNT:
            self.alerts = self.alerts[-MAX_ALERT_COUNT:]

    # ------------------------------------------------------------------
    # Bar aggregation helpers
    # ------------------------------------------------------------------

    def _make_bar(self, tick: TickData, bucket: datetime) -> BarData:
        """
        Create a new period bar from the first tick of the period.
        """
        price: float = float(tick.last_price)

        return BarData(
            symbol=tick.symbol,
            exchange=tick.exchange,
            datetime=bucket,
            interval=Interval.MINUTE,
            gateway_name=tick.gateway_name,
            open_price=price,
            high_price=price,
            low_price=price,
            close_price=price,
            volume=0.0,
            turnover=0.0,
            open_interest=0.0,
        )

    def _update_bar_locked(self, tick: TickData, bucket: datetime) -> None:
        """
        Merge a tick into the current period bar.
        """
        bar: BarData | None = self.current_bars.get(tick.vt_symbol)

        if bar is None:
            self.current_bars[tick.vt_symbol] = self._make_bar(tick, bucket)
            return

        price: float = float(tick.last_price)
        bar.high_price = max(bar.high_price, price)
        bar.low_price = min(bar.low_price, price)
        bar.close_price = price
        bar.datetime = bucket


def _float_dict(value: Any) -> dict[str, float]:
    """
    Convert a persisted mapping into a float dict.
    """
    result: dict[str, float] = {}

    if isinstance(value, dict):
        for key, item in value.items():
            try:
                result[str(key)] = float(item)
            except (TypeError, ValueError):
                continue

    return result


def _dict_list(value: Any) -> list[dict[str, Any]]:
    """
    Convert a persisted list into a list of dicts.
    """
    result: list[dict[str, Any]] = []

    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                result.append(dict(item))

    return result


class StrategyRunService:
    """
    Registry and event dispatcher of the live strategy runs.
    """

    def __init__(self, runtime: Runtime) -> None:
        """
        Constructor.
        """
        self.runtime: Runtime = runtime
        self.lock: threading.RLock = threading.RLock()
        self.runs: dict[str, StrategyRun] = {}
        self.loaded_users: set[str] = set()
        self.closed: bool = False

        engine = runtime.event_engine
        engine.register(EVENT_TICK, self._process_tick_event)
        engine.register(EVENT_ORDER, self._process_order_event)
        engine.register(EVENT_TRADE, self._process_trade_event)

    def broadcast_run(self, user_id: str, snapshot: dict[str, Any]) -> None:
        """
        Deliver a run snapshot to the websocket subscribers of its owner.
        """
        message: dict[str, Any] = {
            "type": "strategy_run",
            "data": snapshot,
        }
        hub = self.runtime.hub
        loop = self.runtime.loop

        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(
                    hub.broadcast_to_user, user_id, message
                )
                return
            except RuntimeError:
                pass

        hub.broadcast_to_user(user_id, message)

    def broadcast_alert(
        self,
        user_id: str,
        alert: dict[str, Any],
        run_id: str
    ) -> None:
        """
        Deliver a monitor alert to the websocket subscribers of the owner.
        """
        data: dict[str, Any] = dict(alert)
        data["run_id"] = run_id
        message: dict[str, Any] = {
            "type": "strategy_run_alert",
            "data": data,
        }
        hub = self.runtime.hub
        loop = self.runtime.loop

        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(
                    hub.broadcast_to_user, user_id, message
                )
                return
            except RuntimeError:
                pass

        hub.broadcast_to_user(user_id, message)

    def create_run(self, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """
        Validate the configuration and create a new non active run.
        """
        return self._create_run_with_origin(user_id, payload)

    def _normalize_run_config(
        self,
        user_id: str,
        payload: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Validate a run configuration and return the normalized config.
        """
        strategy_name: str = str(payload.get("strategy_name", "")).strip()
        if not strategy_name:
            raise ValueError(_("请选择策略"))

        engine = self.runtime.get_strategy_engine(user_id)
        entry: dict | None = engine.get_strategy(strategy_name)

        if entry is None:
            raise ValueError(_("策略{}不存在").format(strategy_name))

        source: str = engine.read_source(strategy_name)
        assert_safe(source, f"{strategy_name}.py")
        strategy_class: type[AlphaStrategy] = engine.load_strategy_class(
            strategy_name
        )

        raw_setting: Any = payload.get("setting") or {}
        if not isinstance(raw_setting, dict):
            raise ValueError(_("策略参数必须是对象"))

        merged_setting: dict[str, Any] = dict(entry.get("setting") or {})
        merged_setting.update(raw_setting)
        engine.validate_setting(strategy_name, merged_setting)

        interval: str = str(payload.get("interval", "1m")).strip().lower()
        if interval not in INTERVAL_MINUTES:
            raise ValueError(_("仅支持1m、5m、15m和1h周期"))

        raw_symbols: Any = payload.get("vt_symbols") or []
        if not isinstance(raw_symbols, list) or not raw_symbols:
            raise ValueError(_("请至少配置一个合约代码"))

        vt_symbols: list[str] = []
        for raw in raw_symbols:
            symbol, exchange = validate_vt_symbol(str(raw))
            canonical: str = f"{symbol}.{exchange.value}"
            if canonical not in vt_symbols:
                vt_symbols.append(canonical)

        lab_name: str = sanitize_lab_name(str(payload.get("lab_name") or "default"))
        signal_name: str = str(payload.get("signal_name") or "").strip()

        if signal_name:
            load_signal_index(user_id, lab_name, signal_name, interval)

        risk: RiskLimits = RiskLimits.from_dict(dict(payload.get("risk") or {}))

        return {
            "strategy_name": strategy_name,
            "class_name": strategy_class.__name__,
            "interval": interval,
            "lab_name": lab_name,
            "signal_name": signal_name,
            "vt_symbols": vt_symbols,
            "setting": merged_setting,
            "risk": risk.to_dict(),
        }

    def _create_run_with_origin(
        self,
        user_id: str,
        payload: dict[str, Any],
        origin: dict[str, Any] | None = None,
        extra_log: str = ""
    ) -> dict[str, Any]:
        """
        Create a new non active run with optional provenance metadata.
        """
        config: dict[str, Any] = self._normalize_run_config(user_id, payload)
        now: str = _now_iso()
        run_id: str = self._new_run_id()

        record: dict[str, Any] = {
            "run_id": run_id,
            "user_id": user_id,
            "strategy_name": config["strategy_name"],
            "class_name": config["class_name"],
            "interval": config["interval"],
            "lab_name": config["lab_name"],
            "signal_name": config["signal_name"],
            "vt_symbols": config["vt_symbols"],
            "setting": config["setting"],
            "risk": config["risk"],
            "origin": copy.deepcopy(origin) if origin else None,
            "status": "created",
            "error": "",
            "created_at": now,
            "updated_at": now,
            "started_at": "",
            "stopped_at": "",
        }

        run: StrategyRun = StrategyRun(self, record)
        if extra_log:
            run._add_log_locked(extra_log)

        with self.lock:
            if self.closed:
                raise ValueError(_("服务正在关闭，无法创建策略运行实例"))

            self._ensure_user_loaded_locked(user_id)
            self.runs[run_id] = run

        with run.lock:
            run.persist_locked()
            run.broadcast_locked()
            return run.snapshot_locked(detail=True)

    def create_run_from_backtest(
        self,
        user_id: str,
        payload: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Create a strategy run from a successful backtest record.
        """
        backtest_run_id: str = str(payload.get("backtest_run_id", "")).strip()
        if not backtest_run_id:
            raise ValueError(_("请选择回测记录"))

        ignore_mismatch: bool = bool(payload.get("ignore_source_mismatch", False))
        engine = self.runtime.get_strategy_engine(user_id)
        meta: dict[str, Any] | None = engine.recorder.load_run(backtest_run_id)

        if meta is None:
            raise LookupError(_("找不到该回测记录"))

        status: str = str(meta.get("status") or "")
        if status != "success":
            raise ValueError(
                _("回测记录状态为{}，只有成功完成的回测才能创建策略运行").format(
                    status or _("未知")
                )
            )

        interval: str = str(meta.get("interval") or "").strip().lower()
        if interval not in INTERVAL_MINUTES:
            raise ValueError(
                _("策略运行仅支持1m、5m、15m、1h周期，日线回测不能直接创建策略运行")
            )

        strategy_name: str = str(meta.get("strategy_name") or "").strip()
        if not strategy_name:
            raise ValueError(_("回测记录缺少策略名称"))

        try:
            source: str = engine.read_source(strategy_name)
        except Exception as e:
            raise ValueError(
                _("读取策略{}源码失败：{}").format(strategy_name, e)
            ) from e

        current_hash: str = _hash_source(source)
        record_hash: str = str(meta.get("source_hash") or "")
        if record_hash and current_hash != record_hash and not ignore_mismatch:
            raise ValueError(
                _(
                    "当前策略源码与回测记录不一致（当前{}，记录{}），"
                    "请重新回测或显式覆盖源码不一致"
                ).format(current_hash, record_hash)
            )

        lab_name: str = sanitize_lab_name(str(meta.get("lab_name") or "default"))
        raw_symbols: Any = meta.get("vt_symbols") or []
        vt_symbols: list[str] = [str(item) for item in raw_symbols]
        if not vt_symbols:
            raise ValueError(_("回测记录缺少合约配置"))

        from .backtest_service import validate_contract_settings

        lab_path = get_user_lab_path(user_id, lab_name)
        validate_contract_settings(str(lab_path), vt_symbols)

        setting: dict[str, Any] = dict(meta.get("setting") or {})
        override_setting: Any = payload.get("setting")
        if override_setting is not None:
            if not isinstance(override_setting, dict):
                raise ValueError(_("策略参数必须是对象"))
            setting.update(override_setting)

        request_payload: dict[str, Any] = {
            "strategy_name": strategy_name,
            "vt_symbols": vt_symbols,
            "interval": interval,
            "lab_name": lab_name,
            "signal_name": str(meta.get("signal_name") or ""),
            "setting": setting,
            "risk": payload.get("risk") or {},
        }
        origin: dict[str, Any] = {
            "backtest_run_id": backtest_run_id,
            "source_hash": record_hash or current_hash,
            "data_hash": str(meta.get("data_hash") or ""),
            "linked_at": _now_iso(),
            "source_mismatch": bool(record_hash and current_hash != record_hash),
            "cloned_from": "",
        }
        return self._create_run_with_origin(
            user_id, request_payload, origin=origin
        )

    def list_runs_by_backtest(
        self,
        user_id: str,
        backtest_run_id: str
    ) -> list[dict[str, Any]]:
        """
        Return the runs created from a backtest record.
        """
        with self.lock:
            self._ensure_user_loaded_locked(user_id)
            runs: list[StrategyRun] = [
                run
                for run in self.runs.values()
                if run.user_id == user_id and not run.deleted
            ]

        result: list[dict[str, Any]] = []

        for run in runs:
            with run.lock:
                if not run.origin:
                    continue
                if str(run.origin.get("backtest_run_id") or "") != backtest_run_id:
                    continue
                result.append({
                    "run_id": run.run_id,
                    "strategy_name": run.strategy_name,
                    "status": run.status,
                    "created_at": run.created_at,
                    "updated_at": run.updated_at,
                })

        result.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
        return result

    def update_run_config(
        self,
        user_id: str,
        run_id: str,
        payload: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Update the configuration of a created run.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)

        with run.lock:
            if run.status != "created":
                raise ValueError(_("仅创建态的策略运行实例可以编辑配置"))

            merged_payload: dict[str, Any] = {
                "strategy_name": run.strategy_name,
                "vt_symbols": (
                    payload["vt_symbols"]
                    if payload.get("vt_symbols") is not None
                    else run.vt_symbols
                ),
                "interval": (
                    payload["interval"]
                    if payload.get("interval") is not None
                    else run.interval
                ),
                "lab_name": (
                    payload["lab_name"]
                    if payload.get("lab_name") is not None
                    else run.lab_name
                ),
                "signal_name": (
                    payload["signal_name"]
                    if payload.get("signal_name") is not None
                    else run.signal_name
                ),
                "setting": (
                    payload["setting"]
                    if payload.get("setting") is not None
                    else run.setting
                ),
                "risk": (
                    payload["risk"]
                    if payload.get("risk") is not None
                    else run.risk.to_dict()
                ),
            }
            config: dict[str, Any] = self._normalize_run_config(user_id, merged_payload)

            run.class_name = config["class_name"]
            run.interval = config["interval"]
            run.lab_name = config["lab_name"]
            run.signal_name = config["signal_name"]
            run.vt_symbols = config["vt_symbols"]
            run.setting = config["setting"]
            run.risk = RiskLimits.from_dict(config["risk"])
            run._add_log_locked(_("配置已更新"))
            run.updated_at = _now_iso()
            run.persist_locked()
            run.broadcast_locked()
            return run.snapshot_locked(detail=True)

    def clone_run(
        self,
        user_id: str,
        run_id: str,
        payload: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Create a new created run by copying the configuration of a run.
        """
        source_run: StrategyRun = self._get_owned_run(user_id, run_id)

        with source_run.lock:
            base: dict[str, Any] = {
                "strategy_name": source_run.strategy_name,
                "vt_symbols": list(source_run.vt_symbols),
                "interval": source_run.interval,
                "lab_name": source_run.lab_name,
                "signal_name": source_run.signal_name,
                "setting": dict(source_run.setting),
                "risk": source_run.risk.to_dict(),
                "origin": copy.deepcopy(source_run.origin),
            }

        for key in ("vt_symbols", "interval", "lab_name", "signal_name", "setting", "risk"):
            if key in payload and payload[key] is not None:
                base[key] = payload[key]

        raw_origin: Any = base.pop("origin")
        if isinstance(raw_origin, dict):
            origin: dict[str, Any] = dict(raw_origin)
        else:
            origin = {
                "backtest_run_id": "",
                "source_hash": "",
                "data_hash": "",
                "linked_at": _now_iso(),
                "source_mismatch": False,
                "cloned_from": "",
            }

        origin["cloned_from"] = source_run.run_id

        return self._create_run_with_origin(
            user_id,
            base,
            origin=origin,
            extra_log=_("由策略运行实例{}复制创建").format(source_run.run_id),
        )

    def stop_with_flatten(
        self,
        user_id: str,
        run_id: str
    ) -> dict[str, Any]:
        """
        Stop a paper run and flatten its attributed positions.
        """
        from .trading_audit import record_event

        run: StrategyRun = self._get_owned_run(user_id, run_id)

        with run.lock:
            if run.status == "created":
                message: str = _("创建态的实例尚未启动，无需收尾平仓")
                record_event(
                    user_id,
                    "strategy_run_flatten",
                    success=False,
                    gateway_name=PAPER_GATEWAY_NAME,
                    detail={"run_id": run.run_id, "submitted": [], "unflattened": []},
                    error=message,
                )
                raise ValueError(message)

            if self.runtime.trading_halted:
                message = _("已触发紧急停止，无法执行收尾平仓")
                record_event(
                    user_id,
                    "strategy_run_flatten",
                    success=False,
                    gateway_name=PAPER_GATEWAY_NAME,
                    detail={"run_id": run.run_id, "submitted": [], "unflattened": []},
                    error=message,
                )
                raise ValueError(message)

            gateway: PaperGateway | None = run._paper_gateway_locked()
            if gateway is None or not gateway.connected:
                message = _("模拟盘尚未连接，无法执行收尾平仓")
                record_event(
                    user_id,
                    "strategy_run_flatten",
                    success=False,
                    gateway_name=PAPER_GATEWAY_NAME,
                    detail={"run_id": run.run_id, "submitted": [], "unflattened": []},
                    error=message,
                )
                raise ValueError(message)

            if run.status in ACTIVE_RUN_STATUSES:
                now: str = _now_iso()
                run.status = "stopped"
                run.error = ""
                run.stopped_at = now
                run.updated_at = now
                run.bucket = None
                run.current_bars = {}
                run._cancel_active_orders_locked()
                run.strategy = None
                run.resolve_all_monitor_alerts_locked(_("策略已停止"))
                run._add_log_locked(_("策略已停止"))
                run._add_alert_locked("info", _("策略已停止"))
            else:
                run._cancel_active_orders_locked()

            positions: dict[str, float] = {
                vt_symbol: float(volume)
                for vt_symbol, volume in run.net_positions.items()
                if abs(float(volume)) > 1e-9
            }
            submitted: list[dict[str, Any]] = []
            unflattened: list[dict[str, Any]] = []

            for vt_symbol in sorted(positions):
                net_volume: float = positions[vt_symbol]
                volume: float = abs(net_volume)
                tick: Any = gateway.ticks.get(vt_symbol)
                price: float = float(getattr(tick, "last_price", 0) or 0) if tick is not None else 0.0

                if price <= 0:
                    unflattened.append({
                        "vt_symbol": vt_symbol,
                        "volume": round(volume, 4),
                        "reason": _("模拟盘没有最新行情"),
                    })
                    continue

                try:
                    symbol, exchange = extract_vt_symbol(vt_symbol)
                except ValueError as e:
                    unflattened.append({
                        "vt_symbol": vt_symbol,
                        "volume": round(volume, 4),
                        "reason": str(e),
                    })
                    continue

                contract = gateway.contracts.get(vt_symbol)
                if contract is not None and contract.pricetick > 0:
                    price = round_to(price, contract.pricetick)

                direction: Direction = Direction.SHORT if net_volume > 0 else Direction.LONG
                request: OrderRequest = OrderRequest(
                    symbol=symbol,
                    exchange=exchange,
                    direction=direction,
                    type=OrderType.LIMIT,
                    volume=volume,
                    price=price,
                    offset=Offset.CLOSE,
                    reference=run._flatten_reference_locked(),
                )

                try:
                    vt_orderid: str = self.runtime.main_engine.send_order(
                        request, PAPER_GATEWAY_NAME
                    )
                except Exception as e:
                    unflattened.append({
                        "vt_symbol": vt_symbol,
                        "volume": round(volume, 4),
                        "reason": str(e),
                    })
                    continue

                run.own_orderids.add(vt_orderid)
                run.active_orderids.add(vt_orderid)
                run._set_order_active_locked(vt_orderid, True)

                gateway_order: OrderData | None = gateway.orders.get(vt_orderid)
                if gateway_order is not None:
                    run.orders[vt_orderid] = to_payload(gateway_order)
                    if not gateway_order.is_active():
                        run.active_orderids.discard(vt_orderid)
                        run._set_order_active_locked(vt_orderid, False)

                submitted.append({
                    "vt_symbol": vt_symbol,
                    "direction": direction.value,
                    "volume": round(volume, 4),
                    "price": price,
                    "vt_orderid": vt_orderid,
                })
                run._add_log_locked(
                    _("收尾平仓委托：{} {} {}@{}").format(
                        vt_symbol, direction.value, volume, price
                    )
                )

            run.updated_at = _now_iso()
            run.persist_locked()
            run.broadcast_locked()
            snapshot: dict[str, Any] = run.snapshot_locked(detail=True)
            errors: str = "；".join(
                f"{row['vt_symbol']} {row['reason']}" for row in unflattened
            )
            record_event(
                user_id,
                "strategy_run_flatten",
                success=not unflattened,
                gateway_name=PAPER_GATEWAY_NAME,
                detail={
                    "run_id": run.run_id,
                    "strategy_name": run.strategy_name,
                    "submitted": submitted,
                    "unflattened": unflattened,
                },
                error=errors,
            )
            return {
                "ok": True,
                "run": snapshot,
                "submitted": submitted,
                "unflattened": unflattened,
            }

    def ack_alert(self, user_id: str, run_id: str, alert_id: str) -> dict[str, Any]:
        """
        Acknowledge an active monitor alert.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)

        with run.lock:
            alert: dict[str, Any] = run.ack_monitor_alert_locked(alert_id, user_id)
            run.updated_at = _now_iso()
            run.persist_locked()
            run.broadcast_locked()
            return alert

    def get_overview(self, user_id: str) -> dict[str, Any]:
        """
        Return the health overview of the runs of a user.
        """
        with self.lock:
            self._ensure_user_loaded_locked(user_id)
            runs: list[StrategyRun] = [
                run
                for run in self.runs.values()
                if run.user_id == user_id and not run.deleted
            ]

        items: list[dict[str, Any]] = []
        pending_counts: dict[str, int] = {
            "paused": 0,
            "interrupted": 0,
            "error": 0,
            "risk_stopped": 0,
        }
        health_counts: dict[str, int] = {"normal": 0, "warning": 0, "error": 0}
        status_counts: dict[str, int] = {}

        for run in runs:
            with run.lock:
                snapshot: dict[str, Any] = run.snapshot_locked(detail=True)
                alerts: list[dict[str, Any]] = list(snapshot.get("active_alerts", []))
                active_count: int = len(alerts)
                pending: list[str] = []
                if run.status in pending_counts:
                    pending.append(run.status)
                    pending_counts[run.status] += 1

                if run.status in ("error", "interrupted", "risk_stopped"):
                    health: str = "error"
                elif run.status == "paused" or active_count > 0:
                    health = "warning"
                else:
                    health = "normal"

                health_counts[health] += 1
                status_counts[run.status] = status_counts.get(run.status, 0) + 1
                items.append({
                    "run_id": run.run_id,
                    "strategy_name": run.strategy_name,
                    "status": run.status,
                    "health": health,
                    "pending": pending,
                    "active_alert_count": active_count,
                    "active_alerts": [
                        {
                            "id": alert.get("id", ""),
                            "kind": alert.get("kind", ""),
                            "severity": alert.get("severity", "warning"),
                            "message": alert.get("message", ""),
                            "acknowledged": bool(alert.get("acknowledged", False)),
                        }
                        for alert in alerts
                    ],
                    "last_tick_at": snapshot.get("last_tick_at", ""),
                    "last_bar_time": snapshot.get("last_bar_time", ""),
                    "updated_at": snapshot.get("updated_at", ""),
                })

        items.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
        return {
            "generated_at": _now_iso(),
            "summary": {
                "total": len(items),
                "status": status_counts,
                "health": health_counts,
            },
            "pending": pending_counts,
            "runs": items,
        }

    def all_runs(self) -> list[StrategyRun]:
        """
        Return every non deleted run of all registered users.
        """
        with self.lock:
            for user_id in list_users():
                self._ensure_user_loaded_locked(user_id)

            return [run for run in self.runs.values() if not run.deleted]

    def list_runs(self, user_id: str) -> list[dict[str, Any]]:
        """
        Return the summaries of the runs of a user.
        """
        with self.lock:
            self._ensure_user_loaded_locked(user_id)
            runs: list[StrategyRun] = [
                run
                for run in self.runs.values()
                if run.user_id == user_id and not run.deleted
            ]

        snapshots: list[dict[str, Any]] = []

        for run in runs:
            with run.lock:
                snapshots.append(run.snapshot_locked(detail=False))

        snapshots.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
        return snapshots

    def get_run(self, user_id: str, run_id: str) -> dict[str, Any]:
        """
        Return the detailed snapshot of a run of the user.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)

        with run.lock:
            return run.snapshot_locked(detail=True)

    def get_reconciliation(self, user_id: str, run_id: str) -> dict[str, Any]:
        """
        Return the reconciliation of a run against the paper account.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)

        with run.lock:
            if run.status == "interrupted":
                return {
                    "run_id": run.run_id,
                    "generated_at": _now_iso(),
                    "paper_connected": run._paper_connected_locked(),
                    "consistent": False,
                    "skipped": True,
                    "anomalies": [_("策略已中断，未执行对账")],
                    "matches": [],
                    "strategy": None,
                    "paper": None,
                }

            return run.reconciliation_locked()

    def start_run(
        self,
        user_id: str,
        run_id: str,
        confirm_restart: bool = False
    ) -> dict[str, Any]:
        """
        Start a run.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)
        with run.lock:
            return run.start_locked(confirm_restart=confirm_restart)

    def pause_run(self, user_id: str, run_id: str) -> dict[str, Any]:
        """
        Pause a running run.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)
        with run.lock:
            return run.pause_locked()

    def resume_run(self, user_id: str, run_id: str) -> dict[str, Any]:
        """
        Resume a paused run.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)
        with run.lock:
            return run.resume_locked()

    def stop_run(self, user_id: str, run_id: str) -> dict[str, Any]:
        """
        Stop a running or paused run.
        """
        run: StrategyRun = self._get_owned_run(user_id, run_id)
        with run.lock:
            return run.stop_locked()

    def delete_run(self, user_id: str, run_id: str) -> dict[str, bool]:
        """
        Delete a non active run and its persisted record.
        """
        with self.lock:
            self._ensure_user_loaded_locked(user_id)
            run: StrategyRun | None = self.runs.get(run_id)

            if run is None or run.user_id != user_id:
                raise LookupError(_("找不到该策略运行实例"))

            with run.lock:
                if run.status in ACTIVE_RUN_STATUSES:
                    raise ValueError(_("运行中的策略无法删除，请先停止策略"))

                run.resolve_all_monitor_alerts_locked(_("策略运行实例已删除"))
                run.deleted = True
                path: Path = get_user_strategy_run_path(user_id).joinpath(
                    f"{run.run_id}.json"
                )
                path.unlink(missing_ok=True)

            self.runs.pop(run_id, None)

        return {"ok": True}

    def on_emergency_stop(self) -> int:
        """
        Pause every running strategy after an emergency stop.
        """
        return self._pause_active_runs(
            _("已触发紧急停止，策略已自动暂停"),
            "warning",
        )

    def on_gateway_disconnected(self, gateway_name: str) -> int:
        """
        Pause every running strategy after the paper gateway disconnects.
        """
        if gateway_name != PAPER_GATEWAY_NAME:
            return 0

        return self._pause_active_runs(
            _("模拟盘已断开，策略已自动暂停"),
            "error",
        )

    def close(self) -> None:
        """
        Unregister the event handlers and interrupt active runs.
        """
        with self.lock:
            if self.closed:
                return

            self.closed = True
            runs: list[StrategyRun] = list(self.runs.values())

        engine = self.runtime.event_engine
        engine.unregister(EVENT_TICK, self._process_tick_event)
        engine.unregister(EVENT_ORDER, self._process_order_event)
        engine.unregister(EVENT_TRADE, self._process_trade_event)

        for run in runs:
            with run.lock:
                run.interrupt_on_close_locked()

    def _pause_active_runs(self, message: str, level: str) -> int:
        """
        Pause all running runs with a shared alert.
        """
        with self.lock:
            runs: list[StrategyRun] = [
                run
                for run in self.runs.values()
                if not run.deleted and run.status == "running"
            ]

        count: int = 0

        for run in runs:
            with run.lock:
                if run.status != "running":
                    continue

                run.pause_locked(message, level)
                count += 1

        return count

    def _new_run_id(self) -> str:
        """
        Generate a unique run identifier.
        """
        with self.lock:
            while True:
                run_id: str = f"sr_{uuid.uuid4().hex[:12]}"
                if run_id not in self.runs:
                    return run_id

    def _get_owned_run(self, user_id: str, run_id: str) -> StrategyRun:
        """
        Return a run of a user or raise a lookup error.
        """
        with self.lock:
            self._ensure_user_loaded_locked(user_id)
            run: StrategyRun | None = self.runs.get(run_id)

            if run is None or run.user_id != user_id or run.deleted:
                raise LookupError(_("找不到该策略运行实例"))

            return run

    def _ensure_user_loaded_locked(self, user_id: str) -> None:
        """
        Load the persisted runs of a user once.
        """
        if user_id in self.loaded_users:
            return

        directory: Path = get_user_strategy_run_path(user_id)

        for path in sorted(directory.glob("*.json")):
            run_id: str = path.stem

            if not RUN_ID_PATTERN.fullmatch(run_id):
                continue
            if run_id in self.runs:
                continue

            try:
                with open(path, encoding="UTF-8") as f:
                    data: Any = json.load(f)
            except (json.JSONDecodeError, OSError):
                continue

            if not isinstance(data, dict):
                continue

            data["run_id"] = str(data.get("run_id") or run_id)
            data["user_id"] = str(data.get("user_id") or user_id)

            if data["user_id"] != user_id:
                continue

            if data.get("status") in ACTIVE_RUN_STATUSES:
                now: str = _now_iso()
                data["status"] = "interrupted"
                data["error"] = INTERRUPTED_MESSAGE
                data["updated_at"] = now
                data["stopped_at"] = data.get("stopped_at") or now
                _resolve_record_monitor_alerts(data, now, _("服务重启导致策略运行中断"))
                raw_alerts: Any = data.get("alerts")
                alerts: list[Any] = (
                    list(raw_alerts) if isinstance(raw_alerts, list) else []
                )
                alerts.append({
                    "time": now,
                    "level": "error",
                    "message": INTERRUPTED_MESSAGE,
                })
                data["alerts"] = alerts[-MAX_ALERT_COUNT:]
                try:
                    _write_json(path, data)
                except OSError:
                    pass

            run: StrategyRun = StrategyRun(self, data)
            self.runs[run.run_id] = run

        self.loaded_users.add(user_id)

    def _process_tick_event(self, event: Event) -> None:
        """
        Dispatch a paper tick event to every loaded run.
        """
        tick: Any = event.data

        if not isinstance(tick, TickData):
            return
        if tick.gateway_name != PAPER_GATEWAY_NAME:
            return

        with self.lock:
            runs: list[StrategyRun] = list(self.runs.values())

        for run in runs:
            if run.deleted:
                continue
            try:
                run.handle_tick(tick)
            except Exception:
                continue

    def _process_order_event(self, event: Event) -> None:
        """
        Dispatch an order event to the owning run.
        """
        order: Any = event.data

        if not isinstance(order, OrderData):
            return
        if order.gateway_name != PAPER_GATEWAY_NAME:
            return

        with self.lock:
            runs: list[StrategyRun] = list(self.runs.values())

        for run in runs:
            if run.deleted:
                continue
            try:
                run.handle_order(order)
            except Exception:
                continue

    def _process_trade_event(self, event: Event) -> None:
        """
        Dispatch a trade event to the owning run.
        """
        trade: Any = event.data

        if not isinstance(trade, TradeData):
            return
        if trade.gateway_name != PAPER_GATEWAY_NAME:
            return

        with self.lock:
            runs: list[StrategyRun] = list(self.runs.values())

        for run in runs:
            if run.deleted:
                continue
            try:
                run.handle_trade(trade)
            except Exception:
                continue
