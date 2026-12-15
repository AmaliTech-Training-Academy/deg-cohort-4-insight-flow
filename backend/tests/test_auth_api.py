from collections.abc import Callable

from fastapi.testclient import TestClient

from app.core.security import decode_token
from app.models import User

LOGIN_URL = "/api/auth/login"


def test_login_with_valid_credentials_returns_access_token(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    user = make_user(email="user@amalitech.com", password="password123")

    response = client.post(
        LOGIN_URL, data={"username": "user@amalitech.com", "password": "password123"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert decode_token(body["access_token"], "access") == user.id


def login(client: TestClient, email: str, password: str):
    return client.post(LOGIN_URL, data={"username": email, "password": password})


def test_login_with_wrong_password_returns_401(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user(email="user@amalitech.com", password="password123")

    response = login(client, "user@amalitech.com", "wrong-password")

    assert response.status_code == 401
    assert "access_token" not in response.json()


def test_unknown_email_and_wrong_password_give_identical_errors(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user(email="user@amalitech.com", password="password123")

    wrong_password = login(client, "user@amalitech.com", "wrong-password")
    unknown_email = login(client, "nobody@amalitech.com", "password123")

    assert unknown_email.status_code == wrong_password.status_code == 401
    assert unknown_email.json() == wrong_password.json()


def test_disabled_user_cannot_log_in(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user(email="user@amalitech.com", password="password123", is_active=False)

    response = login(client, "user@amalitech.com", "password123")

    assert response.status_code == 401


def test_login_email_is_case_insensitive(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user(email="user@amalitech.com", password="password123")

    response = login(client, "  USER@AmaliTech.com ", "password123")

    assert response.status_code == 200


def test_login_without_password_returns_422(client: TestClient) -> None:
    response = client.post(LOGIN_URL, data={"username": "user@amalitech.com"})

    assert response.status_code == 422
