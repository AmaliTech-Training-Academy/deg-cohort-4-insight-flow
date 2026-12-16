"""User management logic (admin only), kept out of the routes."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import User
from app.schemas.users import UserCreate, UserUpdate


class EmailTakenError(Exception):
    """A user with this email already exists."""


class UserNotFoundError(Exception):
    """No user with this id."""


class SelfLockoutError(Exception):
    """An admin tried to disable or demote their own account."""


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


def update_user(db: Session, user_id: int, data: UserUpdate, acting_admin: User) -> User:
    """Change a user's role and/or active status. A disabled user is locked out at once,
    because every request reloads the user and checks is_active."""
    user = db.get(User, user_id)
    if user is None:
        raise UserNotFoundError
    if user.id == acting_admin.id and (
        data.is_active is False or (data.role is not None and data.role != user.role)
    ):
        raise SelfLockoutError
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    db.commit()
    db.refresh(user)
    return user
