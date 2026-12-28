"""
Strategy routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from ..core.runtime import get_runtime
from ..security.ast_guard import SafetyError
from ..security.deps import get_current_user, require_operator
from ..services import strategy_service
from ..schemas.strategy import (
    SettingUpdate,
    SourceCheck,
    SourceUpdate,
    StrategyCreate,
    StrategyImport
)


router: APIRouter = APIRouter(prefix="/api/strategies", tags=["strategy"])


def get_engine(user_id: str) -> Any:
    """
    Return the strategy manager engine of the current user.
    """
    return get_runtime().get_strategy_engine(user_id)


def handle_safety_error(error: SafetyError) -> HTTPException:
    """
    Convert a safety error into a http error.
    """
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=error.build_message()
    )


@router.get("")
def list_strategies(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return all the registered strategies of the current user.
    """
    return strategy_service.list_strategies(get_engine(user_id))


@router.get("/template")
def get_template(name: str = "my_alpha", user_id: str = Depends(get_current_user)) -> dict[str, str]:
    """
    Return the source template of a new strategy.
    """
    return {"source": strategy_service.build_template(name)}


@router.post("")
def create_strategy(
    request: StrategyCreate,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Create a new strategy.
    """
    try:
        return strategy_service.create_strategy(
            get_engine(user_id), request.name, request.source
        )
    except SafetyError as e:
        raise handle_safety_error(e) from e


@router.post("/import")
def import_strategy(
    request: StrategyImport,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Import an existing strategy source.
    """
    try:
        return strategy_service.import_strategy(
            get_engine(user_id), request.name, request.source
        )
    except SafetyError as e:
        raise handle_safety_error(e) from e


@router.get("/{name}")
def get_strategy(name: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return a single strategy.
    """
    entry: dict | None = get_engine(user_id).get_strategy(name)

    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"策略{name}不存在"
        )

    return entry


@router.delete("/{name}")
def delete_strategy(name: str, user_id: str = Depends(require_operator)) -> dict[str, bool]:
    """
    Remove a strategy from the registry.
    """
    strategy_service.delete_strategy(get_engine(user_id), name)
    return {"ok": True}


@router.get("/{name}/source")
def read_source(name: str, user_id: str = Depends(get_current_user)) -> dict[str, str]:
    """
    Return the source code of a strategy.
    """
    return {"source": strategy_service.read_source(get_engine(user_id), name)}


@router.put("/{name}/source")
def write_source(
    name: str,
    request: SourceUpdate,
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Write the source code of a strategy.
    """
    try:
        strategy_service.write_source(get_engine(user_id), name, request.source)
    except SafetyError as e:
        raise handle_safety_error(e) from e

    return {"ok": True}


@router.post("/{name}/source/check")
def check_source(
    name: str,
    request: SourceCheck,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Check the source code of a strategy without saving it.
    """
    try:
        return strategy_service.check_source(get_engine(user_id), name, request.source)
    except SafetyError as e:
        raise handle_safety_error(e) from e


@router.post("/{name}/reload")
def reload_strategy(name: str, user_id: str = Depends(require_operator)) -> dict[str, Any]:
    """
    Reload the source code of a strategy.
    """
    return strategy_service.reload_strategy(get_engine(user_id), name)


@router.get("/{name}/parameters")
def get_parameters(name: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the editable parameters of a strategy.
    """
    return strategy_service.get_parameters(get_engine(user_id), name)


@router.put("/{name}/setting")
def update_setting(
    name: str,
    request: SettingUpdate,
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Update the default parameters of a strategy.
    """
    strategy_service.update_setting(get_engine(user_id), name, request.setting)
    return {"ok": True}


@router.post("/{name}/validate")
def validate_setting(
    name: str,
    request: SettingUpdate,
    user_id: str = Depends(get_current_user)
) -> dict[str, bool]:
    """
    Validate the parameters against the strategy class.
    """
    strategy_service.validate_setting(get_engine(user_id), name, request.setting)
    return {"ok": True}
