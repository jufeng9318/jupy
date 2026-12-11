"""
Authentication helpers of the web service.

Passwords are hashed with pbkdf2 from the standard library, and the
session token is a signed JWT provided by PyJWT.
"""

import os
import hmac
import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt


PBKDF2_ITERATIONS: int = 200_000
TOKEN_ALGORITHM: str = "HS256"


class AuthError(Exception):
    """
    Raised when the credential is invalid.
    """


def hash_password(password: str) -> str:
    """
    Hash a password with a random salt.
    """
    salt: bytes = os.urandom(16)
    digest: bytes = hashlib.pbkdf2_hmac(
        "sha256", password.encode("UTF-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, hashed: str) -> bool:
    """
    Check a password against a stored hash.
    """
    try:
        algorithm, iterations, salt_hex, digest_hex = hashed.split("$")
    except ValueError:
        return False

    if algorithm != "pbkdf2_sha256":
        return False

    try:
        salt: bytes = bytes.fromhex(salt_hex)
        expected: bytes = bytes.fromhex(digest_hex)
        count: int = int(iterations)
    except ValueError:
        return False

    digest: bytes = hashlib.pbkdf2_hmac(
        "sha256", password.encode("UTF-8"), salt, count
    )
    return hmac.compare_digest(digest, expected)


def create_token(user_id: str, secret: str, ttl: int = 24 * 3600, role: str = "viewer") -> str:
    """
    Issue a signed session token.
    """
    now: datetime = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "role": role,
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, secret, algorithm=TOKEN_ALGORITHM)


def decode_token(token: str, secret: str) -> dict[str, Any]:
    """
    Decode and verify a session token.
    """
    try:
        payload: dict[str, Any] = jwt.decode(
            token, secret, algorithms=[TOKEN_ALGORITHM]
        )
    except jwt.ExpiredSignatureError as e:
        raise AuthError("登录已过期，请重新登录") from e
    except jwt.InvalidTokenError as e:
        raise AuthError("登录凭证无效") from e

    return payload


def encode_password(password: str) -> str:
    """
    Encode a password for transport over the wire.
    """
    return base64.b64encode(password.encode("UTF-8")).decode("UTF-8")


def decode_password(encoded: str) -> str:
    """
    Decode a transported password.
    """
    try:
        return base64.b64decode(encoded.encode("UTF-8")).decode("UTF-8")
    except (ValueError, UnicodeDecodeError) as e:
        raise AuthError("密码格式不正确") from e
