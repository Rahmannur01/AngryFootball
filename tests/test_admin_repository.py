import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.modules.admin import repository
from backend.modules.auth.models import UserDB, UserRole, UserStatus


class AsyncSessionAdapter:
    """Run async repository methods against synchronous in-memory SQLite."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, instance) -> None:
        self.session.add(instance)

    async def scalar(self, statement):
        return self.session.scalar(statement)

    async def commit(self) -> None:
        self.session.commit()

    async def rollback(self) -> None:
        self.session.rollback()


def _create_session() -> tuple[Session, AsyncSessionAdapter]:
    engine = create_engine("sqlite:///:memory:")
    UserDB.__table__.create(engine)
    session = Session(engine, expire_on_commit=False)
    return session, AsyncSessionAdapter(session)


def test_update_user_changes_only_allowed_fields() -> None:
    asyncio.run(_test_update_user_changes_only_allowed_fields())


async def _test_update_user_changes_only_allowed_fields() -> None:
    session, db = _create_session()
    try:
        user = UserDB(
            username="managed-user",
            email="old@example.com",
            hashed_password="original-hash",
            status=UserStatus.ACTIVE,
            role=UserRole.USER,
        )
        db.add(user)
        await db.commit()

        updated_user = await repository.update_user(
            db,
            user.id,
            updates={
                "username": "renamed-user",
                "email": "new@example.com",
                "status": UserStatus.BLOCKED,
                "role": UserRole.ADMIN,
            },
        )

        assert updated_user.username == "renamed-user"
        assert updated_user.email == "new@example.com"
        assert updated_user.status == UserStatus.BLOCKED
        assert updated_user.role == UserRole.ADMIN
        assert updated_user.hashed_password == "original-hash"
    finally:
        session.close()


def test_update_user_rejects_password_change() -> None:
    asyncio.run(_test_update_user_rejects_password_change())


async def _test_update_user_rejects_password_change() -> None:
    session, db = _create_session()
    try:
        with pytest.raises(repository.InvalidUserUpdateError):
            await repository.update_user(
                db,
                1,
                updates={"hashed_password": "replacement-hash"},
            )
    finally:
        session.close()


def test_update_user_reports_missing_user() -> None:
    asyncio.run(_test_update_user_reports_missing_user())


async def _test_update_user_reports_missing_user() -> None:
    session, db = _create_session()
    try:
        with pytest.raises(repository.UserNotFoundError):
            await repository.update_user(
                db,
                999,
                updates={"status": UserStatus.BLOCKED},
            )
    finally:
        session.close()
