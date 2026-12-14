"""
Backtest schemas of the web service.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BacktestRequest(BaseModel):
    """
    Request of running a backtest.
    """

    strategy_name: str
    lab_path: str = ""
    lab_name: str = ""
    vt_symbols: list[str] = Field(default_factory=list)
    interval: str = "d"
    start: datetime
    end: datetime
    signal_name: str = ""
    setting: dict[str, Any] = Field(default_factory=dict)
    capital: int = 1_000_000
    risk_free: float = 0
    annual_days: int = 240
    benchmark_symbol: str = ""
    # Override the service wide time limit when greater than zero
    timeout: int = 0


class OptimizationRequest(BacktestRequest):
    """
    Request of running a parameter optimization.
    """

    target_name: str = "total_return"
    # Parameter name to the list of values to enumerate
    params: dict[str, list[Any]] = Field(default_factory=dict)
