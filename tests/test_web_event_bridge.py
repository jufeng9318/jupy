"""
Tests of the websocket interface and the event bridge of the web service.
"""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vnpy.event import Event, EventEngine
from vnpy.trader.constant import Exchange
from vnpy.trader.event import EVENT_ORDER, EVENT_TICK
from vnpy.trader.object import OrderData, TickData

from vnpy.web.bridge.event_bridge import EventBridge
from vnpy.web.bridge.hub import EventHub, Subscriber
from vnpy.web.bridge.payloads import get_channel, get_row_key, to_payload
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """
    Create a test client with an isolated data root.
    """
    data_root: Path = tmp_path_factory.mktemp("web_ws_data")

    config: WebConfig = WebConfig(
        data_root=data_root,
        token_secret="ws-test-secret"
    )

    runtime: Runtime = Runtime(config)
    set_runtime(runtime)

    app = create_app(config)
    app.state.runtime = runtime

    with TestClient(app) as test_client:
        yield test_client

    runtime.close()
    set_runtime(None)


@pytest.fixture(scope="module")
def token(client: TestClient) -> str:
    """
    Register and log in a test user.
    """
    client.post("/api/auth/register", json={
        "username": "wsuser",
        "password": "ws-password"
    })
    response = client.post("/api/auth/login", json={
        "username": "wsuser",
        "password": "ws-password"
    })

    return response.json()["token"]


def test_channel_mapping() -> None:
    """
    The event types must be mapped to the channel names.
    """
    assert get_channel(EVENT_TICK) == "tick"
    assert get_channel(EVENT_ORDER) == "order"


def test_payload_conversion() -> None:
    """
    A tick must be converted into a json payload with its primary key.
    """
    tick: TickData = TickData(
        symbol="rb2410",
        exchange=Exchange.SHFE,
        datetime=datetime(2024, 1, 1),
        last_price=3200.0,
        gateway_name="TEST"
    )

    payload: dict[str, Any] = to_payload(tick)

    assert payload["vt_symbol"] == "rb2410.SHFE"
    assert payload["last_price"] == 3200.0
    assert payload["exchange"] == "SHFE"

    json.dumps(payload)


def test_subscriber_matching() -> None:
    """
    The subscriber must only receive the events it asked for.
    """
    subscriber: Subscriber = Subscriber()

    assert not subscriber.matches("tick", "rb2410.SHFE")

    subscriber.channels.add("tick")
    assert subscriber.matches("tick", "rb2410.SHFE")

    subscriber.symbols.add("rb2410.SHFE")
    assert subscriber.matches("tick", "rb2410.SHFE")
    assert not subscriber.matches("tick", "cu2410.SHFE")
    assert not subscriber.matches("order", "rb2410.SHFE")


def test_hub_dispatch_and_unsubscribe() -> None:
    """
    The hub must deliver the events to the interested subscribers only.
    """
    hub: EventHub = EventHub()

    subscriber: Subscriber = Subscriber()
    subscriber.channels.add("tick")

    subscriber_id: int = hub.subscribe(subscriber)

    hub.dispatch("tick", "rb2410.SHFE", {"last_price": 1})

    assert subscriber.queue.qsize() == 1

    message: dict[str, Any] = subscriber.queue.get_nowait()
    assert message["type"] == "tick"
    assert message["key"] == "rb2410.SHFE"

    hub.unsubscribe(subscriber_id)
    hub.dispatch("tick", "rb2410.SHFE", {"last_price": 2})

    assert subscriber.queue.qsize() == 0


def test_get_row_key_uses_channel_primary_key() -> None:
    """
    Orders and trades must keep their own identifiers.
    """
    order_payload: dict[str, Any] = {
        "vt_symbol": "600000.SSE",
        "vt_orderid": "SIM.1",
    }
    trade_payload: dict[str, Any] = {
        "vt_symbol": "600000.SSE",
        "vt_tradeid": "SIM.9",
    }

    assert get_row_key("order", order_payload, "600000.SSE") == "SIM.1"
    assert get_row_key("trade", trade_payload, "600000.SSE") == "SIM.9"
    assert get_row_key("tick", {"vt_symbol": "600000.SSE"}, "600000.SSE") == "600000.SSE"


def test_event_bridge_keeps_distinct_order_keys() -> None:
    """
    Two orders of the same contract must not share the websocket key.
    """
    async def run() -> None:
        hub: EventHub = EventHub()
        bridge: EventBridge = EventBridge(hub)

        subscriber: Subscriber = Subscriber()
        subscriber.channels.add("order")
        hub.subscribe(subscriber)

        bridge.loop = asyncio.get_running_loop()

        for orderid in ("1", "2"):
            order = OrderData(
                symbol="600000",
                exchange=Exchange.SSE,
                orderid=orderid,
                gateway_name="SIM"
            )
            bridge.on_event(Event(EVENT_ORDER, order))

        keys: list[str] = []
        for _ in range(2):
            message = await asyncio.wait_for(subscriber.queue.get(), timeout=2)
            keys.append(str(message["key"]))

        assert keys == ["SIM.1", "SIM.2"]

    asyncio.run(run())


def test_subscriber_queue_drops_oldest() -> None:
    """
    A slow client must not block the producer.
    """
    subscriber: Subscriber = Subscriber(queue_maxsize=2)

    for i in range(5):
        subscriber.put({"value": i})

    assert subscriber.queue.qsize() == 2
    assert subscriber.dropped == 3

    first: dict[str, Any] = subscriber.queue.get_nowait()
    assert first["value"] == 3


def test_event_bridge_forwards_events() -> None:
    """
    An event pushed into the event engine must reach the subscribers.
    """
    async def run() -> None:
        hub: EventHub = EventHub()
        bridge: EventBridge = EventBridge(hub)

        subscriber: Subscriber = Subscriber()
        subscriber.channels.add("tick")
        hub.subscribe(subscriber)

        event_engine: EventEngine = EventEngine()
        event_engine.start()
        bridge.start(asyncio.get_running_loop(), event_engine)

        tick: TickData = TickData(
            symbol="rb2410",
            exchange=Exchange.SHFE,
            datetime=datetime(2024, 1, 1),
            last_price=3300.0,
            gateway_name="TEST"
        )

        event_engine.put(Event(EVENT_TICK, tick))

        # Wait for the event to be forwarded through the thread safe call
        for _ in range(50):
            await asyncio.sleep(0.02)

            if subscriber.queue.qsize():
                break

        assert subscriber.queue.qsize() >= 1

        message: dict[str, Any] = subscriber.queue.get_nowait()
        assert message["type"] == "tick"
        assert message["data"]["last_price"] == 3300.0

        bridge.stop()
        event_engine.stop()

    asyncio.run(run())


def test_websocket_requires_token(client: TestClient) -> None:
    """
    A websocket connection without a token must be rejected.
    """
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass


def test_websocket_subscribe_and_snapshot(client: TestClient, token: str) -> None:
    """
    A subscription must be answered with a snapshot.
    """
    with client.websocket_connect(f"/ws?token={token}") as websocket:
        hello: dict[str, Any] = json.loads(websocket.receive_text())
        assert hello["type"] == "hello"

        websocket.send_text(json.dumps({
            "op": "subscribe",
            "channels": ["order"],
            "symbols": []
        }))

        message: dict[str, Any] = json.loads(websocket.receive_text())

        assert message["type"] == "snapshot"
        assert message["channel"] == "order"
        assert message["data_key"] == "vt_orderid"
        assert isinstance(message["rows"], list)


def test_websocket_ping_pong(client: TestClient, token: str) -> None:
    """
    A ping must be answered with a pong.
    """
    with client.websocket_connect(f"/ws?token={token}") as websocket:
        json.loads(websocket.receive_text())

        websocket.send_text(json.dumps({"op": "ping", "ts": 12345}))

        message: dict[str, Any] = json.loads(websocket.receive_text())

        assert message["type"] == "pong"
        assert message["ts"] == 12345


def test_websocket_rejects_invalid_channel(client: TestClient, token: str) -> None:
    """
    An unknown channel must be rejected with an error message.
    """
    with client.websocket_connect(f"/ws?token={token}") as websocket:
        json.loads(websocket.receive_text())

        websocket.send_text(json.dumps({
            "op": "subscribe",
            "channels": ["unknown_channel"]
        }))

        message: dict[str, Any] = json.loads(websocket.receive_text())

        assert message["type"] == "error"
        assert "unknown_channel" in message["message"]
