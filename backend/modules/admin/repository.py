from collections.abc import Mapping

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.modules.auth import models as auth_model


EDITABLE_USER_FIELDS = frozenset(
    {
        "username",
        "email",
        "status",
        "role",
        "avatar_url",
    }
)


class AdminRepositoryError(RuntimeError):
    pass


class InvalidUserUpdateError(AdminRepositoryError):
    pass


class UserNotFoundError(AdminRepositoryError):
    pass


class UserIdentityConflictError(AdminRepositoryError):
    pass


class UserWriteError(AdminRepositoryError):
    pass


async def get_all_users(
    db: AsyncSession,
    *,
    admin_id: int,
    offset: int = 0,
    limit: int = 100,
) -> list[auth_model.UserDB]:
    statement = (
        select(auth_model.UserDB)
        .where(auth_model.UserDB.id != admin_id)
        .order_by(auth_model.UserDB.id)
        .offset(offset)
        .limit(limit)
    )

    try:
        return list((await db.scalars(statement)).all())
    except SQLAlchemyError as error:
        await db.rollback()
        raise AdminRepositoryError(
            "Не удалось получить пользователей"
        ) from error


async def update_user(
    db: AsyncSession,
    user_id: int,
    *,
    updates: Mapping[str, object],
) -> auth_model.UserDB:
    """Update administrator-editable user fields without committing."""

    if isinstance(user_id, bool) or user_id <= 0:
        raise InvalidUserUpdateError(
            "Идентификатор пользователя должен быть положительным числом"
        )
    if not updates:
        raise InvalidUserUpdateError("Не переданы данные для изменения")

    forbidden_fields = set(updates) - EDITABLE_USER_FIELDS
    if forbidden_fields:
        fields = ", ".join(sorted(forbidden_fields))
        raise InvalidUserUpdateError(
            f"Изменение полей запрещено: {fields}"
        )

    statement = (
        update(auth_model.UserDB)
        .where(auth_model.UserDB.id == user_id)
        .values(**dict(updates))
        .returning(auth_model.UserDB)
    )

    try:
        user = await db.scalar(statement)
    except IntegrityError as error:
        await db.rollback()
        raise UserIdentityConflictError(
            "Пользователь с таким никнеймом или email уже существует"
        ) from error
    except SQLAlchemyError as error:
        await db.rollback()
        raise UserWriteError(
            "Не удалось изменить данные пользователя"
        ) from error

    if user is None:
        raise UserNotFoundError("Пользователь не найден")

    return user
