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
