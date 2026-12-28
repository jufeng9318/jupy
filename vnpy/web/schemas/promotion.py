"""
Promotion readiness schemas of the web service.
"""

from pydantic import BaseModel, Field


class PromotionCheckRequest(BaseModel):
    """
    Request of evaluating promotion readiness checks.
    """

    strategy_name: str = ""
    backtest_run_id: str
    candidate_run_id: str
    target: str = "paper"
    gateway_name: str = ""


class PromotionSettings(BaseModel):
    """
    Optional backtest metric thresholds of a user.
    """

    min_total_return: float | None = Field(default=None, ge=0)
    min_sharpe_ratio: float | None = Field(default=None, ge=0)
    max_drawdown_percent: float | None = Field(default=None, ge=0)


class PromotionRecordCreate(PromotionCheckRequest):
    """
    Request of persisting an immutable promotion acceptance record.
    """

    decision: str
    note: str = ""
    fingerprint: str
    override: bool = False
    override_reason: str = ""
