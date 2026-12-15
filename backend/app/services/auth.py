"""Authentication logic, kept out of the routes."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, create_refresh_token, verify_password
from app.models import RefreshToken, User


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


def issue_refresh_token(db: Session, user_id: int) -> str:
    """Create a refresh token and record its jti so it can be rotated or revoked later."""
    token, jti, expires_at = create_refresh_token(user_id)
    db.add(RefreshToken(jti=jti, user_id=user_id, expires_at=expires_at))
    db.commit()
    return token
