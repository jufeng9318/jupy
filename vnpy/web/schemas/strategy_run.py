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


class StrategyRunFromBacktestRequest(BaseModel):
    """
    Request of creating a strategy run from a backtest record.
    """

    backtest_run_id: str
    setting: dict[str, Any] | None = None
    risk: StrategyRunRisk = Field(default_factory=StrategyRunRisk)
    ignore_source_mismatch: bool = False


class StrategyRunConfigUpdate(BaseModel):
    """
    Request of updating the configuration of a created run.
    """

    vt_symbols: list[str] | None = None
    interval: str | None = None
    lab_name: str | None = None
    signal_name: str | None = None
    setting: dict[str, Any] | None = None
    risk: StrategyRunRisk | None = None


class StrategyRunCloneRequest(StrategyRunConfigUpdate):
    """
    Request of cloning the configuration of a run.
    """


class StrategyRunStartRequest(BaseModel):
    """
    Request of starting a run with optional restart confirmation.
    """

    confirm_restart: bool = False
