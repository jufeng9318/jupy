"""
Common schemas of the web service.
"""

from typing import Any

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    """
    Error response of the web service.
    """

    detail: str


class ResultResponse(BaseModel):
    """
    Generic result response of the web service.
    """

    ok: bool = True
    message: str = ""
    data: Any = None
