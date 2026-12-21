"""
Websocket routes of the web service.

Each connection owns a subscriber holding the channels and symbols it
is interested in. The server sends a snapshot right after the
subscription, and the incremental events afterwards.
"""

import asyncio
import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core.config import get_config
from ..core.runtime import get_runtime
from ..bridge.hub import Subscriber
from ..security.deps import get_ws_user


router: APIRouter = APIRouter(tags=["ws"])


# The channels that the frontend may subscribe
VALID_CHANNELS: set[str] = {
    "tick",
    "log",
    "trade",
    "order",
    "position",
    "account",
    "quote",
    "contract",
    "bar",
    "ai",
}


def build_snapshot(channel: str, rows: list[dict[str, Any]], data_key: str) -> dict[str, Any]:
    """
    Build a snapshot message of a channel.
    """
    return {
        "type": "snapshot",
        "channel": channel,
        "data_key": data_key,
        "rows": rows,
    }


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = "") -> None:
    """
    Handle a websocket connection of the web service.
    """
    if not token:
        await websocket.close(code=1008)
        return

    try:
        user_id: str = get_ws_user(token)
    except Exception:
        await websocket.close(code=1008)
        return

    await websocket.accept()

    runtime = get_runtime()
    config = get_config()

    subscriber: Subscriber = Subscriber(
        queue_maxsize=config.queue_maxsize,
        user_id=user_id
    )
    subscriber_id: int = runtime.hub.subscribe(subscriber)

    async def send_loop() -> None:
        """
        Forward the queued events to the client.
        """
        while True:
            message: dict[str, Any] = await subscriber.queue.get()
            await websocket.send_text(json.dumps(message, ensure_ascii=False))

    async def heartbeat_loop() -> None:
        """
        Keep the connection alive.
        """
        while True:
            await asyncio.sleep(config.heartbeat_interval)
            await websocket.send_text(json.dumps({"type": "ping"}, ensure_ascii=False))

    send_task: asyncio.Task = asyncio.create_task(send_loop())
    heartbeat_task: asyncio.Task = asyncio.create_task(heartbeat_loop())

    try:
        await websocket.send_text(json.dumps({
            "type": "hello",
            "user_id": user_id,
        }, ensure_ascii=False))

        while True:
            raw: str = await websocket.receive_text()
            await handle_message(websocket, subscriber, raw)
    except WebSocketDisconnect:
        pass
    finally:
        send_task.cancel()
        heartbeat_task.cancel()
        runtime.hub.unsubscribe(subscriber_id)


async def handle_message(
    websocket: WebSocket,
    subscriber: Subscriber,
    raw: str
) -> None:
    """
    Handle a message sent by the client.
    """
    try:
        message: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError:
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": "消息格式不正确"
        }, ensure_ascii=False))
        return

    op: str = str(message.get("op", ""))

    if op == "ping":
        await websocket.send_text(json.dumps({
            "type": "pong",
            "ts": message.get("ts", 0)
        }, ensure_ascii=False))
        return

    if op not in {"subscribe", "unsubscribe"}:
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": f"不支持的操作：{op}"
        }, ensure_ascii=False))
        return

    channels: list[str] = [str(c) for c in message.get("channels", [])]
    symbols: list[str] = [str(s) for s in message.get("symbols", [])]

    invalid: list[str] = [c for c in channels if c not in VALID_CHANNELS]
    if invalid:
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": f"无效的通道：{', '.join(invalid)}"
        }, ensure_ascii=False))
        return

    runtime = get_runtime()
    runtime.hub.update_subscription(
        subscriber, channels, symbols, subscribe=(op == "subscribe")
    )

    if op == "subscribe":
        await send_snapshots(websocket, channels)


async def send_snapshots(websocket: WebSocket, channels: list[str]) -> None:
    """
    Send the current snapshot of the subscribed channels.
    """
    from ..schemas.columns import get_data_key

    runtime = get_runtime()

    for channel in channels:
        if channel == "log":
            continue

        rows: list[dict[str, Any]] = runtime.snapshot(channel)
        message: dict[str, Any] = build_snapshot(channel, rows, get_data_key(channel))

        await websocket.send_text(json.dumps(message, ensure_ascii=False))
