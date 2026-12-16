"""Authentication logic, kept out of the routes."""

from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import (
    DUMMY_HASH,
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    verify_password,
)
from app.models import AuthSession, RefreshToken, User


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


def issue_refresh_token(db: Session, user_id: int, session_id: str) -> str:
    """Create a refresh token and record its jti so it can be rotated or revoked later."""
    token, jti, expires_at = create_refresh_token(user_id, session_id)
    db.add(RefreshToken(jti=jti, user_id=user_id, session_id=session_id, expires_at=expires_at))
    db.commit()
    return token


def start_session(db: Session, user_id: int) -> tuple[str, str]:
    """Begin a login session and return its (access_token, refresh_token)."""
    session = AuthSession(id=str(uuid4()), user_id=user_id)
    db.add(session)
    db.flush()
    return create_access_token(user_id, session.id), issue_refresh_token(db, user_id, session.id)


def end_session(db: Session, session: AuthSession) -> None:
    """Log out one device: its access and refresh tokens stop working immediately."""
    session.revoked = True
    db.execute(
        update(RefreshToken).where(RefreshToken.session_id == session.id).values(revoked=True)
    )
    db.commit()


def revoke_all_sessions(db: Session, user_id: int) -> None:
    """End every session of the user: all their access and refresh tokens stop working."""
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked.is_(False))
        .values(revoked=True)
    )
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
        .values(revoked=True)
    )
    db.commit()


def rotate_refresh_token(db: Session, refresh_token: str) -> tuple[str, str] | None:
    """Swap a valid refresh token for a new (access, refresh) pair in the same session, or None.

    Each refresh token works once. If a used one comes back, it was copied: we can't
    tell the attacker from the user, so every session of that user is revoked.
    """
    try:
        user_id, jti, session_id = decode_refresh_token(refresh_token)
    except TokenError:
        return None
    # Row lock: two concurrent requests with the same token can't both succeed.
    stored = db.get(RefreshToken, jti, with_for_update=True)
    if stored is None or stored.user_id != user_id or stored.session_id != session_id:
        return None
    if stored.revoked:
        return None
    if stored.used:
        revoke_all_sessions(db, user_id)
        return None
    session = db.get(AuthSession, session_id)
    user = db.get(User, user_id)
    if session is None or session.revoked or user is None or not user.is_active:
        return None
    stored.used = True
    return create_access_token(user_id, session_id), issue_refresh_token(db, user_id, session_id)
