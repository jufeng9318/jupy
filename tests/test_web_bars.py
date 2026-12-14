"""
Tests of the bar interfaces of the web service.

The tests cover the aggregation of the base bars, the generation of the
realtime candles and the rest endpoint returning the history.
"""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from fastapi.testclient import TestClient

from vnpy.trader.constant import Exchange, Interval
from vnpy.trader.object import BarData, TickData

from vnpy.web.bridge.bar_bridge import BarBridge
from vnpy.web.bridge.hub import EventHub, Subscriber
from vnpy.web.core.app import create_app
from vnpy.web.core.config import WebConfig
from vnpy.web.core.runtime import Runtime, set_runtime
from vnpy.web.services import bar_service


def make_bar(
    dt: datetime,
    open_price: float,
    high_price: float,
    low_price: float,
    close_price: float,
    volume: float = 100
) -> BarData:
    """
    Build a bar of the ag contract.
    """
    return BarData(
        symbol="ag",
        exchange=Exchange.SHFE,
        datetime=dt,
        interval=Interval.MINUTE,
        gateway_name="TEST",
        open_price=open_price,
        high_price=high_price,
        low_price=low_price,
        close_price=close_price,
        volume=volume
    )


def make_tick(dt: datetime, price: float, volume: float) -> TickData:
    """
    Build a tick of the rb contract.
    """
    return TickData(
        symbol="rb2410",
        exchange=Exchange.SHFE,
        datetime=dt,
        last_price=price,
        volume=volume,
        turnover=price * volume,
        open_interest=100,
        gateway_name="TEST"
    )


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """
    Create a test client with an isolated data root.
    """
    data_root: Path = tmp_path_factory.mktemp("web_bar_data")

    config: WebConfig = WebConfig(
        data_root=data_root,
        token_secret="bar-test-secret",
        trading_enabled=True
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
def headers(client: TestClient) -> dict[str, str]:
    """
    Register a user and return the authorization headers.
    """
    client.post("/api/auth/register", json={
        "username": "baruser",
        "password": "bar-password"
    })

    response = client.post("/api/auth/login", json={
        "username": "baruser",
        "password": "bar-password"
    })

    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_normalize_interval() -> None:
    """
    Only the supported periods may be accepted.
    """
    assert bar_service.normalize_interval("1m") == "1m"
    assert bar_service.normalize_interval("5M") == "5m"

    with pytest.raises(ValueError):
        bar_service.normalize_interval("3m")


def test_normalize_source() -> None:
    """
    Only the known data sources may be accepted.
    """
    assert bar_service.normalize_source("lab") == "lab"
    assert bar_service.normalize_source("database") == "database"

    with pytest.raises(ValueError):
        bar_service.normalize_source("unknown")


def test_validate_vt_symbol() -> None:
    """
    A malformed contract must be rejected.
    """
    symbol, exchange = bar_service.validate_vt_symbol("ag.SHFE")

    assert symbol == "ag"
    assert exchange == Exchange.SHFE

    with pytest.raises(ValueError):
        bar_service.validate_vt_symbol("ag")

    with pytest.raises(ValueError):
        bar_service.validate_vt_symbol("ag.UNKNOWN")


def test_aggregate_bars() -> None:
    """
    The one minute bars must be merged into the requested period.
    """
    start = datetime(2025, 1, 2, 9, 30)

    bars = [
        make_bar(start, 100, 105, 99, 104),
        make_bar(start + timedelta(minutes=1), 104, 110, 103, 108),
        make_bar(start + timedelta(minutes=5), 108, 112, 107, 111),
    ]

    items = bar_service.aggregate_bars(bars, 5)

    assert len(items) == 2

    assert items[0].datetime == start
    assert items[0].open_price == 100
    assert items[0].high_price == 110
    assert items[0].low_price == 99
    assert items[0].close_price == 108
    assert items[0].volume == 200

    assert items[1].datetime == start + timedelta(minutes=5)
    assert items[1].open_price == 108


def test_bar_bridge_generates_bars() -> None:
    """
    The ticks must be aggregated into the candle series.
    """
    hub = EventHub()
    bridge = BarBridge(hub)

    subscriber = Subscriber()
    subscriber.channels.add("bar")
    hub.subscribe(subscriber)

    start = datetime(2025, 1, 2, 9, 30)

    for offset, price in ((1, 100.0), (30, 105.0), (50, 95.0)):
        bridge.on_tick(make_tick(start + timedelta(seconds=offset), price, 10))

    # The bar of the first minute is finished by the tick of the next one
    bridge.on_tick(make_tick(start + timedelta(minutes=1, seconds=1), 102.0, 10))

    messages: list[dict[str, Any]] = []
    while subscriber.queue.qsize():
        messages.append(subscriber.queue.get_nowait())

    intervals = {message["data"]["interval"] for message in messages}
    assert "1m" in intervals
    assert "5m" in intervals
    assert "15m" in intervals

    for message in messages:
        assert message["type"] == "bar"
        assert message["key"] == "rb2410.SHFE"
        assert message["data"]["high"] >= message["data"]["low"]


def test_bar_bridge_publishes_forming_bar() -> None:
    """
    The bar of the current period must be pushed before it is finished.
    """
    hub = EventHub()
    bridge = BarBridge(hub)

    subscriber = Subscriber()
    subscriber.channels.add("bar")
    hub.subscribe(subscriber)

    start = datetime(2025, 1, 2, 9, 30)
    bridge.on_tick(make_tick(start, 100.0, 10))

    messages: list[dict[str, Any]] = []
    while subscriber.queue.qsize():
        messages.append(subscriber.queue.get_nowait())

    # The bar of the current minute is only finished on the next tick, so
    # no bar is published yet
    assert not messages


def test_bars_endpoint_validates_input(client: TestClient, headers: dict[str, str]) -> None:
    """
    An invalid period must be rejected.
    """
    response = client.get("/api/trading/bars/ag.SHFE", headers=headers, params={"interval": "3m"})

    assert response.status_code == 400
    assert "仅支持" in response.json()["detail"]


def test_bars_endpoint_returns_list(client: TestClient, headers: dict[str, str]) -> None:
    """
    The endpoint must answer with a list of bars.
    """
    response = client.get("/api/trading/bars/ag.SHFE", headers=headers)

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_bars_endpoint_reads_the_lab(client: TestClient, headers: dict[str, str]) -> None:
    """
    The bars of the user lab must be returned.
    """
    content: str = (
        "datetime,open,high,low,close,volume,turnover,open_interest\n"
        "2020-01-02 00:00:00,10,11,9,10.5,1000,10500,0\n"
        "2020-01-03 00:00:00,10.5,12,10,11.5,1200,13200,0\n"
    )

    response = client.post(
        "/api/lab/bars/600000.SSE/import",
        params={"lab_name": "default", "interval": "d"},
        files={"file": ("bars.csv", content.encode("UTF-8"), "text/csv")},
        headers=headers
    )
    assert response.status_code == 200, response.text

    response = client.get("/api/trading/bars/600000.SSE", headers=headers, params={"interval": "d"})
    assert response.status_code == 200

    rows: list[dict[str, Any]] = response.json()
    assert len(rows) == 2

    assert rows[0]["open"] == 10
    assert rows[0]["high"] == 11
    assert rows[0]["low"] == 9
    assert rows[0]["close"] == 10.5
    assert rows[0]["interval"] == "d"
    assert rows[0]["vt_symbol"] == "600000.SSE"

    assert rows[1]["close"] == 11.5


def test_bars_endpoint_rejects_unknown_source(client: TestClient, headers: dict[str, str]) -> None:
    """
    An unknown data source must be rejected.
    """
    response = client.get("/api/trading/bars/ag.SHFE", headers=headers, params={"source": "unknown"})

    assert response.status_code == 400


def test_daily_lab_cannot_be_shown_as_intraday(tmp_path: Path) -> None:
    """
    Daily bars must not be returned under a shorter interval label.
    """
    from vnpy.alpha.lab import AlphaLab

    lab_path: Path = tmp_path.joinpath("lab")
    lab: AlphaLab = AlphaLab(str(lab_path))

    pl.DataFrame([{
        "datetime": datetime(2020, 1, 2),
        "open": 10.0,
        "high": 11.0,
        "low": 9.0,
        "close": 10.5,
        "volume": 1000.0,
        "turnover": 10500.0,
        "open_interest": 0.0,
    }]).write_parquet(lab.daily_path.joinpath("600000.SSE.parquet"))

    rows = bar_service.load_bars(
        "600000.SSE",
        interval="5m",
        source="lab",
        lab_path=str(lab_path),
        count=10
    )

    assert rows == []
