"""
Gateway connection monitor of the web service.

The monitor observes the connection state of the registered gateways,
re-issues the saved connection setting with exponential backoff when a
previously connected gateway drops unexpectedly, and exposes the state
to the trading status endpoint.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from vnpy.trader.gateway import BaseGateway
from vnpy.trader.locale import _

from .gateway_catalog import get_spec, load_saved_setting
from .paper_gateway import PAPER_GATEWAY_NAME

if TYPE_CHECKING:
    from ..core.runtime import Runtime


def _now_iso() -> str:
    """
    Return the current local time in iso format.
    """
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _gateway_connected(gateway: BaseGateway) -> bool:
    """
    Read the connection flag of a gateway.

    Gateways without an explicit connected attribute are assumed to be
    managed internally and are reported as connected.
    """
    value: Any = getattr(gateway, "connected", None)
    if isinstance(value, bool):
        return value
    return True


def _is_paper_name(gateway_name: str) -> bool:
    """
    Return whether a gateway name refers to the built-in paper gateway.
    """
    if gateway_name == PAPER_GATEWAY_NAME:
        return True

    spec = get_spec(gateway_name)
    return bool(spec is not None and spec.builtin)


@dataclass
class GatewayState:
    """
    Connection supervision state of one gateway.
    """

    gateway_name: str
    connected: bool = False
    desired: bool = False
    explicit_disconnect: bool = False
    reconnect_attempts: int = 0
    reconnect_count: int = 0
    last_connected_at: str = ""
    last_disconnected_at: str = ""
    last_reconnect_at: str = ""
    next_reconnect_at: float = 0.0
    last_error: str = ""


class GatewayMonitorService:
    """
    Supervise gateway connections and reconnect dropped gateways.
    """

    def __init__(self, runtime: Runtime) -> None:
        """
        Constructor.
        """
        self.runtime: Runtime = runtime
        self.lock: threading.RLock = threading.RLock()
        self.states: dict[str, GatewayState] = {}
        self.stop_event: threading.Event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        """
        Start the background monitor thread when it is enabled.
        """
        interval: float = self.runtime.config.gateway_monitor_interval
        if interval <= 0:
            return

        with self.lock:
            if self.thread is not None and self.thread.is_alive():
                return

            self.stop_event.clear()
            self.thread = threading.Thread(
                target=self._run,
                name="gateway-monitor",
                daemon=True,
            )
            self.thread.start()

    def stop(self) -> None:
        """
        Stop the background monitor thread.
        """
        self.stop_event.set()

        with self.lock:
            thread: threading.Thread | None = self.thread
            self.thread = None

        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def mark_connect_requested(self, gateway_name: str) -> None:
        """
        Record that a user requested a gateway connection.
        """
        with self.lock:
            state: GatewayState = self._get_state_locked(gateway_name)
            state.desired = True
            state.explicit_disconnect = False
            state.reconnect_attempts = 0
            state.last_error = ""

            gateway: BaseGateway | None = self.runtime.main_engine.gateways.get(
                gateway_name
            )
            connected: bool = (
                _gateway_connected(gateway) if gateway is not None else False
            )

            if connected:
                state.connected = True
                state.next_reconnect_at = 0.0
                if not state.last_connected_at:
                    state.last_connected_at = _now_iso()
            else:
                grace: float = max(
                    0.0, float(self.runtime.config.gateway_connect_grace)
                )
                state.next_reconnect_at = time.monotonic() + grace

    def mark_connect_failed(self, gateway_name: str, error: str) -> None:
        """
        Record a synchronous connection failure.
        """
        with self.lock:
            state: GatewayState = self._get_state_locked(gateway_name)
            state.desired = False
            state.last_error = error
            state.next_reconnect_at = 0.0

    def mark_disconnect_requested(self, gateway_name: str) -> None:
        """
        Record that a user requested to disconnect a gateway.
        """
        with self.lock:
            state: GatewayState = self._get_state_locked(gateway_name)
            state.desired = False
            state.explicit_disconnect = True
            state.reconnect_attempts = 0
            state.next_reconnect_at = 0.0
            state.last_error = ""

    def check_once(self) -> None:
        """
        Refresh all gateway states and reconnect dropped gateways.
        """
        notify_paper: bool = False
        now: float = time.monotonic()

        with self.lock:
            for gateway_name in self.runtime.main_engine.get_all_gateway_names():
                gateway = self.runtime.main_engine.gateways.get(gateway_name)
                if gateway is None:
                    continue

                state: GatewayState = self._get_state_locked(gateway_name)
                connected: bool = _gateway_connected(gateway)

                if connected:
                    if not state.connected:
                        state.connected = True
                        if not state.explicit_disconnect:
                            state.desired = True
                        state.last_connected_at = _now_iso()
                        state.last_error = ""

                    state.next_reconnect_at = 0.0
                    state.reconnect_attempts = 0
                    continue

                if state.connected:
                    state.connected = False
                    state.last_disconnected_at = _now_iso()

                    if _is_paper_name(gateway_name):
                        notify_paper = True

                    if state.desired:
                        delay: float = max(
                            0.0,
                            float(self.runtime.config.gateway_reconnect_delay),
                        )
                        state.next_reconnect_at = now + delay

                if not state.desired or state.explicit_disconnect:
                    continue
                if self.runtime.trading_halted:
                    continue
                if now < state.next_reconnect_at:
                    continue

                self._reconnect_locked(gateway_name, gateway, state, now)

        if notify_paper:
            self.runtime.strategy_run_service.on_gateway_disconnected(
                PAPER_GATEWAY_NAME
            )

    def get_status(self) -> list[dict[str, Any]]:
        """
        Return the connection supervision state of every gateway.
        """
        now: float = time.monotonic()
        rows: list[dict[str, Any]] = []

        with self.lock:
            for gateway_name in self.runtime.main_engine.get_all_gateway_names():
                gateway = self.runtime.main_engine.gateways.get(gateway_name)
                state: GatewayState = self._get_state_locked(gateway_name)

                if gateway is not None:
                    state.connected = _gateway_connected(gateway)

                reconnecting: bool = bool(
                    state.desired and not state.connected
                )
                next_in: float = max(0.0, state.next_reconnect_at - now)

                rows.append({
                    "name": gateway_name,
                    "connected": state.connected,
                    "paper": _is_paper_name(gateway_name),
                    "desired": state.desired,
                    "reconnecting": reconnecting,
                    "reconnect_attempts": state.reconnect_attempts,
                    "reconnect_count": state.reconnect_count,
                    "last_connected_at": state.last_connected_at,
                    "last_disconnected_at": state.last_disconnected_at,
                    "last_reconnect_at": state.last_reconnect_at,
                    "next_reconnect_in": round(next_in, 1) if reconnecting else 0.0,
                    "last_error": state.last_error,
                })

        return rows

    def _get_state_locked(self, gateway_name: str) -> GatewayState:
        """
        Return or create the state of a gateway.
        """
        state: GatewayState | None = self.states.get(gateway_name)
        if state is None:
            state = GatewayState(gateway_name=gateway_name)
            self.states[gateway_name] = state
        return state

    def _reconnect_locked(
        self,
        gateway_name: str,
        gateway: BaseGateway,
        state: GatewayState,
        now: float
    ) -> None:
        """
        Re-issue the saved connection setting of a dropped gateway.
        """
        delay: float = max(0.0, self.runtime.config.gateway_reconnect_delay)
        max_delay: float = max(
            delay, self.runtime.config.gateway_reconnect_max_delay
        )

        state.reconnect_attempts += 1
        state.reconnect_count += 1
        state.last_reconnect_at = _now_iso()

        if delay > 0:
            backoff: float = min(
                delay * (2 ** (state.reconnect_attempts - 1)),
                max_delay,
            )
        else:
            backoff = 0.0

        state.next_reconnect_at = now + backoff

        try:
            setting: dict[str, Any] = load_saved_setting(gateway_name)
            self.runtime.main_engine.connect(setting, gateway_name)
        except Exception as e:
            state.last_error = str(e)
            self.runtime.main_engine.write_log(
                _("网关{}自动重连失败：{}").format(gateway_name, e),
                gateway_name,
            )
            return

        if _gateway_connected(gateway):
            state.connected = True
            state.last_connected_at = _now_iso()
            state.last_error = ""
            state.next_reconnect_at = 0.0
            state.reconnect_attempts = 0

    def _run(self) -> None:
        """
        Background monitor loop.
        """
        interval: float = max(
            0.05, float(self.runtime.config.gateway_monitor_interval)
        )

        while not self.stop_event.wait(interval):
            try:
                self.check_once()
            except Exception:
                continue
