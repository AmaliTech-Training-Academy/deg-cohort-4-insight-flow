"""Shared test setup. Runs before any test module imports the app."""

import os

# Fixed test settings: tests never depend on a developer's .env.
# Real environment variables take priority over .env, so these win.
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@localhost:5432/test"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256-signing"
os.environ["ACCESS_TOKEN_MINUTES"] = "15"
os.environ["CORS_ORIGINS"] = '["http://testserver"]'
os.environ["ALLOWED_HOSTS"] = '["testserver"]'  # the Host header TestClient sends

from collections.abc import Callable, Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.rate_limit import reset_rate_limits  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserRole  # noqa: E402
from app.services.auth import start_session  # noqa: E402


@pytest.fixture
def db() -> Iterator[Session]:
    """A fresh in-memory database per test (StaticPool keeps one shared connection)."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        # SQLite has no schemas: put the "staging" tables in the default one.
        execution_options={"schema_translate_map": {"staging": None}},
    )
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """Test client whose routes use the test database."""
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    def _make_user(
        email: str = "user@amalitech.com",
        password: str = "password123",
        role: UserRole = UserRole.USER,
        is_active: bool = True,
    ) -> User:
        user = User(
            email=email, password_hash=hash_password(password), role=role, is_active=is_active
        )
        db.add(user)
        db.commit()
        return user

    return _make_user


@pytest.fixture
def token_for(db: Session) -> Callable[[User], str]:
    """An access token from a real login session for the given user."""

    def _token_for(user: User) -> str:
        access_token, _ = start_session(db, user.id)
        return access_token

    return _token_for


@pytest.fixture(autouse=True)
def _reset_rate_limits() -> None:
    """Every test starts with fresh login-attempt counters."""
    reset_rate_limits()
