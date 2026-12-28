"""
Strategy run schemas of the web service.
"""

from typing import Any

from pydantic import BaseModel, Field


class StrategyRunRisk(BaseModel):
    """
    Risk control limits of a strategy run.

    A limit of zero disables the corresponding check.
    """

    max_order_volume: float = Field(default=0.0, ge=0)
    max_position: float = Field(default=0.0, ge=0)
    max_daily_loss: float = Field(default=0.0, ge=0)
    max_orders_per_minute: int = Field(default=0, ge=0)


class StrategyRunCreate(BaseModel):
    """
    Request of creating a live strategy run on the paper gateway.
    """

    strategy_name: str
    vt_symbols: list[str] = Field(default_factory=list)
    interval: str = "1m"
    lab_name: str = "default"
    signal_name: str = ""
    setting: dict[str, Any] = Field(default_factory=dict)
    risk: StrategyRunRisk = Field(default_factory=StrategyRunRisk)
