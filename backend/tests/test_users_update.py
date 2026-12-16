from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.models import User, UserRole


@pytest.fixture
def admin(make_user: Callable[..., User]) -> User:
    return make_user(email="admin@amalitech.com", role=UserRole.ADMIN)


@pytest.fixture
def target(make_user: Callable[..., User]) -> User:
    return make_user(email="analyst@amalitech.com", role=UserRole.USER)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_admin_disables_a_user(
    client: TestClient, admin: User, target: User, token_for: Callable[[User], str]
) -> None:
    response = client.patch(
        f"/api/users/{target.id}", json={"is_active": False}, headers=auth(token_for(admin))
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False


def test_disabled_user_is_locked_out_immediately(
    client: TestClient, admin: User, target: User, token_for: Callable[[User], str]
) -> None:
    target_token = token_for(target)
    assert client.get("/api/auth/me", headers=auth(target_token)).status_code == 200

    client.patch(
        f"/api/users/{target.id}", json={"is_active": False}, headers=auth(token_for(admin))
    )

    assert client.get("/api/auth/me", headers=auth(target_token)).status_code == 401
    login = client.post(
        "/api/auth/login", data={"username": target.email, "password": "password123"}
    )
    assert login.status_code == 401


def test_admin_re_enables_a_user(
    client: TestClient, admin: User, target: User, token_for: Callable[[User], str]
) -> None:
    headers = auth(token_for(admin))
    client.patch(f"/api/users/{target.id}", json={"is_active": False}, headers=headers)

    response = client.patch(f"/api/users/{target.id}", json={"is_active": True}, headers=headers)

    assert response.json()["is_active"] is True
    login = client.post(
        "/api/auth/login", data={"username": target.email, "password": "password123"}
    )
    assert login.status_code == 200


def test_admin_promotes_a_user_who_then_gets_admin_access(
    client: TestClient, admin: User, target: User, token_for: Callable[[User], str]
) -> None:
    response = client.patch(
        f"/api/users/{target.id}", json={"role": "admin"}, headers=auth(token_for(admin))
    )

    assert response.status_code == 200
    assert response.json()["role"] == "admin"
    assert client.get("/api/users", headers=auth(token_for(target))).status_code == 200


def test_unknown_user_returns_404(
    client: TestClient, admin: User, token_for: Callable[[User], str]
) -> None:
    response = client.patch(
        "/api/users/9999", json={"is_active": False}, headers=auth(token_for(admin))
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "User not found"


@pytest.mark.parametrize("change", [{"is_active": False}, {"role": "user"}])
def test_admin_cannot_lock_themselves_out(
    client: TestClient, admin: User, token_for: Callable[[User], str], change: dict[str, object]
) -> None:
    response = client.patch(f"/api/users/{admin.id}", json=change, headers=auth(token_for(admin)))

    assert response.status_code == 400
    assert client.get("/api/users", headers=auth(token_for(admin))).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({}, id="empty"),
        pytest.param({"role": "superadmin"}, id="unknown-role"),
        pytest.param({"is_active": True, "email": "x@amalitech.com"}, id="email-not-editable"),
        pytest.param({"is_active": True, "password": "new-password"}, id="password-not-editable"),
        pytest.param({"is_active": None}, id="null"),
    ],
)
def test_invalid_body_returns_422(
    client: TestClient,
    admin: User,
    target: User,
    token_for: Callable[[User], str],
    body: dict[str, object],
) -> None:
    response = client.patch(f"/api/users/{target.id}", json=body, headers=auth(token_for(admin)))

    assert response.status_code == 422


def test_regular_user_gets_403(
    client: TestClient, target: User, make_user: Callable[..., User], token_for: Callable[[User], str]
) -> None:
    other = make_user(email="other@amalitech.com")

    response = client.patch(
        f"/api/users/{other.id}", json={"is_active": False}, headers=auth(token_for(target))
    )

    assert response.status_code == 403


def test_no_token_gets_401(client: TestClient, target: User) -> None:
    assert client.patch(f"/api/users/{target.id}", json={"is_active": False}).status_code == 401
