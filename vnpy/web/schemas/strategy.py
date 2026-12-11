"""
Strategy schemas of the web service.
"""

from typing import Any

from pydantic import BaseModel, Field


class StrategyCreate(BaseModel):
    """
    Request of creating a strategy.
    """

    name: str
    source: str = ""


class StrategyImport(BaseModel):
    """
    Request of importing a strategy.
    """

    name: str
    source: str


class SourceUpdate(BaseModel):
    """
    Request of updating the source code of a strategy.
    """

    source: str


class SourceCheck(BaseModel):
    """
    Request of checking the source code of a strategy.
    """

    source: str


class SettingUpdate(BaseModel):
    """
    Request of updating the default parameters of a strategy.
    """

    setting: dict[str, Any] = Field(default_factory=dict)
