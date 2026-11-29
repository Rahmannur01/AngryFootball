import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import backend.modules.model_registry  # noqa: F401
from backend.database import Base
from backend.modules.auth.models import UserDB
from backend.modules.catalog.models import Footballer
from backend.modules.lineup.models import Bus, UserBus
from backend.modules.matches import repository, rules, schemas, service
from backend.modules.matches.models import Match, MatchShotStatus, MatchStatus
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

    async def scalar(self, statement):
        return self.session.scalar(statement)

    async def flush(self) -> None:
        self.session.flush()

    async def commit(self) -> None:
        self.session.commit()

    async def rollback(self) -> None:
        self.session.rollback()

    async def refresh(self, instance) -> None:
        self.session.refresh(instance)


def test_match_freezes_complete_lineup_and_checks_owner() -> None:
    asyncio.run(_test_match_freezes_complete_lineup_and_checks_owner())


async def _test_match_freezes_complete_lineup_and_checks_owner() -> None:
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

        attacker_bus = UserBus(
            user_id=attacker.id,
            bus_id=bus.id,
            is_lineup_ready=False,
        )
        session.add_all(
            [
                attacker_bus,
                UserBus(
                    user_id=defender.id,
                    bus_id=bus.id,
                    is_lineup_ready=True,
                ),
            ]
        )

        placed_players = []
        for index in range(10):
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

        with pytest.raises(service.LineupNotReadyError):
            await service.search_match(session, attacker.id)
        attacker_bus.is_lineup_ready = True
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
        assert len(owned.defense.players) == 10

        started_history = await service.get_match_history(
            session,
            attacker.id,
        )
        assert len(started_history.matches) == 1
        started_match = started_history.matches[0]
        assert started_match.match_key == created.match_key
        assert started_match.status == MatchStatus.CREATED
        assert started_match.completed_at is None
        assert started_match.shots_count == 0
        assert started_match.goals_scored == 0
        assert started_match.initial_objects is None
        assert started_match.objects_remaining is None
        assert started_match.objects_destroyed is None
        assert started_match.initial_footballers is None
        assert started_match.footballers_remaining is None
        assert started_match.footballers_defeated is None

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

        first_payload = schemas.MatchShotCreateRequest(
            sequence=1,
            goal_scored=False,
            objects_remaining=12,
            footballers_remaining=10,
        )
        with pytest.raises(service.MatchShotSequenceError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                first_payload,
            )

        initial_payload = schemas.MatchShotCreateRequest(
            sequence=0,
            goal_scored=False,
            objects_remaining=15,
            footballers_remaining=10,
        )
        initial_state = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            initial_payload,
        )
        assert initial_state.sequence == 0
        assert initial_state.goal_scored is False
        assert initial_state.status == MatchShotStatus.START
        assert initial_state.match_status == MatchStatus.CREATED

        with pytest.raises(service.MatchAlreadyStartedError):
            await service.get_match(
                session,
                created.match_key,
                attacker.id,
            )

        repeated_start = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            initial_payload,
        )
        assert repeated_start.id == initial_state.id

        with pytest.raises(service.MatchShotConflictError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    sequence=0,
                    goal_scored=False,
                    objects_remaining=14,
                    footballers_remaining=10,
                ),
            )

        with pytest.raises(repository.MatchNotFoundError):
            await service.record_match_shot(
                session,
                created.match_key,
                stranger.id,
                initial_payload,
            )

        first_shot = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            first_payload,
        )
        assert first_shot.sequence == 1
        assert first_shot.status == MatchShotStatus.SHOT
        assert first_shot.match_status == MatchStatus.CREATED

        repeated_shot = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            first_payload,
        )
        assert repeated_shot.id == first_shot.id

        with pytest.raises(service.MatchShotConflictError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    sequence=1,
                    goal_scored=True,
                    objects_remaining=12,
                    footballers_remaining=10,
                ),
            )

        with pytest.raises(service.MatchShotSequenceError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    sequence=3,
                    goal_scored=False,
                    objects_remaining=10,
                    footballers_remaining=9,
                ),
            )

        with pytest.raises(service.MatchShotConflictError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    sequence=2,
                    goal_scored=False,
                    objects_remaining=13,
                    footballers_remaining=10,
                ),
            )

        with pytest.raises(repository.MatchNotFoundError):
            await service.record_match_shot(
                session,
                created.match_key,
                stranger.id,
                first_payload,
            )

        goal_payload = schemas.MatchShotCreateRequest(
            sequence=2,
            goal_scored=True,
            objects_remaining=9,
            footballers_remaining=9,
        )
        goal_shot = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            goal_payload,
        )
        assert goal_shot.status == MatchShotStatus.SHOT
        assert goal_shot.match_status == MatchStatus.CREATED

        partial_history = await service.get_match_history(
            session,
            attacker.id,
        )
        partial_match = partial_history.matches[0]
        assert partial_match.status == MatchStatus.CREATED
        assert partial_match.shots_count == 2
        assert partial_match.goals_scored == 1
        assert partial_match.initial_objects == 15
        assert partial_match.objects_remaining == 9
        assert partial_match.objects_destroyed == 6
        assert partial_match.initial_footballers == 10
        assert partial_match.footballers_remaining == 9
        assert partial_match.footballers_defeated == 1

        defense_history = await service.get_match_history(
            session,
            defender.id,
            role=schemas.MatchHistoryRole.DEFENSE,
        )
        assert len(defense_history.matches) == 1
        defense_match = defense_history.matches[0]
        assert defense_match.match_key == created.match_key
        assert defense_match.opponent.username == attacker.username
        assert defense_match.shots_count == 2
        assert defense_match.goals_scored == 1
        assert defense_match.objects_destroyed == 6
        assert defense_match.footballers_defeated == 1

        repeated_goal = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            goal_payload,
        )
        assert repeated_goal.id == goal_shot.id
        assert repeated_goal.status == MatchShotStatus.SHOT
        assert repeated_goal.match_status == MatchStatus.CREATED

        last_shot = goal_shot
        for sequence in range(3, 11):
            last_shot = await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    sequence=sequence,
                    goal_scored=False,
                    objects_remaining=9,
                    footballers_remaining=9,
                ),
            )
            expected_match_status = (
                MatchStatus.COMPLETED
                if sequence == 10
                else MatchStatus.CREATED
            )
            assert last_shot.status == MatchShotStatus.SHOT
            assert last_shot.match_status == expected_match_status

        assert last_shot.sequence == 10

        history = await service.get_match_history(
            session,
            attacker.id,
        )
        assert len(history.matches) == 1
        history_match = history.matches[0]
        assert history_match.match_key == created.match_key
        assert history_match.status == MatchStatus.COMPLETED
        assert history_match.opponent.username == defender.username
        assert history_match.shots_count == 10
        assert history_match.goals_scored == 1
        assert history_match.initial_objects == 15
        assert history_match.objects_remaining == 9
        assert history_match.objects_destroyed == 6
        assert history_match.initial_footballers == 10
        assert history_match.footballers_remaining == 9
        assert history_match.footballers_defeated == 1

        newer_matches = [
            Match(
                attacker_id=attacker.id,
                defender_id=defender.id,
                defense_snapshot={"bus_id": bus.id, "players": []},
                created_at=owned.expires_at + timedelta(minutes=index + 1),
                expires_at=owned.expires_at + timedelta(hours=index + 1),
            )
            for index in range(rules.DEFAULT_MATCH_HISTORY_LIMIT)
        ]
        session.add_all(newer_matches)
        await session.commit()

        recent_history = await service.get_match_history(
            session,
            attacker.id,
        )
        assert len(recent_history.matches) == 10
        assert [match.match_key for match in recent_history.matches] == [
            match.match_key for match in reversed(newer_matches)
        ]

        stranger_history = await service.get_match_history(
            session,
            stranger.id,
        )
        assert stranger_history.matches == []

        stranger_defense_history = await service.get_match_history(
            session,
            stranger.id,
            role=schemas.MatchHistoryRole.DEFENSE,
        )
        assert stranger_defense_history.matches == []

        now = datetime.now(UTC)
        stale_match = Match(
            attacker_id=stranger.id,
            defender_id=attacker.id,
            defense_snapshot={"bus_id": bus.id, "players": []},
            status=MatchStatus.CREATED,
            created_at=now - timedelta(hours=2),
            expires_at=now - timedelta(hours=1),
        )
        session.add(stale_match)
        await session.commit()

        stale_history = await service.get_match_history(
            session,
            attacker.id,
            role=schemas.MatchHistoryRole.DEFENSE,
        )
        assert len(stale_history.matches) == 1
        assert stale_history.matches[0].match_key == stale_match.match_key
        assert stale_history.matches[0].status == MatchStatus.EXPIRED

        with pytest.raises(repository.InvalidMatchDataError):
            await service.get_match_history(
                session,
                attacker.id,
                rules.MAX_MATCH_HISTORY_LIMIT + 1,
            )

        with pytest.raises(service.MatchUnavailableError):
            await service.get_match(
                session,
                created.match_key,
                attacker.id,
            )
    finally:
        sync_session.close()
        engine.dispose()
