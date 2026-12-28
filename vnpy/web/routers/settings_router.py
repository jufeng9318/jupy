"""
Global setting routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends

from ..security.deps import get_current_user, require_operator
from ..services import settings_service
from ..schemas.settings import SettingsUpdate


router: APIRouter = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the global settings grouped by their prefix.
    """
    return settings_service.get_settings()


@router.put("")
def save_settings(
    request: SettingsUpdate,
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Save the global settings.
    """
    settings_service.save_settings({
        key: entry.model_dump()
        for key, entry in request.settings.items()
    })
    return {"ok": True}


@router.post("/test/datafeed")
async def test_datafeed(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Test the connection of the datafeed service.
    """
    return await settings_service.test_datafeed()


@router.post("/test/database")
async def test_database(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Test the connection of the database.
    """
    return await settings_service.test_database()


@router.post("/test/email")
async def test_email(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Test the connection of the email server.
    """
    return await settings_service.test_email()
