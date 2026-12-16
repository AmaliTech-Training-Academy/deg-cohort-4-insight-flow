from collections.abc import Callable

from fastapi.testclient import TestClient

from app.models import User

LOGIN_URL = "/api/auth/login"
REFRESH_URL = "/api/auth/refresh"
ME_URL = "/api/auth/me"
LOGOUT_URL = "/api/auth/logout"
LOGOUT_ALL_URL = "/api/auth/logout-all"


def login(client: TestClient) -> dict[str, str]:
    """One login = one device/session."""
    response = client.post(LOGIN_URL, data={"username": "user@amalitech.com", "password": "password123"})
    assert response.status_code == 200
    return response.json()


def auth(tokens: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def can_use(client: TestClient, tokens: dict[str, str]) -> bool:
    return client.get(ME_URL, headers=auth(tokens)).status_code == 200


def can_refresh(client: TestClient, tokens: dict[str, str]) -> bool:
    response = client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    return response.status_code == 200


# --- logout (this device) ---


def test_logout_kills_this_sessions_access_token_immediately(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    laptop = login(client)
    assert can_use(client, laptop)

    response = client.post(LOGOUT_URL, headers=auth(laptop))

    assert response.status_code == 204
    assert not can_use(client, laptop)


def test_logout_kills_this_sessions_refresh_token(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    laptop = login(client)

    client.post(LOGOUT_URL, headers=auth(laptop))

    assert not can_refresh(client, laptop)


def test_logout_leaves_other_devices_logged_in(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    laptop, phone = login(client), login(client)

    assert client.post(LOGOUT_URL, headers=auth(laptop)).status_code == 204

    assert can_use(client, phone)
    assert can_refresh(client, phone)


def test_logout_twice_with_the_same_token_returns_401(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    laptop = login(client)
    client.post(LOGOUT_URL, headers=auth(laptop))

    assert client.post(LOGOUT_URL, headers=auth(laptop)).status_code == 401


def test_logout_without_a_token_returns_401(client: TestClient) -> None:
    assert client.post(LOGOUT_URL).status_code == 401


# --- logout-all (every device) ---


def test_logout_all_ends_every_session_of_the_user(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    laptop, phone = login(client), login(client)

    response = client.post(LOGOUT_ALL_URL, headers=auth(laptop))

    assert response.status_code == 204
    for device in (laptop, phone):
        assert not can_use(client, device)
        assert not can_refresh(client, device)


def test_logout_all_does_not_touch_other_users(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user(email="user@amalitech.com")
    make_user(email="admin@amalitech.com")
    mine = login(client)
    other = client.post(
        LOGIN_URL, data={"username": "admin@amalitech.com", "password": "password123"}
    ).json()

    assert client.post(LOGOUT_ALL_URL, headers=auth(mine)).status_code == 204

    assert can_use(client, other)


def test_logging_in_again_after_logout_works(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    assert client.post(LOGOUT_ALL_URL, headers=auth(login(client))).status_code == 204

    assert can_use(client, login(client))
