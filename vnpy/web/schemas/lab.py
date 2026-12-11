"""
Schemas of the alpha lab routes.
"""

from pydantic import BaseModel


class DownloadRequest(BaseModel):
    """
    Request of downloading the history bars from the datafeed service.
    """

    vt_symbol: str
    interval: str = "d"
    start: str
    end: str = ""
