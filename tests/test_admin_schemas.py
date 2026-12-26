from datetime import datetime

import pytest
from pydantic import ValidationError

from backend.modules.admin.schemas import AdminUserResponse, AdminUserUpdate
from backend.modules.auth.models import UserDB, UserRole, UserStatus


def test_admin_user_response_does_not_expose_password() -> None:
    user = UserDB(
        id=1,
        username="player_one",
        email="player@example.com",
        hashed_password="secret-hash",
        status=UserStatus.ACTIVE,
        role=UserRole.USER,
        created_date=datetime(2026, 1, 1),
    )

    response = AdminUserResponse.model_validate(user)

    assert response.model_dump() == {
        "id": 1,
        "username": "player_one",
        "email": "player@example.com",
        "status": UserStatus.ACTIVE,
        "role": UserRole.USER,
        "avatar_url": None,
        "created_date": datetime(2026, 1, 1),
    }
    assert "hashed_password" not in AdminUserResponse.model_fields


def test_admin_user_update_accepts_partial_update() -> None:
    update = AdminUserUpdate(
        username="  Player_Two  ",
        status=UserStatus.BLOCKED,
    )

    assert update.model_dump(exclude_unset=True) == {
        "username": "Player_Two",
        "status": UserStatus.BLOCKED,
    }


@pytest.mark.parametrize("payload", [{}, {"password": "new-password"}])
def test_admin_user_update_rejects_empty_or_forbidden_data(
    payload: dict[str, str],
) -> None:
    with pytest.raises(ValidationError):
        AdminUserUpdate.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"username": None},
        {"status": None},
        {"role": None},
    ],
)
def test_admin_user_update_rejects_null_required_fields(
    payload: dict[str, None],
) -> None:
    with pytest.raises(ValidationError):
        AdminUserUpdate.model_validate(payload)
