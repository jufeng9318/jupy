"""
Trading schemas of the web service.
"""

from typing import Any

from pydantic import BaseModel, Field


class OrderCreate(BaseModel):
    """
    Request of a new order.
    """

    symbol: str
    exchange: str
    direction: str
    type: str = "限价"
    volume: float
    price: float = 0
    offset: str = ""
    gateway_name: str
    confirm_token: str = ""


class CancelRequestModel(BaseModel):
    """
    Request of cancelling an order.
    """

    vt_orderid: str


class CancelAllRequest(BaseModel):
    """
    Request of cancelling all the active orders.
    """

    pass


class SubscribeRequestModel(BaseModel):
    """
    Request of subscribing the tick data of a contract.
    """

    symbol: str
    exchange: str
    gateway_name: str


class ClosePositionRequest(BaseModel):
    """
    Request of closing a position.
    """

    vt_symbol: str
    volume: float = Field(default=0, ge=0)


class ConnectRequest(BaseModel):
    """
    Request of connecting to a gateway.
    """

    gateway_name: str
    setting: dict = Field(default_factory=dict)
    confirm_token: str = ""


class LiveConfirmRequest(BaseModel):
    """
    Request of issuing a live trading confirmation token.
    """

    action: str
    gateway_name: str
    detail: dict[str, Any] = Field(default_factory=dict)


class PaperRuleRequest(BaseModel):
    """
    Request of configuring the trading rule of a paper contract.
    """

    vt_symbol: str
    price_limit: float | None = Field(default=None, ge=0)
    slippage: float | None = Field(default=None, ge=0)
    long_rate: float | None = Field(default=None, ge=0)
    short_rate: float | None = Field(default=None, ge=0)
    size: float | None = Field(default=None, gt=0)
    pricetick: float | None = Field(default=None, gt=0)


class DisconnectRequest(BaseModel):
    """
    Request of disconnecting from a gateway.
    """

    gateway_name: str


class PaperTickRequest(BaseModel):
    """
    Request of publishing a simulated tick to the paper gateway.
    """

    symbol: str
    exchange: str
    price: float = Field(gt=0)
    bid_price: float | None = None
    ask_price: float | None = None
    bid_volume: float = Field(default=0, ge=0)
    ask_volume: float = Field(default=0, ge=0)
    datetime: str | None = None


class PaperResetRequest(BaseModel):
    """
    Request of resetting the paper gateway ledger.
    """

    initial_capital: float | None = Field(default=None, gt=0)
