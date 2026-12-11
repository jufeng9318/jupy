"""
Settings schemas of the web service.
"""

from typing import Any

from pydantic import BaseModel, Field


class SettingsEntry(BaseModel):
    """
    A single setting entry.
    """

    value: Any = None
    type: str = "str"


class SettingsUpdate(BaseModel):
    """
    Request of updating the global settings.
    """

    settings: dict[str, SettingsEntry] = Field(default_factory=dict)
