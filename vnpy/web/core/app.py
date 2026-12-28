"""
Application factory of the web service.
"""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from vnpy.trader.locale import _

from .config import WebConfig, get_config
from .errors import install_exception_handlers
from .runtime import Runtime, set_runtime


# The directory holding the built frontend
STATIC_DIR: Path = Path(__file__).parent.parent.joinpath("static")
DIST_DIR: Path = STATIC_DIR.joinpath("dist")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Manage the lifecycle of the web service.
    """
    runtime: Runtime | None = getattr(app.state, "runtime", None)

    if runtime is None:
        runtime = Runtime()
        app.state.runtime = runtime

    set_runtime(runtime)
    runtime.start()

    try:
        yield
    finally:
        runtime.close()
        set_runtime(None)


def create_app(config: WebConfig | None = None) -> FastAPI:
    """
    Create the fastapi application of the web service.
    """
    from ..routers import (
        auth_router,
        backtest_router,
        lab_router,
        promotion_router,
        settings_router,
        strategy_router,
        strategy_run_router,
        trading_router,
        ws_router
    )

    app: FastAPI = FastAPI(
        title="VeighNa Web",
        description="VeighNa 量化交易平台的 Web 接口",
        version="1.0.0",
        lifespan=lifespan
    )
    app.state.config = config or get_config()
    app.state.runtime = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    install_exception_handlers(app)

    app.include_router(auth_router.router)
    app.include_router(trading_router.router)
    app.include_router(strategy_router.router)
    app.include_router(strategy_run_router.router)
    app.include_router(backtest_router.router)
    app.include_router(promotion_router.router)
    app.include_router(lab_router.router)
    app.include_router(settings_router.router)
    app.include_router(ws_router.router)

    # The AI assistant is optional, so it is only mounted when its
    # dependencies are installed
    try:
        from ..ai.routers import ai_router, support_router

        app.include_router(ai_router.router)
        app.include_router(support_router.router)
    except ImportError:
        pass

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        """
        Health check of the web service.
        """
        return {
            "status": "ok",
            "message": _("服务运行正常"),
        }

    @app.get("/api/about")
    async def about() -> dict[str, Any]:
        """
        Return the version information of the platform.
        """
        import platform as platform_module
        from importlib import metadata

        import vnpy

        return {
            "vnpy_version": vnpy.__version__,
            "python_version": platform_module.python_version(),
            "fastapi_version": metadata.version("fastapi"),
        }

    if DIST_DIR.exists():
        app.mount("/assets", StaticFiles(directory=DIST_DIR.joinpath("assets")), name="assets")

        @app.get("/{full_path:path}")
        async def spa(full_path: str) -> Any:
            """
            Serve the single page application.
            """
            candidate: Path = DIST_DIR.joinpath(full_path)

            if full_path and candidate.is_file():
                return FileResponse(candidate)

            return FileResponse(DIST_DIR.joinpath("index.html"))
    else:
        @app.get("/")
        async def index() -> JSONResponse:
            """
            Report that the frontend has not been built.
            """
            return JSONResponse(
                status_code=200,
                content={
                    "detail": _("前端资源未构建，请在 web 目录执行 npm run build")
                }
            )

    return app
