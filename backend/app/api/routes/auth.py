"""Auth endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.api.deps import CurrentSession, CurrentUser, get_current_user
from app.core.rate_limit import (
    check_account_not_locked,
    limit_login_attempts,
    record_failed_login,
)
from app.db.session import get_db
from app.models import User
from app.schemas.auth import RefreshRequest, TokenResponse, UserResponse
from app.services.auth import (
    authenticate_user,
    end_session,
    revoke_all_sessions,
    rotate_refresh_token,
    start_session,
)

# Public: no token needed. Keep this list short and deliberate.
public_router = APIRouter(prefix="/auth", tags=["auth"])

# Protected: every route added here requires a valid access token.
router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(get_current_user)])


@public_router.post(
    "/login", response_model=TokenResponse, dependencies=[Depends(limit_login_attempts)]
)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """Exchange email (form field `username`) and password for an access token.

    429 after 5 attempts a minute from one IP, or 10 failed logins in 15 minutes
    for one email (see app.core.rate_limit).
    """
    check_account_not_locked(form.username)
    user = authenticate_user(db, form.username, form.password)
    if user is None:
        record_failed_login(form.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token, refresh_token = start_session(db, user.id)
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@public_router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Annotated[Session, Depends(get_db)]) -> TokenResponse:
    """Exchange a refresh token (usable once) for a new access + refresh token pair."""
    tokens = rotate_refresh_token(db, body.refresh_token)
    if tokens is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token, refresh_token = tokens
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser) -> User:
    """The logged-in user's profile."""
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(session: CurrentSession, db: Annotated[Session, Depends(get_db)]) -> Response:
    """End this session: its access and refresh tokens stop working immediately."""
    end_session(db, session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(user: CurrentUser, db: Annotated[Session, Depends(get_db)]) -> Response:
    """End every session of the current user, on all devices."""
    revoke_all_sessions(db, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
