"""
Trading schemas of the web service.
"""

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


class DisconnectRequest(BaseModel):
    """
    Request of disconnecting from a gateway.
    """

    gateway_name: str
