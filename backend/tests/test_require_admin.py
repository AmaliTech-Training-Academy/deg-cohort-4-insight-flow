from collections.abc import Callable, Iterator
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models import User, UserRole

URL = "/admin-only"


@pytest.fixture
def admin_client(db: Session) -> Iterator[TestClient]:
    """A tiny app with one route guarded by require_admin, as real admin routes will be."""
    test_app = FastAPI()

    @test_app.get(URL)
    def admin_only(user: Annotated[User, Depends(require_admin)]) -> dict[str, str]:
        return {"email": user.email}

    test_app.dependency_overrides[get_db] = lambda: db
    with TestClient(test_app) as client:
        yield client


def get_as(client: TestClient, token: str):
    return client.get(URL, headers={"Authorization": f"Bearer {token}"})


def test_admin_is_allowed(admin_client: TestClient, make_user: Callable[..., User], token_for: Callable[[User], str]) -> None:
    admin = make_user(email="admin@amalitech.com", role=UserRole.ADMIN)

    response = get_as(admin_client, token_for(admin))

    assert response.status_code == 200
    assert response.json() == {"email": "admin@amalitech.com"}


def test_regular_user_gets_403(admin_client: TestClient, make_user: Callable[..., User], token_for: Callable[[User], str]) -> None:
    user = make_user(role=UserRole.USER)

    response = get_as(admin_client, token_for(user))

    assert response.status_code == 403
    assert response.json() == {"detail": "Admin access required"}


def test_admin_demoted_after_login_gets_403(
    admin_client: TestClient,
    make_user: Callable[..., User],
    db: Session,
    token_for: Callable[[User], str],
) -> None:
    admin = make_user(role=UserRole.ADMIN)
    token_issued_as_admin = token_for(admin)
    admin.role = UserRole.USER
    db.commit()

    response = admin_client.get(
        URL, headers={"Authorization": f"Bearer {token_issued_as_admin}"}
    )

    assert response.status_code == 403


def test_no_token_gets_401_not_403(admin_client: TestClient) -> None:
    assert admin_client.get(URL).status_code == 401
