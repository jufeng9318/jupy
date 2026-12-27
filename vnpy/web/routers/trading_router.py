"""
Trading routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from ..core.config import get_config
from ..core.paths import get_user_lab_path
from ..core.runtime import get_runtime
from ..security.deps import get_current_user
from ..services import bar_service, trading_service
from ..schemas.trading import (
    CancelAllRequest,
    CancelRequestModel,
    ClosePositionRequest,
    ConnectRequest,
    DisconnectRequest,
    OrderCreate,
    SubscribeRequestModel
)


router: APIRouter = APIRouter(prefix="/api/trading", tags=["trading"])


def check_trading_enabled() -> None:
    """
    Reject the trading requests when the trading is disabled.
    """
    if not get_config().trading_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="实盘交易功能未开启，如需使用请联系管理员"
        )


@router.get("/gateways")
def get_gateways(user_id: str = Depends(get_current_user)) -> list[str]:
    """
    Return the names of the registered gateways.
    """
    return trading_service.get_gateways(get_runtime().main_engine)


@router.get("/gateway-catalog")
def get_gateway_catalog(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the catalog of supported gateways and how to connect them.
    """
    return trading_service.get_gateway_catalog(get_runtime().main_engine)


@router.get("/exchanges")
def get_exchanges(user_id: str = Depends(get_current_user)) -> list[str]:
    """
    Return the exchanges supported by the gateways.
    """
    return trading_service.get_exchanges(get_runtime().main_engine)


@router.get("/gateways/{gateway_name}/default-setting")
def get_default_setting(
    gateway_name: str,
    user_id: str = Depends(get_current_user)
) -> dict:
    """
    Return the default connection setting of a gateway.
    """
    try:
        return trading_service.get_default_setting(get_runtime().main_engine, gateway_name)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e


@router.get("/gateways/{gateway_name}/form")
def get_gateway_form(
    gateway_name: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the connection form and guide of a gateway.
    """
    try:
        return trading_service.get_gateway_form(get_runtime().main_engine, gateway_name)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e


@router.post("/gateways/{gateway_name}/add")
def add_gateway(
    gateway_name: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Install and register a gateway selected from the catalog.
    """
    try:
        message: str = trading_service.add_gateway(gateway_name)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e

    return {
        "ok": True,
        "message": message
    }


@router.post("/connect")
def connect(
    request: ConnectRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Connect to a gateway.
    """
    check_trading_enabled()

    try:
        trading_service.connect(
            get_runtime().main_engine,
            request.gateway_name,
            request.setting
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"连接{request.gateway_name}失败：{e}"
        ) from e

    return {
        "ok": True,
        "message": f"已提交{request.gateway_name}的连接请求，请查看日志确认结果"
    }


@router.post("/disconnect")
def disconnect(
    request: DisconnectRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Disconnect from a gateway.
    """
    check_trading_enabled()

    try:
        trading_service.disconnect(
            get_runtime().main_engine,
            request.gateway_name
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"断开{request.gateway_name}失败：{e}"
        ) from e

    return {
        "ok": True,
        "message": f"已断开{request.gateway_name}连接，请查看日志确认结果"
    }


@router.get("/contracts")
def get_contracts(
    flt: str = "",
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the contracts of the trading platform.
    """
    return trading_service.get_contracts(get_runtime().main_engine, flt)


@router.get("/contracts/{vt_symbol}")
def get_contract(
    vt_symbol: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return a single contract.
    """
    contract: dict[str, Any] | None = trading_service.get_contract(
        get_runtime().main_engine, vt_symbol
    )

    if contract is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"找不到合约{vt_symbol}"
        )

    return contract


@router.get("/snapshot/{channel}")
def get_snapshot(
    channel: str,
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the current snapshot of a monitoring channel.
    """
    return trading_service.get_snapshot(get_runtime().main_engine, channel)


@router.get("/bars/{vt_symbol}")
def get_bars(
    vt_symbol: str,
    interval: str = "1m",
    source: str = "lab",
    lab_name: str = "default",
    count: int = 500,
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the historical bars of a contract.
    """
    lab_path: str = ""

    if source == bar_service.SOURCE_LAB:
        try:
            lab_path = str(get_user_lab_path(user_id, lab_name))
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e)
            ) from e

    try:
        return bar_service.load_bars(
            vt_symbol,
            interval=interval,
            source=source,
            lab_path=lab_path,
            count=count
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


@router.get("/columns/{channel}")
def get_columns(channel: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the column definitions of a monitoring channel.
    """
    from ..schemas.columns import get_columns as get_columns_of, get_data_key

    return {
        "channel": channel,
        "data_key": get_data_key(channel),
        "columns": get_columns_of(channel),
    }


@router.post("/order")
def send_order(
    request: OrderCreate,
    user_id: str = Depends(get_current_user)
) -> dict[str, str]:
    """
    Send a new order manually.
    """
    check_trading_enabled()

    vt_orderid: str = trading_service.send_order(
        get_runtime().main_engine, request.model_dump()
    )
    return {"vt_orderid": vt_orderid}


@router.post("/orders/{vt_orderid}/cancel")
def cancel_order(
    vt_orderid: str,
    request: CancelRequestModel,
    user_id: str = Depends(get_current_user)
) -> dict[str, bool]:
    """
    Cancel a specific order.
    """
    check_trading_enabled()
    trading_service.cancel_order(get_runtime().main_engine, vt_orderid)
    return {"ok": True}


@router.post("/orders/cancel-all")
def cancel_all(
    request: CancelAllRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, int]:
    """
    Cancel all the active orders.
    """
    check_trading_enabled()
    count: int = trading_service.cancel_all(get_runtime().main_engine)
    return {"count": count}


@router.post("/subscribe")
def subscribe(
    request: SubscribeRequestModel,
    user_id: str = Depends(get_current_user)
) -> dict[str, bool]:
    """
    Subscribe the tick data of a contract.
    """
    trading_service.subscribe(get_runtime().main_engine, request.model_dump())
    return {"ok": True}


@router.post("/close-position")
def close_position(
    request: ClosePositionRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the reverse closing order of a position.
    """
    return trading_service.close_position(get_runtime().main_engine, request.model_dump())
