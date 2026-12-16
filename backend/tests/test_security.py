from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    JWT_ALGORITHM,
    TokenError,
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)


def make_token(secret: str | None = None, algorithm: str = JWT_ALGORITHM, **overrides) -> str:
    """Build a token with valid claims, letting each test break one thing."""
    now = datetime.now(UTC)
    claims = {"sub": "1", "type": "access", "iat": now, "exp": now + timedelta(minutes=5)}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    key = secret or get_settings().jwt_secret.get_secret_value()
    return jwt.encode(claims, key if algorithm != "none" else None, algorithm=algorithm)


# --- Passwords ---


def test_correct_password_verifies() -> None:
    assert verify_password("password123", hash_password("password123"))


def test_wrong_password_fails() -> None:
    assert not verify_password("Password123", hash_password("password123"))


def test_same_password_gets_different_hashes() -> None:
    assert hash_password("password123") != hash_password("password123")


def test_hash_is_argon2id_not_plain_text() -> None:
    hashed = hash_password("password123")
    assert hashed.startswith("$argon2id$")
    assert "password123" not in hashed


# --- Access tokens ---


def test_access_token_round_trip_returns_user_id() -> None:
    assert decode_token(create_access_token(42, "session-1"), "access") == 42


def test_access_token_contains_only_expected_claims() -> None:
    claims = jwt.decode(create_access_token(42, "session-1"), options={"verify_signature": False})
    assert set(claims) == {"sub", "sid", "type", "iat", "exp"}
    assert claims["exp"] - claims["iat"] == 15 * 60


def test_access_token_rejected_where_refresh_expected() -> None:
    with pytest.raises(TokenError):
        decode_token(create_access_token(42, "session-1"), "refresh")


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(make_token(type="refresh"), id="wrong-type"),
        pytest.param(make_token(secret="attacker-secret-attacker-secret-32b"), id="wrong-key"),
        pytest.param(make_token(exp=datetime.now(UTC) - timedelta(seconds=1)), id="expired"),
        pytest.param(make_token(algorithm="none"), id="alg-none"),
        pytest.param(make_token(type=None), id="missing-type"),
        pytest.param(make_token(sub="not-a-number"), id="non-numeric-sub"),
        pytest.param("not.a.token", id="garbage"),
    ],
)
def test_invalid_access_tokens_are_rejected(token: str) -> None:
    with pytest.raises(TokenError):
        decode_token(token, "access")


def test_tampered_token_is_rejected() -> None:
    header, _, signature = create_access_token(42, "session-1").split(".")
    forged_payload = make_token(sub="1").split(".")[1]  # claims a different user
    with pytest.raises(TokenError):
        decode_token(f"{header}.{forged_payload}.{signature}", "access")
