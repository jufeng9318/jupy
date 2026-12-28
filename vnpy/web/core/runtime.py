"""
Process wide runtime of the web service.

The trading platform keeps its state in process level singletons, so a
single instance of the main engine is shared by every request. The
strategy manager engine is instantiated per user, so that the strategy
registry and the backtest records of different users never overlap.
"""

import asyncio
import threading
from typing import Any

from vnpy.event import EventEngine
from vnpy.trader.engine import MainEngine
from vnpy.trader.locale import _
from vnpy.strategy_manager.engine import StrategyManagerEngine

from .config import WebConfig, get_config
from ..bridge.event_bridge import EventBridge
from ..bridge.hub import EventHub
from ..security.ast_guard import assert_safe


class Runtime:
    """
    Shared state of the web service.
    """

    def __init__(self, config: WebConfig | None = None) -> None:
        """
        Constructor.
        """
        self.config: WebConfig = config or get_config()

        self.event_engine: EventEngine = EventEngine()
        self.main_engine: MainEngine = MainEngine(self.event_engine)
        self.gateway_lock: threading.Lock = threading.Lock()
        self.trading_halted: bool = False
        self.trading_lock: threading.Lock = threading.Lock()
        self.live_confirmations: dict[str, Any] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.register_optional_gateways()

        self.hub: EventHub = EventHub()
        self.bridge: EventBridge = EventBridge(
            hub=self.hub,
            tick_interval=self.config.tick_interval,
            log_interval=self.config.log_interval,
            log_batch_size=self.config.log_batch_size
        )

        self.strategy_engines: dict[str, StrategyManagerEngine] = {}
        self.strategy_locks: dict[str, asyncio.Lock] = {}

        from ..services.backtest_service import BacktestService, recover_stale_runs

        self.backtest_service: BacktestService = BacktestService(
            max_concurrent=self.config.max_concurrent_backtests,
            timeout=self.config.backtest_timeout,
            max_queued=self.config.max_queued_backtests
        )

        # A run left in the running state was interrupted by a previous
        # service process, so it cannot make progress anymore
        recover_stale_runs(self.config.data_root)

        from ..services.strategy_run_service import (
            StrategyRunService,
            recover_interrupted_runs,
        )

        recover_interrupted_runs(self.config.data_root)
        self.strategy_run_service: StrategyRunService = StrategyRunService(self)

        from ..services.gateway_monitor import GatewayMonitorService
        from ..services.run_monitor import RunMonitorService

        self.gateway_monitor: GatewayMonitorService = GatewayMonitorService(self)
        self.run_monitor: RunMonitorService = RunMonitorService(self)

    def register_optional_gateways(self) -> None:
        """
        Register the gateway packages that are installed.

        The gateway packages are optional dependencies, so a missing one
        is skipped instead of breaking the startup of the service.
        """
        from ..services.gateway_catalog import GATEWAY_SPECS, load_gateway_class

        for spec in GATEWAY_SPECS:
            gateway_class: type | None = load_gateway_class(spec)
            if gateway_class is None:
                continue

            try:
                self.main_engine.add_gateway(gateway_class)
            except Exception as e:
                self.main_engine.write_log(
                    f"加载接口{spec.name}失败：{e}",
                    spec.name
                )

    def add_gateway(self, gateway_name: str) -> str:
        """
        Install and register one gateway selected from the web interface.
        """
        from ..services.gateway_catalog import (
            current_platform,
            get_spec,
            install_gateway_package,
            load_gateway_class_or_raise,
            package_installed,
        )

        spec = get_spec(gateway_name)
        if spec is None:
            raise ValueError(_("找不到接口{}").format(gateway_name))

        if not spec.builtin and current_platform() not in spec.platforms:
            platforms: str = " / ".join(spec.platforms)
            raise ValueError(_("{}不支持当前操作系统，请在{}上添加").format(spec.display_name, platforms))

        with self.gateway_lock:
            if gateway_name in self.main_engine.gateways:
                return _("{}已经添加").format(spec.display_name)

            if not spec.builtin and not package_installed(spec.package):
                self.main_engine.write_log(_("正在安装接口包{}").format(spec.package), gateway_name)
                install_gateway_package(spec.package)

            gateway_class: type = load_gateway_class_or_raise(spec)

            try:
                self.main_engine.add_gateway(gateway_class)
            except Exception as e:
                raise ValueError(_("添加接口{}失败：{}").format(spec.display_name, e)) from e

        self.main_engine.write_log(_("已添加接口{}").format(spec.display_name), gateway_name)
        return _("已添加{}，现在可以填写连接信息").format(spec.display_name)

    def start(self) -> None:
        """
        Start the background tasks of the runtime.
        """
        loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
        self.loop = loop
        self.gateway_monitor.start()
        self.run_monitor.start()
        self.bridge.start(loop, self.event_engine)
        self.backtest_service.bind_loop(loop)

    def close(self) -> None:
        """
        Stop the runtime and release the resources.
        """
        self.loop = None
        self.gateway_monitor.stop()
        self.run_monitor.stop()
        self.strategy_run_service.close()
        self.bridge.stop()
        self.backtest_service.cleanup()
        self.main_engine.close()

    def get_strategy_engine(self, user_id: str) -> StrategyManagerEngine:
        """
        Return the strategy manager engine of a specific user.
        """
        engine: StrategyManagerEngine | None = self.strategy_engines.get(user_id)

        if engine is None:
            from ..core.paths import get_user_strategy_manager_path

            engine = StrategyManagerEngine(
                base_path=get_user_strategy_manager_path(user_id),
                safety_validator=assert_safe
            )
            self.strategy_engines[user_id] = engine

        return engine

    def get_strategy_lock(self, user_id: str) -> asyncio.Lock:
        """
        Return the lock serializing the writes of a specific user.
        """
        lock: asyncio.Lock | None = self.strategy_locks.get(user_id)

        if lock is None:
            lock = asyncio.Lock()
            self.strategy_locks[user_id] = lock

        return lock

    def snapshot(self, channel: str) -> list[dict[str, Any]]:
        """
        Return the current snapshot of a specific channel.
        """
        from ..services.trading_service import get_snapshot

        return get_snapshot(self.main_engine, channel)


_runtime: Runtime | None = None


def peek_runtime() -> Runtime | None:
    """
    Return the runtime of the web service if it has been created.

    Unlike get_runtime this never builds a new runtime, so it is safe to
    call from path helpers during the startup phase.
    """
    return _runtime


def get_runtime() -> Runtime:
    """
    Return the runtime of the web service.
    """
    global _runtime

    if _runtime is None:
        _runtime = Runtime()

    return _runtime


def set_runtime(runtime: Runtime | None) -> None:
    """
    Replace the runtime of the web service.
    """
    global _runtime

    _runtime = runtime
