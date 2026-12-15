from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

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

    user_id, jti = decode_refresh_token(tokens["refresh_token"])
    assert user_id == user.id
    stored = db.get(RefreshToken, jti)
    assert stored is not None
    assert stored.user_id == user.id
    assert not stored.used and not stored.revoked
    expires_in = stored.expires_at.replace(tzinfo=UTC) - datetime.now(UTC)
    assert timedelta(days=6, hours=23) < expires_in <= timedelta(days=7)
