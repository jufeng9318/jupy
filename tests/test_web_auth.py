"""
Tests of the authentication helpers of the web service.
"""


import pytest

from vnpy.web.security.auth import (
    AuthError,
    create_token,
    decode_password,
    decode_token,
    encode_password,
    hash_password,
    verify_password
)


SECRET: str = "unit-test-secret"


def test_password_hash_round_trip() -> None:
    """
    A password must be verifiable after being hashed.
    """
    hashed: str = hash_password("my-password")

    assert hashed != "my-password"
    assert verify_password("my-password", hashed)
    assert not verify_password("wrong-password", hashed)


def test_password_hash_uses_random_salt() -> None:
    """
    Two hashes of the same password must differ.
    """
    assert hash_password("same") != hash_password("same")


def test_verify_password_handles_invalid_hash() -> None:
    """
    An invalid hash must not raise.
    """
    assert not verify_password("password", "not-a-hash")
    assert not verify_password("password", "pbkdf2_sha256$abc$def$ghi")


def test_token_round_trip() -> None:
    """
    A token must be decodable with the same secret.
    """
    token: str = create_token("user-1", SECRET, 60, "trader")

    payload: dict = decode_token(token, SECRET)

    assert payload["sub"] == "user-1"
    assert payload["role"] == "trader"


def test_token_with_wrong_secret_is_rejected() -> None:
    """
    A token signed with another secret must be rejected.
    """
    token: str = create_token("user-1", SECRET, 60)

    with pytest.raises(AuthError):
        decode_token(token, "another-secret")


def test_expired_token_is_rejected() -> None:
    """
    An expired token must be rejected.
    """
    token: str = create_token("user-1", SECRET, -10)

    with pytest.raises(AuthError):
        decode_token(token, SECRET)


def test_invalid_token_is_rejected() -> None:
    """
    A malformed token must be rejected.
    """
    with pytest.raises(AuthError):
        decode_token("not-a-token", SECRET)


def test_password_transport_round_trip() -> None:
    """
    The transported password must decode back to the original value.
    """
    encoded: str = encode_password("s3cret")

    assert encoded != "s3cret"
    assert decode_password(encoded) == "s3cret"


def test_password_transport_rejects_invalid_input() -> None:
    """
    An invalid transported password must raise.
    """
    with pytest.raises(AuthError):
        decode_password("!!!not-base64!!!")
