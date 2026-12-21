"""
Subscriber registry of the web service.

Each websocket connection owns a subscriber holding the channels and
symbols it is interested in, plus a queue used to deliver the events.
"""

import asyncio
from collections import defaultdict
from typing import Any


# Maximum number of pending messages of a single subscriber
QUEUE_MAXSIZE: int = 1000


class Subscriber:
    """
    A single websocket subscriber.
    """

    def __init__(
        self,
        queue_maxsize: int = QUEUE_MAXSIZE,
        user_id: str = ""
    ) -> None:
        """
        Constructor.
        """
        self.channels: set[str] = set()
        self.symbols: set[str] = set()
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=queue_maxsize)
        self.dropped: int = 0
        # The owner of the subscriber, used to deliver the messages that
        # only one user may receive
        self.user_id: str = user_id

    def matches(self, channel: str, vt_symbol: str) -> bool:
        """
        Check whether the subscriber wants the given event.
        """
        if channel not in self.channels:
            return False

        if not self.symbols:
            return True

        return vt_symbol in self.symbols

    def put(self, message: dict[str, Any]) -> None:
        """
        Queue a message, dropping the oldest one when the queue is full.
        """
        if self.queue.full():
            try:
                self.queue.get_nowait()
                self.dropped += 1
            except asyncio.QueueEmpty:
                pass

        self.queue.put_nowait(message)


class EventHub:
    """
    Registry of the subscribers of the web service.
    """

    def __init__(self) -> None:
        """
        Constructor.
        """
        self.subscribers: dict[int, Subscriber] = {}
        self._next_id: int = 1

    def subscribe(self, subscriber: Subscriber) -> int:
        """
        Register a subscriber and return its id.
        """
        subscriber_id: int = self._next_id
        self._next_id += 1

        self.subscribers[subscriber_id] = subscriber
        return subscriber_id

    def unsubscribe(self, subscriber_id: int) -> None:
        """
        Remove a subscriber.
        """
        self.subscribers.pop(subscriber_id, None)

    def update_subscription(
        self,
        subscriber: Subscriber,
        channels: list[str],
        symbols: list[str],
        subscribe: bool
    ) -> None:
        """
        Add or remove the channels and symbols of a subscriber.
        """
        if subscribe:
            subscriber.channels.update(channels)
            subscriber.symbols.update(symbols)
        else:
            subscriber.channels.difference_update(channels)

            if symbols:
                subscriber.symbols.difference_update(symbols)
            elif channels:
                subscriber.symbols.clear()

    def dispatch(
        self,
        channel: str,
        vt_symbol: str,
        payload: dict[str, Any],
        key: str | None = None
    ) -> None:
        """
        Deliver a payload to every interested subscriber.

        ``vt_symbol`` is used for subscription filtering. ``key`` is the
        primary key of the monitoring table and may differ from the
        contract code for orders, trades and similar channels.
        """
        if not self.subscribers:
            return

        message_key: str = key if key is not None else vt_symbol

        for subscriber in list(self.subscribers.values()):
            if subscriber.matches(channel, vt_symbol):
                subscriber.put({
                    "type": channel,
                    "key": message_key,
                    "data": payload
                })

    def broadcast(self, message: dict[str, Any]) -> None:
        """
        Deliver a message to every subscriber.
        """
        for subscriber in list(self.subscribers.values()):
            subscriber.put(message)

    def broadcast_to_user(self, user_id: str, message: dict[str, Any]) -> None:
        """
        Deliver a message to the subscribers of a single user.

        The messages of the AI assistant carry the content of a
        conversation, so they must never reach another user.
        """
        if not self.subscribers or not user_id:
            return

        for subscriber in list(self.subscribers.values()):
            if subscriber.user_id == user_id:
                subscriber.put(message)

    def channel_counts(self) -> dict[str, int]:
        """
        Return the number of subscribers of each channel.
        """
        counts: defaultdict[str, int] = defaultdict(int)

        for subscriber in self.subscribers.values():
            for channel in subscriber.channels:
                counts[channel] += 1

        return dict(counts)
