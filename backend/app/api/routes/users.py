"""Admin-only user management. There is no self-registration: admins create accounts."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models import User
from app.schemas.auth import UserResponse
from app.schemas.users import UserCreate
from app.services.users import EmailTakenError, create_user, list_users

# Every route here requires a logged-in ADMIN (401 without a token, 403 for a USER).
router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(require_admin)])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create(data: UserCreate, db: DbSession) -> User:
    """Create a user account."""
    try:
        return create_user(db, data)
    except EmailTakenError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists"
        ) from None


@router.get("", response_model=list[UserResponse])
def list_all(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[User]:
    """List users, paginated with limit and offset."""
    return list_users(db, limit, offset)
