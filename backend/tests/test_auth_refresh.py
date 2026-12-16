from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_refresh_token
from app.models import RefreshToken, User

LOGIN_URL = "/api/auth/login"


def login_tokens(client: TestClient, email: str = "user@amalitech.com") -> dict[str, str]:
    response = client.post(LOGIN_URL, data={"username": email, "password": "password123"})
    assert response.status_code == 200
    return response.json()


def test_login_returns_a_refresh_token_tracked_in_the_db(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    user = make_user()

    tokens = login_tokens(client)

    user_id, jti, _ = decode_refresh_token(tokens["refresh_token"])
    assert user_id == user.id
    stored = db.get(RefreshToken, jti)
    assert stored is not None
    assert stored.user_id == user.id
    assert not stored.used and not stored.revoked
    expires_in = stored.expires_at.replace(tzinfo=UTC) - datetime.now(UTC)
    assert timedelta(days=6, hours=23) < expires_in <= timedelta(days=7)


REFRESH_URL = "/api/auth/refresh"


def refresh(client: TestClient, refresh_token: str):
    return client.post(REFRESH_URL, json={"refresh_token": refresh_token})


def signed_refresh_token(user_id: int, jti: str, expires_in: timedelta) -> str:
    """A correctly signed refresh token, for cases the DB or expiry must reject."""
    now = datetime.now(UTC)
    claims = {"sub": str(user_id), "sid": "some-session", "type": "refresh", "jti": jti}
    claims |= {"iat": now, "exp": now + expires_in}
    return jwt.encode(claims, get_settings().jwt_secret.get_secret_value(), algorithm="HS256")


def test_refresh_rotates_the_token_pair(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    make_user()
    old = login_tokens(client)

    response = refresh(client, old["refresh_token"])

    assert response.status_code == 200
    new = response.json()
    assert new["refresh_token"] != old["refresh_token"]
    _, old_jti, _ = decode_refresh_token(old["refresh_token"])
    assert db.get(RefreshToken, old_jti).used
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"})
    assert me.status_code == 200


def test_reusing_a_refresh_token_revokes_all_tokens_of_that_user(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    make_user()
    stolen = login_tokens(client)["refresh_token"]
    legit_new = refresh(client, stolen).json()["refresh_token"]

    reuse = refresh(client, stolen)

    assert reuse.status_code == 401
    assert refresh(client, legit_new).status_code == 401
    assert all(token.revoked for token in db.scalars(select(RefreshToken)))


def test_access_token_cannot_be_used_to_refresh(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    tokens = login_tokens(client)

    assert refresh(client, tokens["access_token"]).status_code == 401


def test_revoked_refresh_token_is_rejected(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    make_user()
    token = login_tokens(client)["refresh_token"]
    _, jti, _ = decode_refresh_token(token)
    db.get(RefreshToken, jti).revoked = True
    db.commit()

    assert refresh(client, token).status_code == 401


def test_refresh_token_unknown_to_the_db_is_rejected(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    user = make_user()
    token = signed_refresh_token(user.id, "never-issued-jti", timedelta(days=1))

    assert refresh(client, token).status_code == 401


def test_expired_refresh_token_is_rejected(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    user = make_user()
    token = signed_refresh_token(user.id, "any-jti", timedelta(seconds=-1))

    assert refresh(client, token).status_code == 401


def test_disabled_user_cannot_refresh(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    user = make_user()
    token = login_tokens(client)["refresh_token"]
    user.is_active = False
    db.commit()

    assert refresh(client, token).status_code == 401
