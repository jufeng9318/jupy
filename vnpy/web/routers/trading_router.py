"""
Trading routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from ..core.config import get_config
from ..core.paths import get_user_lab_path
from ..core.runtime import get_runtime
from ..security.deps import get_current_user, require_operator
from ..services import bar_service, trading_audit, trading_service
from ..schemas.trading import (
    CancelAllRequest,
    CancelRequestModel,
    ClosePositionRequest,
    ConnectRequest,
    DisconnectRequest,
    LiveConfirmRequest,
    OrderCreate,
    PaperResetRequest,
    PaperRuleRequest,
    PaperTickRequest,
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


def check_not_halted() -> None:
    """
    Reject the trading requests while the emergency stop is active.
    """
    if get_runtime().trading_halted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="已触发紧急停止，请先解除紧急停止后再操作"
        )


def order_detail(request: OrderCreate) -> dict[str, Any]:
    """
    Build the auditable summary of an order request.
    """
    return {
        "symbol": request.symbol,
        "exchange": request.exchange,
        "direction": request.direction,
        "type": request.type,
        "offset": request.offset,
        "volume": request.volume,
        "price": request.price,
        "gateway_name": request.gateway_name,
    }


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
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Install and register a gateway selected from the catalog.
    """
    try:
        message: str = trading_service.add_gateway(gateway_name)
    except ValueError as e:
        trading_audit.record_event(
            user_id,
            "gateway_add",
            success=False,
            gateway_name=gateway_name,
            error=str(e)
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e

    trading_audit.record_event(
        user_id,
        "gateway_add",
        gateway_name=gateway_name,
        detail={"message": message}
    )

    return {
        "ok": True,
        "message": message
    }


@router.post("/connect")
def connect(
    request: ConnectRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Connect to a gateway.
    """
    check_not_halted()
    runtime = get_runtime()
    paper: bool = trading_service.is_paper_gateway(request.gateway_name)

    if not paper:
        check_trading_enabled()

        if request.gateway_name not in runtime.main_engine.gateways:
            message: str = (
                f"接口{request.gateway_name}尚未添加，请先在交易接口列表中点击添加"
            )
            trading_audit.record_event(
                user_id,
                "gateway_connect",
                success=False,
                gateway_name=request.gateway_name,
                error=message
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=message
            )

        try:
            trading_service.consume_live_confirmation(
                runtime,
                request.confirm_token,
                user_id,
                "connect",
                request.gateway_name
            )
        except ValueError as e:
            trading_audit.record_event(
                user_id,
                "gateway_connect",
                success=False,
                gateway_name=request.gateway_name,
                error=str(e)
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"实盘连接二次确认失败：{e}"
            ) from e

    try:
        trading_service.connect(
            runtime.main_engine,
            request.gateway_name,
            request.setting
        )
    except Exception as e:
        runtime.gateway_monitor.mark_connect_failed(
            request.gateway_name, str(e)
        )
        trading_audit.record_event(
            user_id,
            "gateway_connect",
            success=False,
            gateway_name=request.gateway_name,
            error=str(e)
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"连接{request.gateway_name}失败：{e}"
        ) from e

    runtime.gateway_monitor.mark_connect_requested(request.gateway_name)

    # The connection setting holds credentials, so only the gateway name
    # is written to the audit log
    trading_audit.record_event(
        user_id,
        "gateway_connect",
        gateway_name=request.gateway_name
    )

    return {
        "ok": True,
        "message": f"已提交{request.gateway_name}的连接请求，请查看日志确认结果"
    }


@router.post("/live/confirm")
def issue_live_confirm(
    request: LiveConfirmRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Issue a one time confirmation token for a live trading action.
    """
    check_trading_enabled()
    check_not_halted()
    detail: dict[str, Any] = {
        "action": request.action,
        "gateway_name": request.gateway_name,
    }

    try:
        result: dict[str, Any] = trading_service.issue_live_confirmation(
            get_runtime(),
            user_id,
            request.action,
            request.gateway_name,
            request.detail
        )
    except ValueError as e:
        trading_audit.record_event(
            user_id,
            "live_confirm",
            success=False,
            gateway_name=request.gateway_name,
            detail=detail,
            error=str(e)
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e

    detail["expires_at"] = result["expires_at"]
    trading_audit.record_event(
        user_id,
        "live_confirm",
        gateway_name=request.gateway_name,
        detail=detail
    )
    return result


@router.post("/disconnect")
def disconnect(
    request: DisconnectRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Disconnect from a gateway.
    """
    if (
        not trading_service.is_paper_gateway(request.gateway_name)
        and not get_runtime().trading_halted
    ):
        check_trading_enabled()

    runtime = get_runtime()
    try:
        trading_service.disconnect(
            runtime.main_engine,
            request.gateway_name
        )
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "gateway_disconnect",
            success=False,
            gateway_name=request.gateway_name,
            error=str(e)
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"断开{request.gateway_name}失败：{e}"
        ) from e

    runtime.gateway_monitor.mark_disconnect_requested(request.gateway_name)

    if trading_service.is_paper_gateway(request.gateway_name):
        runtime.strategy_run_service.on_gateway_disconnected(request.gateway_name)

    trading_audit.record_event(
        user_id,
        "gateway_disconnect",
        gateway_name=request.gateway_name
    )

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


@router.get("/audit")
def get_audit(
    limit: int = trading_audit.DEFAULT_LIMIT,
    user_id: str = Depends(require_operator)
) -> list[dict[str, Any]]:
    """
    Return the latest trading operations of the deployment.
    """
    return trading_audit.list_events(limit)


@router.get("/status")
def get_status(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the trading switch, emergency halt and paper gateway status.
    """
    return trading_service.get_trading_status(
        get_runtime().main_engine,
        get_runtime(),
        get_config().trading_enabled
    )


@router.post("/emergency-stop")
def emergency_stop(user_id: str = Depends(require_operator)) -> dict[str, Any]:
    """
    Cancel every active order and block new orders or connections.
    """
    runtime = get_runtime()
    count: int = trading_service.emergency_stop(runtime.main_engine, runtime)
    paused_runs: int = runtime.strategy_run_service.on_emergency_stop()

    trading_audit.record_event(
        user_id,
        "emergency_stop",
        detail={"count": count, "paused_runs": paused_runs}
    )

    message: str = f"已触发紧急停止并撤销 {count} 笔活动委托"
    if paused_runs:
        message += f"，已自动暂停 {paused_runs} 个运行中的策略"

    return {
        "ok": True,
        "count": count,
        "paused_runs": paused_runs,
        "trading_halted": True,
        "message": message
    }


@router.post("/emergency-resume")
def emergency_resume(user_id: str = Depends(require_operator)) -> dict[str, Any]:
    """
    Clear the emergency halt flag.
    """
    runtime = get_runtime()
    trading_service.emergency_resume(runtime)

    trading_audit.record_event(user_id, "emergency_resume")

    return {
        "ok": True,
        "trading_halted": False,
        "message": "已解除紧急停止"
    }


@router.get("/reconciliation")
def get_reconciliation(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the reconciliation summary of every gateway.
    """
    runtime = get_runtime()
    return trading_service.reconcile(runtime.main_engine, runtime)


@router.post("/paper/tick")
def publish_paper_tick(
    request: PaperTickRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Publish a simulated tick into the paper gateway.
    """
    try:
        tick: dict[str, Any] = trading_service.publish_paper_tick(
            get_runtime().main_engine, request.model_dump()
        )
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "paper_tick",
            success=False,
            gateway_name="PAPER",
            detail=request.model_dump(),
            error=str(e)
        )
        raise

    trading_audit.record_event(
        user_id,
        "paper_tick",
        gateway_name="PAPER",
        detail={
            "symbol": request.symbol,
            "exchange": request.exchange,
            "price": request.price,
        }
    )

    return tick


@router.post("/paper/reset")
def reset_paper(
    request: PaperResetRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Reset the ledger of the paper gateway.
    """
    try:
        state: dict[str, Any] = trading_service.reset_paper(
            get_runtime().main_engine, request.initial_capital
        )
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "paper_reset",
            success=False,
            gateway_name="PAPER",
            error=str(e)
        )
        raise

    trading_audit.record_event(
        user_id,
        "paper_reset",
        gateway_name="PAPER",
        detail={"initial_capital": request.initial_capital}
    )

    return state


@router.get("/paper/rules")
def get_paper_rules(
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the effective trading rules of the paper contracts.
    """
    return trading_service.get_paper_rules(get_runtime().main_engine)


@router.post("/paper/rules")
def set_paper_rule(
    request: PaperRuleRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Configure the price limit, slippage or fee rates of a paper contract.
    """
    try:
        rule: dict[str, Any] = trading_service.set_paper_rule(
            get_runtime().main_engine, request.model_dump()
        )
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "paper_rules",
            success=False,
            gateway_name="PAPER",
            detail=request.model_dump(),
            error=str(e)
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e

    trading_audit.record_event(
        user_id,
        "paper_rules",
        gateway_name="PAPER",
        detail=rule
    )
    return rule


@router.post("/order")
def send_order(
    request: OrderCreate,
    user_id: str = Depends(require_operator)
) -> dict[str, str]:
    """
    Send a new order manually.
    """
    runtime = get_runtime()
    detail: dict[str, Any] = order_detail(request)

    if runtime.trading_halted:
        trading_audit.record_event(
            user_id,
            "order_create",
            success=False,
            gateway_name=request.gateway_name,
            detail=detail,
            error="已触发紧急停止"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="已触发紧急停止，请先解除紧急停止后再下单"
        )

    if not trading_service.is_paper_gateway(request.gateway_name):
        check_trading_enabled()

        if request.gateway_name not in runtime.main_engine.gateways:
            message = (
                f"接口{request.gateway_name}尚未添加，请先在交易接口列表中点击添加"
            )
            trading_audit.record_event(
                user_id,
                "order_create",
                success=False,
                gateway_name=request.gateway_name,
                detail=detail,
                error=message
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=message
            )

        try:
            trading_service.consume_live_confirmation(
                runtime,
                request.confirm_token,
                user_id,
                "order",
                request.gateway_name
            )
        except ValueError as e:
            trading_audit.record_event(
                user_id,
                "order_create",
                success=False,
                gateway_name=request.gateway_name,
                detail=detail,
                error=str(e)
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"实盘下单二次确认失败：{e}"
            ) from e

    try:
        vt_orderid: str = trading_service.send_order(
            runtime.main_engine, request.model_dump()
        )
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "order_create",
            success=False,
            gateway_name=request.gateway_name,
            detail=detail,
            error=str(e)
        )
        raise

    detail["vt_orderid"] = vt_orderid
    trading_audit.record_event(
        user_id,
        "order_create",
        gateway_name=request.gateway_name,
        detail=detail
    )

    return {"vt_orderid": vt_orderid}


@router.post("/orders/{vt_orderid}/cancel")
def cancel_order(
    vt_orderid: str,
    request: CancelRequestModel,
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Cancel a specific order.
    """
    runtime = get_runtime()
    order = runtime.main_engine.get_order(vt_orderid)
    if order is not None:
        if (
            not runtime.trading_halted
            and not trading_service.is_paper_gateway(order.gateway_name)
        ):
            check_trading_enabled()
    else:
        gateway_name: str = vt_orderid.split(".", 1)[0]
        if (
            not runtime.trading_halted
            and not trading_service.is_paper_gateway(gateway_name)
        ):
            check_trading_enabled()

    try:
        trading_service.cancel_order(get_runtime().main_engine, vt_orderid)
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "order_cancel",
            success=False,
            detail={"vt_orderid": vt_orderid},
            error=str(e)
        )
        raise

    trading_audit.record_event(
        user_id,
        "order_cancel",
        detail={"vt_orderid": vt_orderid}
    )
    return {"ok": True}


@router.post("/orders/cancel-all")
def cancel_all(
    request: CancelAllRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, int]:
    """
    Cancel all the active orders.
    """
    runtime = get_runtime()
    if not runtime.trading_halted and not get_config().trading_enabled:
        active_orders = runtime.main_engine.get_all_active_orders()
        if any(
            not trading_service.is_paper_gateway(order.gateway_name)
            for order in active_orders
        ):
            check_trading_enabled()

    try:
        count: int = trading_service.cancel_all(runtime.main_engine)
    except Exception as e:
        trading_audit.record_event(
            user_id,
            "orders_cancel_all",
            success=False,
            error=str(e)
        )
        raise

    trading_audit.record_event(
        user_id,
        "orders_cancel_all",
        detail={"count": count}
    )
    return {"count": count}


@router.post("/subscribe")
def subscribe(
    request: SubscribeRequestModel,
    user_id: str = Depends(require_operator)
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
