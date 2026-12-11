"""
Error handling of the web service.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from vnpy.trader.locale import _


class ApiError(Exception):
    """
    Business error that is translated into a Chinese message.
    """

    def __init__(self, message: str, status_code: int = 400) -> None:
        """
        Constructor.
        """
        super().__init__(message)

        self.message: str = message
        self.status_code: int = status_code


def install_exception_handlers(app: FastAPI) -> None:
    """
    Register the exception handlers of the web service.
    """
    from vnpy.strategy_manager.engine import StrategyError

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        """
        Handle the business error.
        """
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message}
        )

    @app.exception_handler(StrategyError)
    async def handle_strategy_error(request: Request, exc: StrategyError) -> JSONResponse:
        """
        Handle the strategy manager error.
        """
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc)}
        )

    @app.exception_handler(ValueError)
    async def handle_value_error(request: Request, exc: ValueError) -> JSONResponse:
        """
        Handle the invalid argument error.
        """
        return JSONResponse(
            status_code=400,
            content={"detail": _("参数不合法：{}").format(str(exc))}
        )

    @app.exception_handler(Exception)
    async def handle_unknown_error(request: Request, exc: Exception) -> JSONResponse:
        """
        Handle the unexpected error.
        """
        return JSONResponse(
            status_code=500,
            content={"detail": _("服务器内部错误：{}").format(str(exc))}
        )


def error_response(message: str, status_code: int = 400) -> JSONResponse:
    """
    Build a JSON error response.
    """
    content: dict[str, Any] = {"detail": message}
    return JSONResponse(status_code=status_code, content=content)
