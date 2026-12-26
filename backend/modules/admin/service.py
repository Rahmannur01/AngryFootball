from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from backend.modules.admin import repository
from backend.modules.auth.models import UserDB


class AdminServiceError(RuntimeError):
    pass


class SelfModificationError(AdminServiceError):
    pass


class InvalidUserUpdateError(AdminServiceError):
    pass


class UserNotFoundError(AdminServiceError):
    pass


class UserIdentityConflictError(AdminServiceError):
    pass


async def get_users(
    db: AsyncSession,
    *,
    admin_id: int,
    offset: int,
    limit: int,
) -> list[UserDB]:
    try:
        return await repository.get_all_users(
            db,
            admin_id=admin_id,
            offset=offset,
            limit=limit,
        )
    except repository.AdminRepositoryError as error:
        raise AdminServiceError(str(error)) from error


async def update_user(
    db: AsyncSession,
    *,
    admin_id: int,
    user_id: int,
    updates: dict[str, object],
) -> UserDB:
    if admin_id == user_id and {"status", "role"} & updates.keys():
        raise SelfModificationError(
            "Нельзя изменять собственную роль или статус"
        )

    try:
        user = await repository.update_user(
            db,
            user_id,
            updates=updates,
        )
        await db.commit()
    except repository.InvalidUserUpdateError as error:
        raise InvalidUserUpdateError(str(error)) from error
    except repository.UserNotFoundError as error:
        raise UserNotFoundError(str(error)) from error
    except repository.UserIdentityConflictError as error:
        raise UserIdentityConflictError(str(error)) from error
    except repository.AdminRepositoryError as error:
        raise AdminServiceError(str(error)) from error
    except SQLAlchemyError as error:
        await db.rollback()
        raise AdminServiceError(
            "Не удалось сохранить данные пользователя"
        ) from error

    return user
