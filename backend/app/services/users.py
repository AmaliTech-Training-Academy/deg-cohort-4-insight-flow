"""User management logic (admin only), kept out of the routes."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import User
from app.schemas.users import UserCreate


class EmailTakenError(Exception):
    """A user with this email already exists."""


def create_user(db: Session, data: UserCreate) -> User:
    """Create a user with a hashed password. Raises EmailTakenError on a duplicate email."""
    if db.scalar(select(User.id).where(User.email == data.email)) is not None:
        raise EmailTakenError
    user = User(email=data.email, password_hash=hash_password(data.password), role=data.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two admins creating the same email at the same moment
        db.rollback()
        raise EmailTakenError from None
    db.refresh(user)
    return user


def list_users(db: Session, limit: int, offset: int) -> list[User]:
    """One page of users, oldest first."""
    return list(db.scalars(select(User).order_by(User.id).limit(limit).offset(offset)))
