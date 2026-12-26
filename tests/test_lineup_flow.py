import asyncio

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import backend.modules.model_registry  # noqa: F401
from backend.database import Base
from backend.modules.auth.models import UserDB, UserStatus
from backend.modules.catalog.models import Footballer
from backend.modules.lineup import repository, schemas
from backend.modules.lineup.models import Bus, UserBus
from backend.modules.team.models import UserFootballer


class AsyncSessionAdapter:
    """Run async repository methods against synchronous in-memory SQLite."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_bind(self):
        return self.session.get_bind()

    def add_all(self, instances) -> None:
        self.session.add_all(instances)

    async def execute(self, statement):
        return self.session.execute(statement)

    async def scalar(self, statement):
        return self.session.scalar(statement)

    async def scalars(self, statement):
        return self.session.scalars(statement)

    async def flush(self) -> None:
        self.session.flush()

    async def commit(self) -> None:
        self.session.commit()

    async def rollback(self) -> None:
        self.session.rollback()


def test_lineup_request_requires_all_ten_players() -> None:
    with pytest.raises(ValidationError):
        schemas.ReplaceLineupSlotsRequest(
            bus_id=1,
            players=[
                {"footballer_id": index, "slot_id": index}
                for index in range(1, 10)
            ],
        )


def test_bus_and_lineup_are_saved_atomically() -> None:
    asyncio.run(_test_bus_and_lineup_are_saved_atomically())


async def _test_bus_and_lineup_are_saved_atomically() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sync_session = Session(engine, expire_on_commit=False)
    session = AsyncSessionAdapter(sync_session)

    try:
        user = UserDB(username="lineup-user", status=UserStatus.ACTIVE)
        first_bus = Bus(code="lineup_bus_1", name="Автобус 1")
        second_bus = Bus(code="lineup_bus_2", name="Автобус 2")
        session.add_all([user, first_bus, second_bus])
        await session.flush()

        footballers = []
        for index in range(10):
            footballer = Footballer(
                api_football_id=20_000 + index,
                name_en=f"Lineup Player {index}",
                name_ru=None,
                age=25,
                position="Defender",
                number=index,
                photo=None,
            )
            sync_session.add(footballer)
            await session.flush()
            footballers.append(
                UserFootballer(
                    user_id=user.id,
                    footballer_id=footballer.id,
                    character_type_id=1,
                    slot_id=index + 1,
                )
            )

        session.add_all([
            UserBus(user_id=user.id, bus_id=first_bus.id),
            *footballers,
        ])
        await session.commit()

        reversed_slots = {
            footballer.footballer_id: 10 - index
            for index, footballer in enumerate(footballers)
        }
        saved_bus, saved_players = (
            await repository.replace_user_lineup_slots(
                session,
                user.id,
                second_bus.id,
                reversed_slots,
            )
        )

        assert saved_bus.bus_id == second_bus.id
        assert saved_bus.is_lineup_ready is True
        assert len(saved_players) == 10

        persisted_bus_id = sync_session.scalar(
            select(UserBus.bus_id).where(UserBus.user_id == user.id)
        )
        persisted_ready = sync_session.scalar(
            select(UserBus.is_lineup_ready).where(
                UserBus.user_id == user.id
            )
        )
        persisted_slots = dict(
            sync_session.execute(
                select(
                    UserFootballer.footballer_id,
                    UserFootballer.slot_id,
                ).where(UserFootballer.user_id == user.id)
            ).all()
        )
        assert persisted_bus_id == second_bus.id
        assert persisted_ready is True
        assert persisted_slots == reversed_slots

        invalid_slots = dict(reversed_slots)
        removed_id = next(iter(invalid_slots))
        removed_slot = invalid_slots.pop(removed_id)
        invalid_slots[999_999] = removed_slot

        with pytest.raises(repository.FootballerNotOwnedError):
            await repository.replace_user_lineup_slots(
                session,
                user.id,
                first_bus.id,
                invalid_slots,
            )

        persisted_bus_id = sync_session.scalar(
            select(UserBus.bus_id).where(UserBus.user_id == user.id)
        )
        persisted_ready = sync_session.scalar(
            select(UserBus.is_lineup_ready).where(
                UserBus.user_id == user.id
            )
        )
        persisted_slots = dict(
            sync_session.execute(
                select(
                    UserFootballer.footballer_id,
                    UserFootballer.slot_id,
                ).where(UserFootballer.user_id == user.id)
            ).all()
        )
        assert persisted_bus_id == second_bus.id
        assert persisted_ready is True
        assert persisted_slots == reversed_slots
    finally:
        sync_session.close()
        engine.dispose()
