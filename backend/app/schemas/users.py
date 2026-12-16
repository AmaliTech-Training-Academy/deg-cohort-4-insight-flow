"""Request shapes for admin user management."""

from typing import Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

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


class UserUpdate(BaseModel):
    """What an admin may change on an account: only role and active status."""

    model_config = ConfigDict(extra="forbid")  # email/password can't be changed here

    role: UserRole | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _at_least_one_change(self) -> Self:
        if self.role is None and self.is_active is None:
            raise ValueError("Provide role and/or is_active")
        return self
