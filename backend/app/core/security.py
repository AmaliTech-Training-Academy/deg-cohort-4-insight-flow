"""Password hashing (Argon2 via pwdlib) and JWT helpers (PyJWT)."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
TokenType = Literal["access", "refresh"]

_hasher = PasswordHash.recommended()  # Argon2id with safe defaults

# Verified against when the email is unknown, so login takes the same time
# whether or not the account exists (prevents user enumeration by timing).
DUMMY_HASH = _hasher.hash("dummy-password-for-constant-time-login")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _hasher.verify(password, password_hash)


class TokenError(Exception):
    """Any token problem: bad signature, expired, malformed or wrong type."""


def _encode(payload: dict[str, object]) -> str:
    return jwt.encode(payload, get_settings().jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


def _decode(token: str, expected_type: TokenType, required: list[str]) -> dict[str, object]:
    """Verify signature, expiry, required claims and type; sub comes back as an int."""
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],  # fixed: never trust the algorithm named in the token
            options={"require": required},
        )
        if payload["type"] != expected_type:
            raise TokenError("wrong token type")
        payload["sub"] = int(payload["sub"])
        return payload
    except (jwt.PyJWTError, ValueError) as exc:
        raise TokenError("invalid token") from exc


def create_access_token(user_id: int) -> str:
    """Short-lived token holding only the user id; the role is read from the DB per request."""
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=get_settings().access_token_minutes)
    return _encode({"sub": str(user_id), "type": "access", "iat": now, "exp": expires_at})


def decode_token(token: str, expected_type: TokenType) -> int:
    """Verify the token and return the user id, or raise TokenError."""
    return _decode(token, expected_type, ["sub", "type", "iat", "exp"])["sub"]


def create_refresh_token(user_id: int) -> tuple[str, str, datetime]:
    """Long-lived token used only to get new access tokens. Returns (token, jti, expires_at)."""
    now = datetime.now(UTC)
    jti = str(uuid4())
    expires_at = now + timedelta(days=get_settings().refresh_token_days)
    token = _encode(
        {"sub": str(user_id), "type": "refresh", "jti": jti, "iat": now, "exp": expires_at}
    )
    return token, jti, expires_at


def decode_refresh_token(token: str) -> tuple[int, str]:
    """Verify a refresh token and return (user_id, jti), or raise TokenError."""
    payload = _decode(token, "refresh", ["sub", "type", "jti", "iat", "exp"])
    return payload["sub"], str(payload["jti"])
