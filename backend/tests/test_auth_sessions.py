from collections.abc import Callable

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuthSession, User

LOGIN_URL = "/api/auth/login"
REFRESH_URL = "/api/auth/refresh"
ME_URL = "/api/auth/me"


def login(client: TestClient) -> dict[str, str]:
    response = client.post(LOGIN_URL, data={"username": "user@amalitech.com", "password": "password123"})
    assert response.status_code == 200
    return response.json()


def sid_of(token: str) -> str:
    return jwt.decode(token, options={"verify_signature": False})["sid"]


def me(client: TestClient, access_token: str):
    return client.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"})


def revoke(db: Session, session_id: str) -> None:
    db.get(AuthSession, session_id).revoked = True
    db.commit()


def test_login_starts_a_session_shared_by_both_tokens(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    user = make_user()

    tokens = login(client)

    session = db.scalars(select(AuthSession)).one()
    assert session.user_id == user.id and not session.revoked
    assert sid_of(tokens["access_token"]) == sid_of(tokens["refresh_token"]) == session.id


def test_refresh_stays_in_the_same_session(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    old = login(client)

    new = client.post(REFRESH_URL, json={"refresh_token": old["refresh_token"]}).json()

    assert sid_of(new["access_token"]) == sid_of(new["refresh_token"]) == sid_of(old["access_token"])


def test_revoked_session_blocks_its_access_token_immediately(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    make_user()
    tokens = login(client)
    assert me(client, tokens["access_token"]).status_code == 200

    revoke(db, sid_of(tokens["access_token"]))

    assert me(client, tokens["access_token"]).status_code == 401


def test_revoked_session_blocks_its_refresh_token(
    client: TestClient, make_user: Callable[..., User], db: Session
) -> None:
    make_user()
    tokens = login(client)

    revoke(db, sid_of(tokens["refresh_token"]))

    response = client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    assert response.status_code == 401


def test_refresh_token_reuse_also_kills_live_access_tokens(
    client: TestClient, make_user: Callable[..., User]
) -> None:
    make_user()
    stolen = login(client)["refresh_token"]
    legit = client.post(REFRESH_URL, json={"refresh_token": stolen}).json()
    assert me(client, legit["access_token"]).status_code == 200

    client.post(REFRESH_URL, json={"refresh_token": stolen})  # reuse detected

    assert me(client, legit["access_token"]).status_code == 401
