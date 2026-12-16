from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.models import User, UserRole

USERS_URL = "/api/users"
NEW_USER = {"email": "analyst@amalitech.com", "password": "s3cure-pass", "role": "user"}


@pytest.fixture
def admin_headers(
    make_user: Callable[..., User], token_for: Callable[[User], str]
) -> dict[str, str]:
    admin = make_user(email="admin@amalitech.com", role=UserRole.ADMIN)
    return {"Authorization": f"Bearer {token_for(admin)}"}


# --- create ---


def test_admin_creates_a_user(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.post(USERS_URL, json=NEW_USER, headers=admin_headers)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "analyst@amalitech.com"
    assert body["role"] == "user"
    assert body["is_active"] is True
    assert "password" not in body and "password_hash" not in body


def test_created_user_is_stored_hashed_and_lowercase(
    client: TestClient, admin_headers: dict[str, str], db: Session
) -> None:
    payload = NEW_USER | {"email": "  Analyst@AmaliTech.com "}

    assert client.post(USERS_URL, json=payload, headers=admin_headers).status_code == 201

    user = db.scalar(select(User).where(User.email == "analyst@amalitech.com"))
    assert user is not None
    assert user.password_hash != "s3cure-pass"
    assert verify_password("s3cure-pass", user.password_hash)


def test_created_user_can_log_in(client: TestClient, admin_headers: dict[str, str]) -> None:
    client.post(USERS_URL, json=NEW_USER, headers=admin_headers)

    response = client.post(
        "/api/auth/login", data={"username": NEW_USER["email"], "password": NEW_USER["password"]}
    )

    assert response.status_code == 200


def test_admin_can_create_another_admin(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.post(USERS_URL, json=NEW_USER | {"role": "admin"}, headers=admin_headers)

    assert response.status_code == 201
    assert response.json()["role"] == "admin"


def test_role_defaults_to_user(client: TestClient, admin_headers: dict[str, str]) -> None:
    payload = {"email": NEW_USER["email"], "password": NEW_USER["password"]}

    assert client.post(USERS_URL, json=payload, headers=admin_headers).json()["role"] == "user"


def test_duplicate_email_returns_409_case_insensitive(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    client.post(USERS_URL, json=NEW_USER, headers=admin_headers)

    again = NEW_USER | {"email": "ANALYST@amalitech.com"}
    response = client.post(USERS_URL, json=again, headers=admin_headers)

    assert response.status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"email": "not-an-email"}, id="invalid-email"),
        pytest.param({"password": "short"}, id="password-too-short"),
        pytest.param({"password": "x" * 129}, id="password-too-long"),
        pytest.param({"role": "superadmin"}, id="unknown-role"),
    ],
)
def test_invalid_input_returns_422(
    client: TestClient, admin_headers: dict[str, str], change: dict[str, str]
) -> None:
    response = client.post(USERS_URL, json=NEW_USER | change, headers=admin_headers)

    assert response.status_code == 422


# --- list ---


def test_admin_lists_users_without_password_hashes(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    client.post(USERS_URL, json=NEW_USER, headers=admin_headers)

    response = client.get(USERS_URL, headers=admin_headers)

    assert response.status_code == 200
    emails = [user["email"] for user in response.json()]
    assert emails == ["admin@amalitech.com", "analyst@amalitech.com"]
    assert "password_hash" not in response.text


def test_list_is_paginated(client: TestClient, admin_headers: dict[str, str]) -> None:
    for i in range(3):
        payload = NEW_USER | {"email": f"user{i}@amalitech.com"}
        client.post(USERS_URL, json=payload, headers=admin_headers)

    response = client.get(USERS_URL, params={"limit": 2, "offset": 1}, headers=admin_headers)

    assert [u["email"] for u in response.json()] == ["user0@amalitech.com", "user1@amalitech.com"]


# --- access control ---


@pytest.mark.parametrize("method", ["get", "post"])
def test_regular_user_gets_403(
    client: TestClient,
    make_user: Callable[..., User],
    token_for: Callable[[User], str],
    method: str,
) -> None:
    user = make_user(role=UserRole.USER)
    headers = {"Authorization": f"Bearer {token_for(user)}"}

    response = client.request(method, USERS_URL, json=NEW_USER, headers=headers)

    assert response.status_code == 403


@pytest.mark.parametrize("method", ["get", "post"])
def test_no_token_gets_401(client: TestClient, method: str) -> None:
    assert client.request(method, USERS_URL, json=NEW_USER).status_code == 401
