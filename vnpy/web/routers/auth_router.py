"""
Authentication routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from ..core.config import get_config
from ..core.paths import (
    list_users,
    load_user_profile,
    new_user_id,
    save_user_profile
)
from ..security.auth import (
    AuthError,
    create_token,
    decode_password,
    hash_password,
    verify_password
)
from ..security.deps import get_current_user


router: APIRouter = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """
    Request of logging in.
    """

    username: str
    password: str


class RegisterRequest(BaseModel):
    """
    Request of registering a new user.
    """

    username: str
    password: str


class UserProfile(BaseModel):
    """
    Profile of a user.
    """

    user_id: str
    username: str
    role: str = "viewer"
    trading_enabled: bool = False


@router.post("/register", response_model=UserProfile)
def register(request: RegisterRequest) -> UserProfile:
    """
    Register a new user.
    """
    if not request.username or not request.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户名和密码不能为空"
        )

    for user_id in list_users():
        profile: dict = load_user_profile(user_id)

        if profile.get("username") == request.username:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="用户名已存在"
            )

    new_id: str = new_user_id()

    save_user_profile(new_id, {
        "username": request.username,
        "password": hash_password(request.password),
        "role": "trader",
    })

    return UserProfile(user_id=new_id, username=request.username, role="trader")


@router.post("/login")
def login(request: LoginRequest) -> dict[str, Any]:
    """
    Log in and issue a session token.
    """
    config = get_config()

    for user_id in list_users():
        profile: dict = load_user_profile(user_id)

        if profile.get("username") != request.username:
            continue

        hashed: str = str(profile.get("password", ""))

        if not verify_password(request.password, hashed):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="用户名或密码错误"
            )

        role: str = str(profile.get("role", "viewer"))

        return {
            "token": create_token(user_id, config.token_secret, config.token_ttl, role),
            "user_id": user_id,
            "username": request.username,
            "role": role,
        }

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="用户名或密码错误"
    )


@router.get("/me", response_model=UserProfile)
def me(user_id: str = Depends(get_current_user)) -> UserProfile:
    """
    Return the profile of the current user.
    """
    profile: dict = load_user_profile(user_id)
    config = get_config()

    return UserProfile(
        user_id=user_id,
        username=str(profile.get("username", "")),
        role=str(profile.get("role", "viewer")),
        trading_enabled=config.trading_enabled
    )


@router.post("/logout")
def logout(user_id: str = Depends(get_current_user)) -> dict[str, bool]:
    """
    Log out of the current session.
    """
    return {"ok": True}


@router.get("/decode")
def decode(encoded: str) -> str:
    """
    Decode a transported password.
    """
    try:
        return decode_password(encoded)
    except AuthError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e
