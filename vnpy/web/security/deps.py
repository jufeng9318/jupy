"""
FastAPI dependencies of the web service.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import AuthError, decode_token


bearer_scheme: HTTPBearer = HTTPBearer(auto_error=False)

ROLE_ADMIN: str = "admin"
ROLE_TRADER: str = "trader"
ROLE_VIEWER: str = "viewer"

# Roles allowed to modify state
OPERATOR_ROLES: tuple[str, ...] = (ROLE_TRADER, ROLE_ADMIN)


@dataclass(frozen=True)
class CurrentUser:
    """
    The authenticated user of a request.
    """

    user_id: str
    role: str


def get_current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]
) -> CurrentUser:
    """
    Resolve the current user and role from the bearer token.

    The profile on disk takes precedence over the role stored in the
    token, so a role change takes effect without waiting for the token
    to expire.
    """
    from ..core.config import get_config
    from ..core.paths import load_user_profile

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少登录凭证"
        )

    config = get_config()

    try:
        payload: dict = decode_token(credentials.credentials, config.token_secret)
    except AuthError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        ) from e

    user_id: str = payload.get("sub", "")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录凭证无效"
        )

    profile: dict = load_user_profile(user_id)
    role: str = str(profile.get("role") or payload.get("role") or ROLE_VIEWER)

    return CurrentUser(user_id=user_id, role=role)


def get_current_user(
    actor: Annotated[CurrentUser, Depends(get_current_actor)]
) -> str:
    """
    Resolve the current user from the bearer token.
    """
    return actor.user_id


def require_operator(
    actor: Annotated[CurrentUser, Depends(get_current_actor)]
) -> str:
    """
    Allow only the roles that may modify platform data.
    """
    if actor.role not in OPERATOR_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前账号为只读角色，无权限执行该操作"
        )

    return actor.user_id


def get_operator_actor(
    actor: Annotated[CurrentUser, Depends(get_current_actor)]
) -> CurrentUser:
    """
    Return the current actor when it may modify platform data.
    """
    if actor.role not in OPERATOR_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前账号为只读角色，无权限执行该操作"
        )

    return actor


def require_admin(
    actor: Annotated[CurrentUser, Depends(get_current_actor)]
) -> str:
    """
    Allow only the administrator role.
    """
    if actor.role != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只有管理员可以执行该操作"
        )

    return actor.user_id


def get_ws_user(token: str) -> str:
    """
    Resolve the current user of a websocket connection.
    """
    from ..core.config import get_config

    config = get_config()

    try:
        payload: dict = decode_token(token, config.token_secret)
    except AuthError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        ) from e

    user_id: str = payload.get("sub", "")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录凭证无效"
        )

    return user_id
