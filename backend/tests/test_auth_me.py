from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import User, UserRole

ME_URL = "/api/auth/me"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_me_returns_the_logged_in_user(
    client: TestClient, make_user: Callable[..., User], token_for: Callable[[User], str]
) -> None:
    user = make_user(email="admin@amalitech.com", role=UserRole.ADMIN)

    response = client.get(ME_URL, headers=bearer(token_for(user)))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == user.id
    assert body["email"] == "admin@amalitech.com"
    assert body["role"] == "admin"
    assert body["is_active"] is True
    assert "created_at" in body


def test_me_never_exposes_the_password_hash(
    client: TestClient, make_user: Callable[..., User], token_for: Callable[[User], str]
) -> None:
    user = make_user()

    response = client.get(ME_URL, headers=bearer(token_for(user)))

    assert response.status_code == 200
    assert "password_hash" not in response.json()
    assert "argon2" not in response.text


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no-header"),
        pytest.param(bearer("not.a.token"), id="garbage-token"),
        pytest.param({"Authorization": "Basic dXNlcjpwYXNz"}, id="wrong-scheme"),
    ],
)
def test_me_without_a_valid_token_returns_401(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.get(ME_URL, headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_me_with_token_of_disabled_user_returns_401(
    client: TestClient, make_user: Callable[..., User], token_for: Callable[[User], str]
) -> None:
    user = make_user(is_active=False)

    response = client.get(ME_URL, headers=bearer(token_for(user)))

    assert response.status_code == 401


def test_me_with_token_of_deleted_user_returns_401(
    client: TestClient, make_user: Callable[..., User], token_for: Callable[[User], str], db: Session
) -> None:
    user = make_user()
    token = token_for(user)
    db.delete(user)
    db.commit()

    response = client.get(ME_URL, headers=bearer(token))

    assert response.status_code == 401
