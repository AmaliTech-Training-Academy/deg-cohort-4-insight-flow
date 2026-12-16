from collections.abc import Callable

from fastapi.testclient import TestClient

from app.main import app
from app.models import User

LOGIN_URL = "/api/auth/login"


def attempt(client: TestClient, password: str = "wrong-password") -> int:
    data = {"username": "user@amalitech.com", "password": password}
    return client.post(LOGIN_URL, data=data).status_code


def test_five_attempts_per_minute_are_allowed(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()

    assert [attempt(client) for _ in range(5)] == [401] * 5


def test_sixth_attempt_in_a_minute_gets_429(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    for _ in range(5):
        attempt(client)

    response = client.post(LOGIN_URL, data={"username": "user@amalitech.com", "password": "x"})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_correct_password_is_also_blocked_once_limited(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    for _ in range(5):
        attempt(client)

    assert attempt(client, password="password123") == 429


def test_limit_is_per_ip(client: TestClient, make_user: Callable[..., User]) -> None:
    make_user()
    for _ in range(6):
        attempt(client)

    other_ip = TestClient(app, client=("203.0.113.7", 50000))

    assert attempt(other_ip, password="password123") == 200


def test_other_endpoints_are_not_limited(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    for _ in range(6):
        attempt(client)

    assert client.get("/api/health").status_code == 200
