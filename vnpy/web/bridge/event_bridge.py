"""
Bridge between the event engine thread and the asyncio web service.

The event engine runs in its own thread, while the web service runs in
the asyncio loop of uvicorn. Events are therefore forwarded through
``loop.call_soon_threadsafe``.

High frequency events are throttled on the asyncio side, so that a busy
market does not flood the websocket connections.
"""

import asyncio
from typing import Any

from vnpy.event import Event, EventEngine

from .bar_bridge import BarBridge
from .hub import EventHub
from .payloads import get_channel, get_row_key, get_vt_symbol, to_payload


# Channels that are throttled before being delivered
TICK_CHANNEL: str = "tick"
LOG_CHANNEL: str = "log"


class EventBridge:
    """
    Forward the events of the event engine to the websocket subscribers.
    """

    def __init__(
        self,
        hub: EventHub,
        tick_interval: float = 0.1,
        log_interval: float = 0.2,
        log_batch_size: int = 20
    ) -> None:
        """
        Constructor.
        """
        self.hub: EventHub = hub

        self.tick_interval: float = tick_interval
        self.log_interval: float = log_interval
        self.log_batch_size: int = log_batch_size

        self.loop: asyncio.AbstractEventLoop | None = None
        self.event_engine: EventEngine | None = None

        # The generator of the realtime candle series
        self.bar_bridge: BarBridge = BarBridge(hub)

        # Latest tick of each symbol, flushed by the ticker task
        self.pending_ticks: dict[str, dict[str, Any]] = {}
        self.pending_logs: list[dict[str, Any]] = []

        self._flush_task: asyncio.Task | None = None

    def start(self, loop: asyncio.AbstractEventLoop, event_engine: EventEngine) -> None:
        """
        Start forwarding the events of the event engine.
        """
        self.loop = loop
        self.event_engine = event_engine

        event_engine.register_general(self.on_event)

        self._flush_task = loop.create_task(self.flush_loop())

    def stop(self) -> None:
        """
        Stop forwarding the events.
        """
        if self.event_engine:
            self.event_engine.unregister_general(self.on_event)
            self.event_engine = None

        if self._flush_task:
            self._flush_task.cancel()
            self._flush_task = None

    def on_event(self, event: Event) -> None:
        """
        Handle an event, running in the event engine thread.
        """
        if not self.loop:
            return

        channel: str = get_channel(event.type)

        if channel == TICK_CHANNEL:
            vt_symbol: str = get_vt_symbol(event.data)
            payload: dict[str, Any] = to_payload(event.data)

            # The bars are generated from every tick, so they are built
            # before the ticks are throttled
            self.bar_bridge.on_tick(event.data)

            self.loop.call_soon_threadsafe(self.queue_tick, vt_symbol, payload)
            return

        if channel == LOG_CHANNEL:
            log_payload: dict[str, Any] = to_payload(event.data)
            self.loop.call_soon_threadsafe(self.queue_log, log_payload)
            return

        symbol: str = get_vt_symbol(event.data)
        data: dict[str, Any] = to_payload(event.data)
        key: str = get_row_key(channel, data, symbol)

        self.loop.call_soon_threadsafe(self.hub.dispatch, channel, symbol, data, key)

    def queue_tick(self, vt_symbol: str, payload: dict[str, Any]) -> None:
        """
        Queue the latest tick of a symbol.
        """
        self.pending_ticks[vt_symbol] = payload

    def queue_log(self, payload: dict[str, Any]) -> None:
        """
        Queue a log message.
        """
        self.pending_logs.append(payload)

    async def flush_loop(self) -> None:
        """
        Flush the throttled events to the subscribers.
        """
        while True:
            await asyncio.sleep(self.tick_interval)

            await self.flush_ticks()
            await self.flush_logs()

    async def flush_ticks(self) -> None:
        """
        Deliver the pending ticks.
        """
        if not self.pending_ticks:
            return

        ticks: dict[str, dict[str, Any]] = self.pending_ticks
        self.pending_ticks = {}

        for vt_symbol, payload in ticks.items():
            self.hub.dispatch(TICK_CHANNEL, vt_symbol, payload)

    async def flush_logs(self) -> None:
        """
        Deliver the pending log messages in batches.
        """
        if not self.pending_logs:
            return

        logs: list[dict[str, Any]] = self.pending_logs
        self.pending_logs = []

        for i in range(0, len(logs), self.log_batch_size):
            batch: list[dict[str, Any]] = logs[i:i + self.log_batch_size]
            self.hub.broadcast({"type": "log_batch", "rows": batch})
