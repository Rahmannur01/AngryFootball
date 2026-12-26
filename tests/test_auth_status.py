import asyncio
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from backend.modules.auth import schemas, service
from backend.modules.auth.models import UserRole, UserStatus


def _user(status: UserStatus) -> schemas.User:
    return schemas.User(
        id=1,
        username="status-user",
        status=status,
        role=UserRole.USER,
        created_date=datetime.now(UTC),
    )


def test_active_user_is_allowed() -> None:
    user = _user(UserStatus.ACTIVE)

    assert asyncio.run(service.get_current_active_user(user)) is user


def test_blocked_user_is_rejected() -> None:
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            service.get_current_active_user(_user(UserStatus.BLOCKED))
        )

    assert error.value.status_code == 400
