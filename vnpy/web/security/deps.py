"""
FastAPI dependencies of the web service.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import AuthError, decode_token


bearer_scheme: HTTPBearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]
) -> str:
    """
    Resolve the current user from the bearer token.
    """
    from ..core.config import get_config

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

    return user_id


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
