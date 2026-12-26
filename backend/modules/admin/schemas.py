from datetime import datetime
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from backend.modules.auth.models import UserRole, UserStatus
from backend.modules.auth.validators import (
    normalize_email,
    normalize_username,
    validate_email_length,
    validate_username,
)


class AdminUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str | None = None
    status: UserStatus
    role: UserRole
    avatar_url: str | None = None
    created_date: datetime


class AdminUserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str | None = None
    email: EmailStr | None = None
    status: UserStatus | None = None
    role: UserRole | None = None
    avatar_url: str | None = Field(default=None, max_length=500)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username_field(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_username(value)
        return value

    @field_validator("username")
    @classmethod
    def validate_username_field(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Никнейм не может быть пустым.")
        return validate_username(value)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email_field(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_email(value)
        return value

    @field_validator("email")
    @classmethod
    def validate_email_field(cls, value: EmailStr | None) -> EmailStr | None:
        if value is not None:
            validate_email_length(str(value))
        return value

    @field_validator("status", "role")
    @classmethod
    def validate_required_enum_field(cls, value: object) -> object:
        if value is None:
            raise ValueError("Поле не может быть пустым.")
        return value

    @model_validator(mode="after")
    def validate_at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Не переданы данные для изменения.")
        return self
