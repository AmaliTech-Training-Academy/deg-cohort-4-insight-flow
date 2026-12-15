"""Auth endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.core.rate_limit import limit_login_attempts
from app.core.security import create_access_token
from app.db.session import get_db
from app.models import User
from app.schemas.auth import TokenResponse, UserResponse
from app.services.auth import authenticate_user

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
    """Exchange email (form field `username`) and password for an access token."""
    user = authenticate_user(db, form.username, form.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser) -> User:
    """The logged-in user's profile."""
    return user
