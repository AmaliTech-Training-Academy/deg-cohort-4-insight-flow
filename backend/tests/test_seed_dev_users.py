from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.models import User, UserRole
from scripts.seed_dev_users import DEV_PASSWORD, SeedRefusedError, seed_dev_users


@pytest.fixture
def db() -> Iterator[Session]:
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


def users_by_email(db: Session) -> dict[str, User]:
    return {user.email: user for user in db.scalars(select(User))}


def test_creates_the_admin_and_user_accounts(db: Session) -> None:
    created = seed_dev_users(db, environment="dev")

    users = users_by_email(db)
    assert sorted(created) == ["admin@amalitech.com", "user@amalitech.com"]
    assert users["admin@amalitech.com"].role == UserRole.ADMIN
    assert users["user@amalitech.com"].role == UserRole.USER
    for user in users.values():
        assert user.is_active
        assert user.password_hash != DEV_PASSWORD
        assert verify_password(DEV_PASSWORD, user.password_hash)


def test_running_twice_creates_nothing_new(db: Session) -> None:
    seed_dev_users(db, environment="dev")

    created_again = seed_dev_users(db, environment="dev")

    assert created_again == []
    assert len(users_by_email(db)) == 2


def test_never_overwrites_an_existing_password(db: Session) -> None:
    db.add(User(email="admin@amalitech.com", password_hash=hash_password("my-own-password")))
    db.commit()

    seed_dev_users(db, environment="dev")

    admin = users_by_email(db)["admin@amalitech.com"]
    assert verify_password("my-own-password", admin.password_hash)


@pytest.mark.parametrize("environment", ["prod", "test"])
def test_refuses_to_run_outside_dev(db: Session, environment: str) -> None:
    with pytest.raises(SeedRefusedError):
        seed_dev_users(db, environment=environment)

    assert users_by_email(db) == {}
