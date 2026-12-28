"""
Periodic health monitor for live strategy runs.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Any

from vnpy.trader.locale import _

from .strategy_run_service import (
    ACTIVE_ORDER_STATUS_VALUES,
    ACTIVE_RUN_STATUSES,
    _now_iso,
    _seconds_since,
)

if TYPE_CHECKING:
    from ..core.config import WebConfig
    from ..core.runtime import Runtime
    from .strategy_run_service import StrategyRun


logger = logging.getLogger(__name__)


class RunMonitorService:
    """
    Background monitor that detects abnormal strategy run conditions.
    """

    def __init__(self, runtime: Runtime) -> None:
        """
        Constructor.
        """
        self.runtime: Runtime = runtime
        self._stop_event: threading.Event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """
        Start the background monitor thread.
        """
        interval: float = float(self.runtime.config.strategy_run_monitor_interval)
        if interval <= 0:
            return
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="strategy-run-monitor",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """
        Stop the background monitor thread.
        """
        self._stop_event.set()
        thread: threading.Thread | None = self._thread
        self._thread = None

        if thread is not None and thread.is_alive():
            thread.join(timeout=5)

    def _run(self) -> None:
        """
        Periodically evaluate every active run.
        """
        interval: float = float(self.runtime.config.strategy_run_monitor_interval)

        while not self._stop_event.wait(interval):
            try:
                self.check_once()
            except Exception:
                logger.exception("策略运行监控检查异常")

    def check_once(self) -> int:
        """
        Run one monitoring pass and return the number of changed runs.
        """
        config: WebConfig = self.runtime.config
        if float(config.strategy_run_monitor_interval) <= 0:
            return 0

        service = self.runtime.strategy_run_service
        if service.closed:
            return 0

        changed_count: int = 0

        for run in service.all_runs():
            if run.deleted or run.status not in ACTIVE_RUN_STATUSES:
                continue

            try:
                with run.lock:
                    if run.deleted or run.status not in ACTIVE_RUN_STATUSES:
                        continue

                    changed: bool = self._check_run_locked(run, config)
                    if not changed:
                        continue

                    run.updated_at = _now_iso()
                    run.persist_locked()
                    run.broadcast_locked()
                    changed_count += 1
            except Exception:
                logger.exception("策略运行监控检查异常：%s", run.run_id)

        return changed_count

    def _check_run_locked(self, run: StrategyRun, config: WebConfig) -> bool:
        """
        Evaluate one locked run and update its monitor alerts.
        """
        changed: bool = False

        if self._check_stale_feed_locked(run, config):
            changed = True
        if self._check_stale_order_locked(run, config):
            changed = True
        if self._check_source_drift_locked(run):
            changed = True
        if self._check_reconciliation_locked(run):
            changed = True
        if self._check_risk_rejection_locked(run, config):
            changed = True
        if self._check_daily_loss_locked(run, config):
            changed = True

        return changed

    def _check_stale_feed_locked(self, run: StrategyRun, config: WebConfig) -> bool:
        """
        Detect a running strategy that receives no paper ticks.
        """
        threshold: float = float(config.run_stale_tick_seconds)
        if threshold <= 0:
            return False

        if run.status != "running":
            return run.resolve_monitor_alert_locked(
                "stale_feed", _("策略已暂停")
            ) is not None

        reference: str = run.last_tick_at or run.started_at
        age: float = _seconds_since(reference)

        if reference and age > threshold:
            alert = run.open_monitor_alert_locked(
                "stale_feed",
                "stale_feed",
                _("策略超过{}秒未收到模拟盘行情").format(int(threshold)),
                {
                    "last_tick_at": run.last_tick_at,
                    "threshold_seconds": threshold,
                },
            )
            return alert is not None

        return run.resolve_monitor_alert_locked(
            "stale_feed", _("行情已恢复")
        ) is not None

    def _check_stale_order_locked(self, run: StrategyRun, config: WebConfig) -> bool:
        """
        Detect orders that stay active longer than the configured threshold.
        """
        changed: bool = False
        now: str = _now_iso()
        active_orders: set[str] = {
            vt_orderid
            for vt_orderid in run.active_orderids
            if str(run.orders.get(vt_orderid, {}).get("status", ""))
            in ACTIVE_ORDER_STATUS_VALUES
        }

        for vt_orderid in sorted(active_orders):
            if vt_orderid not in run.order_active_since:
                run.order_active_since[vt_orderid] = now
                changed = True

        threshold: float = float(config.run_order_stale_seconds)
        if threshold > 0:
            for vt_orderid in sorted(active_orders):
                started: str = run.order_active_since.get(vt_orderid, now)
                age: float = _seconds_since(started)
                if age <= threshold:
                    continue

                alert = run.open_monitor_alert_locked(
                    "stale_order",
                    f"stale_order:{vt_orderid}",
                    _("委托{}持续活动超过{}秒").format(
                        vt_orderid, int(threshold)
                    ),
                    {
                        "vt_orderid": vt_orderid,
                        "active_seconds": round(age, 1),
                        "threshold_seconds": threshold,
                    },
                )
                if alert is not None:
                    changed = True

        for key in list(run.monitor_alerts.keys()):
            if not key.startswith("stale_order:"):
                continue
            vt_orderid = key.split(":", 1)[1]
            if vt_orderid in active_orders:
                continue
            if run.resolve_monitor_alert_locked(key, _("委托已结束")) is not None:
                changed = True

        for vt_orderid in list(run.order_active_since.keys()):
            if vt_orderid not in active_orders:
                run.order_active_since.pop(vt_orderid, None)
                changed = True

        return changed

    def _check_source_drift_locked(self, run: StrategyRun) -> bool:
        """
        Detect strategy source changes after the baseline was recorded.
        """
        baseline: str = run._source_baseline_hash_locked()
        current: str = run._current_source_hash_locked()

        if not baseline or not current:
            return False

        if baseline != current:
            alert = run.open_monitor_alert_locked(
                "source_drift",
                "source_drift",
                _("策略源码与基准不一致"),
                {
                    "current_hash": current,
                    "baseline_hash": baseline,
                },
            )
            return alert is not None

        return run.resolve_monitor_alert_locked(
            "source_drift", _("源码与基准恢复一致")
        ) is not None

    def _check_reconciliation_locked(self, run: StrategyRun) -> bool:
        """
        Detect differences between the run ledger and the paper account.
        """
        gateway = run._paper_gateway_locked()
        if gateway is None:
            return False

        reconciliation: dict[str, Any] = run.reconciliation_locked()
        matches: list[Any] = list(reconciliation.get("matches") or [])
        diffs: list[dict[str, Any]] = []

        for match in matches:
            if not isinstance(match, dict):
                continue
            try:
                diff: float = float(match.get("diff", 0) or 0)
            except (TypeError, ValueError):
                diff = 0.0
            if abs(diff) > 1e-9:
                diffs.append(dict(match))

        anomalies: list[Any] = list(reconciliation.get("anomalies") or [])

        if diffs or anomalies:
            alert = run.open_monitor_alert_locked(
                "reconciliation_diff",
                "reconciliation_diff",
                _("策略与模拟盘对账存在差异；模拟盘为共享账户，差异可能来自同账户其它策略或手动持仓"),
                {
                    "diffs": diffs,
                    "anomalies": anomalies,
                },
            )
            return alert is not None

        return run.resolve_monitor_alert_locked(
            "reconciliation_diff", _("对账已恢复一致")
        ) is not None

    def _check_risk_rejection_locked(
        self,
        run: StrategyRun,
        config: WebConfig
    ) -> bool:
        """
        Detect a high number of risk rejections in the sliding window.
        """
        window: float = float(config.run_reject_window_seconds)
        threshold: int = int(config.run_reject_threshold)

        if threshold <= 0 or window <= 0:
            return False

        recent: list[dict[str, Any]] = [
            item
            for item in run.risk_rejections
            if isinstance(item, dict)
            and _seconds_since(str(item.get("time") or "")) <= window
        ]

        if len(recent) >= threshold:
            rules: list[str] = sorted({
                str(item.get("rule") or "") for item in recent
            })
            alert = run.open_monitor_alert_locked(
                "risk_rejection",
                "risk_rejection",
                _("最近{}秒内风控拒单{}次，涉及规则：{}").format(
                    int(window), len(recent), "、".join(rules)
                ),
                {
                    "count": len(recent),
                    "threshold": threshold,
                    "window_seconds": window,
                    "rules": rules,
                },
            )
            return alert is not None

        return run.resolve_monitor_alert_locked(
            "risk_rejection", _("拒单次数回落")
        ) is not None

    def _check_daily_loss_locked(
        self,
        run: StrategyRun,
        config: WebConfig
    ) -> bool:
        """
        Warn before the daily loss limit stops the strategy.
        """
        limit: float = float(run.risk.max_daily_loss)
        ratio: float = float(config.run_loss_warn_ratio)

        if limit <= 0 or ratio <= 0:
            return run.resolve_monitor_alert_locked(
                "daily_loss_warning", _("未启用当日亏损预警")
            ) is not None

        daily_pnl: float = run._daily_pnl_locked()
        threshold_value: float = -limit * ratio

        if run.status != "risk_stopped" and daily_pnl <= threshold_value + 1e-9:
            alert = run.open_monitor_alert_locked(
                "daily_loss_warning",
                "daily_loss_warning",
                _("当日亏损{}接近亏损上限{}").format(
                    round(daily_pnl, 4), limit
                ),
                {
                    "daily_pnl": round(daily_pnl, 4),
                    "max_daily_loss": limit,
                    "warn_ratio": ratio,
                },
            )
            return alert is not None

        return run.resolve_monitor_alert_locked(
            "daily_loss_warning", _("当日亏损预警解除")
        ) is not None
