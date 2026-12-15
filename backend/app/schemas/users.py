"""Request shapes for admin user management."""

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models import UserRole
from app.services.auth import normalize_email


class UserCreate(BaseModel):
    """What an admin sends to create an account. The password is write-only."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.USER

    @field_validator("email", mode="before")
    @classmethod
    def _normalize(cls, value: object) -> object:
        return normalize_email(value) if isinstance(value, str) else value
