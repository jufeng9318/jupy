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
    lab_path: str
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


class OptimizationParameter(BaseModel):
    """
    A single parameter of the optimization.
    """

    name: str
    start: float
    end: float | None = None
    step: float | None = None


class OptimizationRequest(BacktestRequest):
    """
    Request of running a parameter optimization.
    """

    target_name: str = "total_return"
    parameters: list[OptimizationParameter] = Field(default_factory=list)
    use_ga: bool = False
    max_workers: int | None = None
