"""Authentication logic, kept out of the routes."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, verify_password
from app.models import User


def normalize_email(email: str) -> str:
    """Emails are stored lowercase, so compare them the same way."""
    return email.strip().lower()


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """Return the active user whose email and password match, otherwise None.

    Every failure looks the same to the caller, and an unknown email still
    runs one password check so response time doesn't reveal which emails exist.
    """
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        verify_password(password, DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash) or not user.is_active:
        return None
    return user
