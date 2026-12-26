import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import backend.modules.model_registry  # noqa: F401
from backend.database import Base
from backend.modules.achievements.models import UserAchievementCheckState
from backend.modules.auth.models import UserDB, UserStatus
from backend.modules.catalog.models import Footballer
from backend.modules.lineup.models import Bus, UserBus
from backend.modules.matches import repository, rules, schemas, service
from backend.modules.matches import simulation_client as simulation
from backend.modules.matches.models import (
    Match,
    MatchShot,
    MatchShotSimulationStatus,
    MatchShotStatus,
    MatchShotType,
    MatchStatus,
    MatchWorldSource,
)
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


class FakeShotSimulator:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def simulate_shot(
        self,
        *,
        sequence: int,
        source: dict,
        angle: float,
        power: float,
        shot_type: MatchShotType = MatchShotType.NORMAL,
        ability_activation_ms: float | None = None,
        bomb_diagnostic: dict | None = None,
        client_world: dict | None = None,
    ) -> simulation.SimulationShotResponse:
        self.calls.append({
            "sequence": sequence,
            "source": source,
            "angle": angle,
            "power": power,
            "shot_type": shot_type,
            "ability_activation_ms": ability_activation_ms,
            "bomb_diagnostic": bomb_diagnostic,
            "client_world": client_world,
        })
        return simulation.SimulationShotResponse(
            sequence=sequence,
            world_source="client",
            post_hit=sequence == 2,
            status=MatchShotSimulationStatus.SETTLED,
            ticks=240 + sequence,
            simulated_ms=(240 + sequence) * (1000 / 60),
            initial_result=(
                simulation.SimulationShotResult(
                    goal_scored=False,
                    objects_remaining=15,
                    footballers_remaining=11,
                )
                if sequence == 1
                else None
            ),
            result=simulation.SimulationShotResult(
                goal_scored=sequence == 2,
                objects_remaining=12 if sequence == 1 else 9,
                footballers_remaining=10 if sequence == 1 else 9,
            ),
            world_snapshot={
                "schema_version": 2,
                "rules_version": 1,
                "sequence": sequence,
                "world_source": "client",
                "defense": source.get("defense") or
                    source["world_snapshot"]["defense"],
                "state": {
                    "entities": {
                        "footballer:fixture": {"hp": 1.5},
                    },
                    "bodies": {
                        "footballer:fixture:body": {
                            "x": 100,
                            "y": 200,
                            "angle": 0.25,
                            "velocity": {"x": 0, "y": 0},
                            "angular_velocity": 0,
                            "is_sleeping": True,
                            "vertices": [{"x": 1, "y": 2}],
                        },
                    },
                },
            },
        )


def client_world(sequence: int) -> dict:
    return {
        "sequence": sequence,
        "entities": {},
        "bodies": {},
    }


class UnavailableShotSimulator:
    async def simulate_shot(self, **_) -> simulation.SimulationShotResponse:
        raise simulation.SimulationUnavailableError("Симулятор недоступен")


def test_match_simulation_state_constraints() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        now = datetime.now(UTC)
        processing_shot_key = uuid4()
        match = Match(
            attacker_id=1,
            defender_id=2,
            defense_snapshot={"bus_id": 1, "players": []},
            world_snapshot={"schema_version": 2},
            world_source=MatchWorldSource.SERVER,
            processing_shot_key=processing_shot_key,
            processing_sequence=1,
            processing_started_at=now,
            expires_at=now + timedelta(minutes=3),
        )
        session.add(match)
        session.commit()
        session.refresh(match)

        assert match.world_snapshot == {"schema_version": 2}
        assert match.world_source == MatchWorldSource.SERVER
        assert match.processing_shot_key == processing_shot_key
        assert match.processing_sequence == 1
        assert match.processing_started_at is not None

        invalid_match = Match(
            attacker_id=3,
            defender_id=4,
            defense_snapshot={"bus_id": 1, "players": []},
            processing_sequence=2,
            expires_at=now + timedelta(minutes=3),
        )
        session.add(invalid_match)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_match_shot_simulation_result_constraints() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        now = datetime.now(UTC)
        match = Match(
            attacker_id=1,
            defender_id=2,
            defense_snapshot={"bus_id": 1, "players": []},
            expires_at=now + timedelta(minutes=3),
        )
        session.add(match)
        session.flush()

        shot_key = uuid4()
        shot = MatchShot(
            match_id=match.id,
            sequence=1,
            status=MatchShotStatus.SHOT,
            goal_scored=True,
            objects_remaining=8,
            footballers_remaining=9,
            shot_key=shot_key,
            angle=-0.74,
            power=0.86,
            shot_type=MatchShotType.NORMAL,
            simulation_status=MatchShotSimulationStatus.SETTLED,
            ticks=241,
            simulated_ms=4016.667,
        )
        session.add(shot)
        session.commit()
        session.refresh(shot)

        assert shot.shot_key == shot_key
        assert shot.simulation_status == MatchShotSimulationStatus.SETTLED
        assert shot.ticks == 241
        assert shot.simulated_ms == pytest.approx(4016.667)

        partial_result = MatchShot(
            match_id=match.id,
            sequence=2,
            status=MatchShotStatus.SHOT,
            goal_scored=False,
            objects_remaining=8,
            footballers_remaining=9,
            shot_key=uuid4(),
        )
        session.add(partial_result)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        simulated_initial_state = MatchShot(
            match_id=match.id,
            sequence=0,
            status=MatchShotStatus.START,
            goal_scored=False,
            objects_remaining=10,
            footballers_remaining=10,
            shot_key=uuid4(),
            angle=-0.5,
            power=1.0,
            simulation_status=MatchShotSimulationStatus.MAX_TICKS,
            ticks=1200,
            simulated_ms=20_000,
        )
        session.add(simulated_initial_state)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_match_freezes_complete_lineup_and_checks_owner() -> None:
    asyncio.run(_test_match_freezes_complete_lineup_and_checks_owner())


async def _test_match_freezes_complete_lineup_and_checks_owner() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sync_session = Session(engine, expire_on_commit=False)
    session = AsyncSessionAdapter(sync_session)

    try:
        attacker = UserDB(username="attacker", status=UserStatus.ACTIVE)
        defender = UserDB(username="defender", status=UserStatus.ACTIVE)
        stranger = UserDB(username="stranger", status=UserStatus.ACTIVE)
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

        defender.status = UserStatus.BLOCKED
        await session.commit()
        with pytest.raises(service.OpponentNotFoundError):
            await service.search_match(session, attacker.id)
        defender.status = UserStatus.ACTIVE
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

        simulator = FakeShotSimulator()
        first_payload = schemas.MatchShotCreateRequest(
            shot_key=uuid4(),
            sequence=1,
            angle=-0.74,
            power=0.86,
            client_world=client_world(1),
        )
        with pytest.raises(service.MatchShotSequenceError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    shot_key=uuid4(),
                    sequence=3,
                    angle=-0.5,
                    power=1,
                    client_world=client_world(3),
                ),
                simulator,
            )

        with pytest.raises(repository.MatchNotFoundError):
            await service.record_match_shot(
                session,
                created.match_key,
                stranger.id,
                first_payload,
                simulator,
            )

        persisted_before_first = sync_session.scalar(
            select(Match).where(Match.match_key == created.match_key)
        )
        assert persisted_before_first is not None
        assert (
            persisted_before_first.expires_at -
            persisted_before_first.created_at
        ) == timedelta(minutes=20)
        competing_shot_key = uuid4()
        await repository.claim_match_shot(
            session,
            persisted_before_first,
            shot_key=competing_shot_key,
            sequence=1,
            started_at=datetime.now(UTC),
        )
        with pytest.raises(service.MatchShotInProgressError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                first_payload,
                simulator,
            )
        assert simulator.calls == []
        assert await repository.release_match_shot_claim(
            session,
            persisted_before_first.id,
            competing_shot_key,
        )

        first_shot = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            first_payload,
            simulator,
        )
        assert first_shot.sequence == 1
        assert first_shot.status == MatchShotStatus.SHOT
        assert first_shot.shot_key == first_payload.shot_key
        assert first_shot.goal_scored is False
        assert first_shot.post_hit is False
        assert first_shot.objects_remaining == 12
        assert first_shot.simulation_status == (
            MatchShotSimulationStatus.SETTLED
        )
        assert first_shot.match_status == MatchStatus.CREATED
        assert first_shot.world_source == "client"
        assert first_shot.authoritative_state == {
            "sequence": 1,
            "entities": {"footballer:fixture": {"hp": 1.5}},
            "bodies": {
                "footballer:fixture:body": {
                    "x": 100,
                    "y": 200,
                    "angle": 0.25,
                },
            },
        }
        assert simulator.calls[0]["source"]["type"] == "defense"
        assert simulator.calls[0]["client_world"] == client_world(1)

        with pytest.raises(service.MatchAlreadyStartedError):
            await service.get_match(
                session,
                created.match_key,
                attacker.id,
            )

        repeated_shot = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            first_payload,
            simulator,
        )
        assert repeated_shot.id == first_shot.id
        assert repeated_shot.authoritative_state == (
            first_shot.authoritative_state
        )
        assert len(simulator.calls) == 1

        with pytest.raises(service.MatchShotConflictError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    shot_key=uuid4(),
                    sequence=1,
                    angle=-0.74,
                    power=0.86,
                    client_world=client_world(1),
                ),
                simulator,
            )

        with pytest.raises(service.MatchShotSequenceError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                schemas.MatchShotCreateRequest(
                    shot_key=uuid4(),
                    sequence=3,
                    angle=-0.5,
                    power=1,
                    client_world=client_world(3),
                ),
                simulator,
            )

        unavailable_payload = schemas.MatchShotCreateRequest(
            shot_key=uuid4(),
            sequence=2,
            angle=-0.5,
            power=1,
            client_world=client_world(2),
        )
        with pytest.raises(service.MatchSimulationUnavailableError):
            await service.record_match_shot(
                session,
                created.match_key,
                attacker.id,
                unavailable_payload,
                UnavailableShotSimulator(),
            )
        match_after_failure = sync_session.scalar(
            select(Match).where(Match.match_key == created.match_key)
        )
        assert match_after_failure is not None
        assert match_after_failure.processing_shot_key is None
        assert match_after_failure.world_snapshot["sequence"] == 1
        assert match_after_failure.world_source == MatchWorldSource.CLIENT

        goal_payload = schemas.MatchShotCreateRequest(
            shot_key=uuid4(),
            sequence=2,
            angle=-0.5,
            power=1,
            shot_type=MatchShotType.BOMB,
            ability_activation_ms=750,
            client_world=client_world(2),
        )
        goal_shot = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            goal_payload,
            simulator,
        )
        assert goal_shot.status == MatchShotStatus.SHOT
        assert goal_shot.goal_scored is True
        assert goal_shot.post_hit is True
        assert goal_shot.match_status == MatchStatus.CREATED
        assert simulator.calls[1]["source"]["type"] == "world_snapshot"
        assert simulator.calls[1]["shot_type"] == MatchShotType.BOMB
        assert simulator.calls[1]["ability_activation_ms"] == 750
        assert simulator.calls[1]["client_world"] == client_world(2)
        assert (
            simulator.calls[1]["source"]["world_snapshot"]["sequence"]
            == 1
        )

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
        assert partial_match.initial_footballers == 11
        assert partial_match.footballers_remaining == 9
        assert partial_match.footballers_defeated == 2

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
        assert defense_match.footballers_defeated == 2

        repeated_goal = await service.record_match_shot(
            session,
            created.match_key,
            attacker.id,
            goal_payload,
            simulator,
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
                    shot_key=uuid4(),
                    sequence=sequence,
                    angle=-0.4,
                    power=0.9,
                    client_world=client_world(sequence),
                ),
                simulator,
            )
            expected_match_status = (
                MatchStatus.COMPLETED
                if sequence == 10
                else MatchStatus.CREATED
            )
            assert last_shot.status == MatchShotStatus.SHOT
            assert last_shot.match_status == expected_match_status
            assert last_shot.authoritative_state is not None
            assert last_shot.authoritative_state["sequence"] == sequence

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
        assert history_match.initial_footballers == 11
        assert history_match.footballers_remaining == 9
        assert history_match.footballers_defeated == 2

        persisted_match = sync_session.scalar(
            select(Match).where(Match.match_key == created.match_key)
        )
        assert persisted_match is not None
        assert persisted_match.world_snapshot is None
        assert persisted_match.world_source is None
        assert persisted_match.processing_shot_key is None

        check_states = list(
            sync_session.scalars(
                select(UserAchievementCheckState).order_by(
                    UserAchievementCheckState.user_id
                )
            )
        )
        assert [state.user_id for state in check_states] == sorted(
            (attacker.id, defender.id)
        )
        assert all(state.match_revision == 1 for state in check_states)
        assert all(
            state.checked_match_revision is None
            for state in check_states
        )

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
            world_snapshot={"schema_version": 2, "sequence": 1},
            world_source=MatchWorldSource.CLIENT,
            processing_shot_key=uuid4(),
            processing_sequence=2,
            processing_started_at=now - timedelta(hours=1),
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
        await session.refresh(stale_match)
        assert stale_match.world_snapshot is None
        assert stale_match.world_source is None
        assert stale_match.processing_shot_key is None
        assert stale_match.processing_sequence is None
        assert stale_match.processing_started_at is None

        access_expired_match = Match(
            attacker_id=stranger.id,
            defender_id=attacker.id,
            defense_snapshot={"bus_id": bus.id, "players": []},
            world_snapshot={"schema_version": 2, "sequence": 1},
            world_source=MatchWorldSource.SERVER,
            processing_shot_key=uuid4(),
            processing_sequence=2,
            processing_started_at=now - timedelta(hours=1),
            status=MatchStatus.CREATED,
            created_at=now - timedelta(hours=2),
            expires_at=now - timedelta(hours=1),
        )
        session.add(access_expired_match)
        await session.commit()

        with pytest.raises(service.MatchExpiredError):
            await service.get_match(
                session,
                access_expired_match.match_key,
                stranger.id,
            )
        await session.refresh(access_expired_match)
        assert access_expired_match.status == MatchStatus.EXPIRED
        assert access_expired_match.world_snapshot is None
        assert access_expired_match.world_source is None
        assert access_expired_match.processing_shot_key is None
        assert access_expired_match.processing_sequence is None
        assert access_expired_match.processing_started_at is None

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
