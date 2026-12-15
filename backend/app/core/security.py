"""Password hashing (Argon2 via pwdlib) and JWT helpers (PyJWT)."""

from datetime import UTC, datetime, timedelta
from typing import Literal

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


def create_access_token(user_id: int) -> str:
    """Short-lived token holding only the user id; the role is read from the DB per request."""
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_token(token: str, expected_type: TokenType) -> int:
    """Verify the token and return the user id, or raise TokenError."""
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],  # fixed: never trust the algorithm named in the token
            options={"require": ["sub", "type", "iat", "exp"]},
        )
        if payload["type"] != expected_type:
            raise TokenError("wrong token type")
        return int(payload["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise TokenError("invalid token") from exc
