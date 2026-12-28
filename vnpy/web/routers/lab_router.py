"""
Alpha lab routes of the web service.
"""

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel

from ..core.paths import get_shared_lab_path, get_user_lab_path
from ..security.deps import get_current_user, require_operator
from ..services import lab_service
from ..schemas.lab import DownloadRequest


router: APIRouter = APIRouter(prefix="/api/lab", tags=["lab"])


class ContractSettingRequest(BaseModel):
    """
    Request of saving the contract settings.
    """

    vt_symbol: str
    long_rate: float = 0
    short_rate: float = 0
    size: float = 1
    pricetick: float = 0.01
    price_limit: float | None = None
    slippage: float | None = None


def resolve_lab_path(user_id: str, lab_name: str = "default") -> str:
    """
    Return the lab path of the current user.
    """
    try:
        return str(get_user_lab_path(user_id, lab_name))
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


def handle_lab_error(error: Exception) -> HTTPException:
    """
    Convert a lab error into a http error.
    """
    if isinstance(error, FileNotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error)
        )

    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=str(error)
    )


@router.get("/signals")
def list_signals(
    lab_name: str = "default",
    user_id: str = Depends(get_current_user)
) -> list[str]:
    """
    Return the names of the saved signals.
    """
    return lab_service.list_signals(resolve_lab_path(user_id, lab_name))


@router.get("/overview")
def list_overview(
    lab_name: str = "default",
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the row count and time range of every stored bar file.
    """
    return lab_service.list_overview(resolve_lab_path(user_id, lab_name))


@router.get("/bars")
def list_bars(
    lab_name: str = "default",
    interval: str = "d",
    user_id: str = Depends(get_current_user)
) -> list[str]:
    """
    Return the contracts having bar data in the lab.
    """
    try:
        return lab_service.list_bars(resolve_lab_path(user_id, lab_name), interval)
    except ValueError as e:
        raise handle_lab_error(e) from e


@router.get("/bars/{vt_symbol}")
def load_bars(
    vt_symbol: str,
    lab_name: str = "default",
    interval: str = "d",
    start: str = "",
    end: str = "",
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the bar data of a contract.
    """
    try:
        return lab_service.load_bars(
            resolve_lab_path(user_id, lab_name), vt_symbol, interval, start, end
        )
    except ValueError as e:
        raise handle_lab_error(e) from e


@router.get("/bars/{vt_symbol}/export")
def export_bars(
    vt_symbol: str,
    lab_name: str = "default",
    interval: str = "d",
    user_id: str = Depends(get_current_user)
) -> Response:
    """
    Export the bars of a contract into a csv file.
    """
    try:
        content: str = lab_service.export_bars_csv(
            resolve_lab_path(user_id, lab_name), vt_symbol, interval
        )
    except (ValueError, FileNotFoundError) as e:
        raise handle_lab_error(e) from e

    filename: str = f"{vt_symbol}_{interval}.csv"

    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.post("/bars/{vt_symbol}/import")
async def import_bars(
    vt_symbol: str,
    file: Annotated[UploadFile, File()],
    lab_name: str = "default",
    interval: str = "d",
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Import the bars of a contract from an uploaded csv file.
    """
    content: bytes = await file.read(lab_service.MAX_IMPORT_BYTES + 1)

    if len(content) > lab_service.MAX_IMPORT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV 文件超过大小限制（50MB）"
        )

    try:
        text: str = content.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV 文件必须使用 UTF-8 编码"
        ) from e

    try:
        return lab_service.import_bars_csv(
            resolve_lab_path(user_id, lab_name), vt_symbol, interval, text
        )
    except ValueError as e:
        raise handle_lab_error(e) from e


@router.delete("/bars/{vt_symbol}")
def delete_bars(
    vt_symbol: str,
    lab_name: str = "default",
    interval: str = "d",
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Delete the bar data of a contract.
    """
    try:
        lab_service.delete_bars(
            resolve_lab_path(user_id, lab_name), vt_symbol, interval
        )
    except (ValueError, FileNotFoundError) as e:
        raise handle_lab_error(e) from e

    return {"ok": True}


@router.post("/download")
async def download_bars(
    request: DownloadRequest,
    lab_name: str = "default",
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Download the history bars from the datafeed service and save them.
    """
    try:
        return await asyncio.to_thread(
            lab_service.download_bars,
            resolve_lab_path(user_id, lab_name),
            request.vt_symbol,
            request.interval,
            request.start,
            request.end
        )
    except ValueError as e:
        raise handle_lab_error(e) from e


@router.get("/contracts")
def get_contracts(
    lab_name: str = "default",
    user_id: str = Depends(get_current_user)
) -> dict:
    """
    Return the contract settings of the lab.
    """
    return lab_service.get_contracts(resolve_lab_path(user_id, lab_name))


@router.post("/contracts")
def set_contract(
    request: ContractSettingRequest,
    lab_name: str = "default",
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Save the contract settings of the lab.
    """
    try:
        lab_service.set_contract(
            resolve_lab_path(user_id, lab_name),
            request.vt_symbol,
            request.long_rate,
            request.short_rate,
            request.size,
            request.pricetick,
            request.price_limit,
            request.slippage
        )
    except ValueError as e:
        raise handle_lab_error(e) from e

    return {"ok": True}


@router.get("/shared")
def get_shared_lab(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the shared lab directory of the server.
    """
    path = get_shared_lab_path()

    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="共享数据目录不存在"
        )

    return {"path": str(path)}
