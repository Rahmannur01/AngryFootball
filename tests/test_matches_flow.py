import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import backend.modules.model_registry  # noqa: F401
from backend.database import Base
from backend.modules.auth.models import UserDB
from backend.modules.catalog.models import Footballer
from backend.modules.lineup.models import Bus, UserBus
from backend.modules.matches import repository, service
from backend.modules.team.models import UserFootballer


class AsyncSessionAdapter:
    """Run async repository methods against synchronous in-memory SQLite."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_bind(self):
        return self.session.get_bind()

    def add(self, instance) -> None:
        self.session.add(instance)

    def add_all(self, instances) -> None:
        self.session.add_all(instances)

    async def execute(self, statement):
        return self.session.execute(statement)

    async def flush(self) -> None:
        self.session.flush()

    async def commit(self) -> None:
        self.session.commit()

    async def rollback(self) -> None:
        self.session.rollback()

    async def refresh(self, instance) -> None:
        self.session.refresh(instance)


def test_match_freezes_current_partial_lineup_and_checks_owner() -> None:
    asyncio.run(_test_match_freezes_current_partial_lineup_and_checks_owner())


async def _test_match_freezes_current_partial_lineup_and_checks_owner() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sync_session = Session(engine, expire_on_commit=False)
    session = AsyncSessionAdapter(sync_session)

    try:
        attacker = UserDB(username="attacker", disabled=False)
        defender = UserDB(username="defender", disabled=False)
        stranger = UserDB(username="stranger", disabled=False)
        bus = Bus(code="test_bus", name="Тестовый автобус")
        session.add_all([attacker, defender, stranger, bus])
        await session.flush()

        session.add_all(
            [
                UserBus(user_id=attacker.id, bus_id=bus.id),
                UserBus(user_id=defender.id, bus_id=bus.id),
            ]
        )

        placed_players = []
        for index in range(4):
            footballer = Footballer(
                api_football_id=10_000 + index,
                name_en=f"Player {index}",
                name_ru=None,
                age=25,
                position="Defender",
                number=index,
                photo=None,
            )
            session.add(footballer)
            await session.flush()
            placed = UserFootballer(
                user_id=defender.id,
                footballer_id=footballer.id,
                character_type_id=1,
                slot_id=index + 1,
            )
            session.add(placed)
            placed_players.append(placed)
        await session.commit()

        defender.disabled = True
        await session.commit()
        with pytest.raises(service.OpponentNotFoundError):
            await service.search_match(session, attacker.id)
        defender.disabled = False
        await session.commit()

        created = await service.search_match(session, attacker.id)
        assert created.match_key is not None
        assert created.opponent.username == defender.username
        assert created.opponent.avatar_url == defender.avatar_url

        placed_players[0].slot_id = None
        await session.commit()

        owned = await service.get_match(
            session,
            created.match_key,
            attacker.id,
        )
        assert owned.match_key == created.match_key
        assert owned.opponent.username == defender.username
        assert owned.defense.bus_id == bus.id
        assert len(owned.defense.players) == 4

        with pytest.raises(repository.MatchNotFoundError):
            await service.get_match(
                session,
                created.match_key,
                defender.id,
            )

        with pytest.raises(repository.MatchNotFoundError):
            await service.get_match(
                session,
                created.match_key,
                stranger.id,
            )
    finally:
        sync_session.close()
        engine.dispose()
