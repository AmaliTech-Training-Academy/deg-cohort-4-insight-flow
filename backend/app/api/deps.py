"""Shared route dependencies: who is calling, and are they allowed."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import TokenError, decode_access_token
from app.db.session import get_db
from app.models import AuthSession, User, UserRole

# Reads "Authorization: Bearer <token>"; tokenUrl makes the Authorize button work in /docs.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

_credentials_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_session(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthSession:
    """The open login session the access token belongs to."""
    try:
        user_id, session_id = decode_access_token(token)
    except TokenError:
        raise _credentials_error from None
    session = db.get(AuthSession, session_id)
    if session is None or session.revoked or session.user_id != user_id:
        raise _credentials_error
    return session


CurrentSession = Annotated[AuthSession, Depends(get_current_session)]


def get_current_user(
    session: CurrentSession,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """The active user behind the current session.

    Role, active status and session status all come fresh from the DB on every request,
    so logout, deactivation or a role change take effect immediately.
    """
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise _credentials_error
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    """Allow only admins. Runs after get_current_user, so 401 comes before 403."""
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
