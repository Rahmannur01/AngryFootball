import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

import backend.modules.model_registry  # noqa: F401
from backend.database import Base
from backend.modules.achievements import repository, router, schemas, service
from backend.modules.achievements.models import (
    Achievement,
    AchievementDifficulty,
    AchievementMetric,
    AchievementScope,
    UserAchievement,
    UserAchievementCheckState,
)
from backend.modules.auth.models import UserDB, UserRole, UserStatus
from backend.modules.auth.schemas import User
from backend.modules.matches.models import (
    Match,
    MatchShot,
    MatchShotSimulationStatus,
    MatchShotStatus,
    MatchShotType,
    MatchStatus,
)


class AsyncSessionAdapter:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_bind(self):
        return self.session.get_bind()

    async def execute(self, statement):
        return self.session.execute(statement)

    async def commit(self) -> None:
        self.session.commit()

    async def rollback(self) -> None:
        self.session.rollback()


def _achievement(
    *,
    code: str,
    metric: AchievementMetric,
    scope: AchievementScope,
    target: int,
    sort_order: int,
    filters: dict | None = None,
) -> Achievement:
    return Achievement(
        code=code,
        title=code,
        description=code,
        metric=metric,
        scope=scope,
        target=target,
        condition_filters=filters or {},
        locked_image=f"/{code}-locked.webp",
        unlocked_image=f"/{code}.webp",
        category="test",
        difficulty=AchievementDifficulty.CERTIFICATE,
        group_code=code,
        tier=1,
        sort_order=sort_order,
        is_active=True,
    )


def _completed_match(
    *,
    attacker_id: int,
    defender_id: int,
    completed_at: datetime,
    goal_scored: bool,
    post_hit: bool,
    shot_type: MatchShotType,
    footballers_remaining: int,
) -> tuple[Match, MatchShot, MatchShot]:
    match = Match(
        attacker_id=attacker_id,
        defender_id=defender_id,
        defense_snapshot={"bus_id": 1, "players": []},
        status=MatchStatus.COMPLETED,
        created_at=completed_at - timedelta(minutes=1),
        expires_at=completed_at,
        completed_at=completed_at,
    )
    initial = MatchShot(
        match_id=0,
        sequence=0,
        status=MatchShotStatus.START,
        goal_scored=False,
        post_hit=False,
        objects_remaining=15,
        footballers_remaining=11,
    )
    final = MatchShot(
        match_id=0,
        sequence=10,
        status=MatchShotStatus.SHOT,
        goal_scored=goal_scored,
        post_hit=post_hit,
        objects_remaining=5,
        footballers_remaining=footballers_remaining,
        shot_key=uuid4(),
        angle=-0.5,
        power=1.0,
        shot_type=shot_type,
        ability_activation_ms=(
            100.0 if shot_type == MatchShotType.BOMB else None
        ),
        simulation_status=MatchShotSimulationStatus.SETTLED,
        ticks=240,
        simulated_ms=4000.0,
    )
    return match, initial, final


def test_evaluates_only_current_users_unearned_achievements(
    monkeypatch,
) -> None:
    asyncio.run(
        _test_evaluates_only_current_users_unearned_achievements(
            monkeypatch,
        )
    )


async def _test_evaluates_only_current_users_unearned_achievements(
    monkeypatch,
) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sync_session = Session(engine, expire_on_commit=False)
    db = AsyncSessionAdapter(sync_session)

    try:
        user = UserDB(username="achievement-user", status=UserStatus.ACTIVE)
        defender = UserDB(
            username="achievement-defender",
            status=UserStatus.ACTIVE,
        )
        other = UserDB(username="achievement-other", status=UserStatus.ACTIVE)
        sync_session.add_all([user, defender, other])
        sync_session.flush()

        definitions = [
            _achievement(
                code="one-goal",
                metric=AchievementMetric.GOALS_SCORED,
                scope=AchievementScope.SINGLE_MATCH,
                target=1,
                sort_order=1,
            ),
            _achievement(
                code="two-goals",
                metric=AchievementMetric.GOALS_SCORED,
                scope=AchievementScope.SINGLE_MATCH,
                target=2,
                sort_order=2,
            ),
            _achievement(
                code="bomb-goal",
                metric=AchievementMetric.GOALS_SCORED,
                scope=AchievementScope.SINGLE_MATCH,
                target=1,
                sort_order=3,
                filters={"shot_type": "bomb"},
            ),
            _achievement(
                code="two-post-hits",
                metric=AchievementMetric.POST_HITS,
                scope=AchievementScope.LIFETIME,
                target=2,
                sort_order=4,
            ),
            _achievement(
                code="destroy-team",
                metric=AchievementMetric.TEAMS_DESTROYED,
                scope=AchievementScope.LIFETIME,
                target=1,
                sort_order=5,
            ),
            _achievement(
                code="defeat-seventeen",
                metric=AchievementMetric.FOOTBALLERS_DEFEATED,
                scope=AchievementScope.LIFETIME,
                target=17,
                sort_order=6,
            ),
            _achievement(
                code="two-match-streak",
                metric=AchievementMetric.MATCHES_WITH_GOAL,
                scope=AchievementScope.STREAK,
                target=2,
                sort_order=7,
            ),
            _achievement(
                code="clean-sheet",
                metric=AchievementMetric.CLEAN_SHEETS,
                scope=AchievementScope.LIFETIME,
                target=1,
                sort_order=8,
            ),
        ]
        sync_session.add_all(definitions)

        now = datetime.now(UTC)
        matches = [
            _completed_match(
                attacker_id=user.id,
                defender_id=defender.id,
                completed_at=now - timedelta(minutes=3),
                goal_scored=True,
                post_hit=True,
                shot_type=MatchShotType.NORMAL,
                footballers_remaining=5,
            ),
            _completed_match(
                attacker_id=user.id,
                defender_id=defender.id,
                completed_at=now - timedelta(minutes=2),
                goal_scored=True,
                post_hit=True,
                shot_type=MatchShotType.BOMB,
                footballers_remaining=0,
            ),
            _completed_match(
                attacker_id=other.id,
                defender_id=user.id,
                completed_at=now - timedelta(minutes=1),
                goal_scored=False,
                post_hit=False,
                shot_type=MatchShotType.NORMAL,
                footballers_remaining=11,
            ),
        ]
        for match, initial, final in matches:
            sync_session.add(match)
            sync_session.flush()
            initial.match_id = match.id
            final.match_id = match.id
            sync_session.add_all([initial, final])
        sync_session.commit()

        awarded = await service.evaluate_user_achievements(db, user.id)
        assert {achievement.code for achievement in awarded} == {
            "one-goal",
            "bomb-goal",
            "two-post-hits",
            "destroy-team",
            "defeat-seventeen",
            "two-match-streak",
            "clean-sheet",
        }
        assert sync_session.scalar(
            select(func.count(UserAchievement.id))
        ) == 7

        check_state = sync_session.get(
            UserAchievementCheckState,
            user.id,
        )
        assert check_state is not None
        assert check_state.match_revision == 0
        assert check_state.checked_match_revision == 0

        async def fail_if_statistics_are_reloaded(db, user_id):
            raise AssertionError("statistics query should have been skipped")

        monkeypatch.setattr(
            repository,
            "get_completed_match_statistics",
            fail_if_statistics_are_reloaded,
        )

        repeated = await service.evaluate_user_achievements(db, user.id)
        assert repeated == []
        assert sync_session.scalar(
            select(func.count(UserAchievement.id))
        ) == 7
    finally:
        sync_session.close()
        engine.dispose()


def test_check_route_returns_catalog_and_new_awards(monkeypatch) -> None:
    asyncio.run(_test_check_route_returns_catalog_and_new_awards(monkeypatch))


async def _test_check_route_returns_catalog_and_new_awards(
    monkeypatch,
) -> None:
    monkeypatch.setattr(router.settings, "root_path", "/angryfootball")
    awarded_at = datetime.now(UTC)
    locked = _achievement(
        code="locked-achievement",
        metric=AchievementMetric.GOALS_SCORED,
        scope=AchievementScope.SINGLE_MATCH,
        target=2,
        sort_order=1,
    )
    locked.id = 1
    unlocked = _achievement(
        code="unlocked-achievement",
        metric=AchievementMetric.POST_HITS,
        scope=AchievementScope.LIFETIME,
        target=1,
        sort_order=2,
    )
    unlocked.id = 2

    async def fake_sync(db, user_id):
        assert db is None
        assert user_id == 7
        return schemas.AchievementSyncResult(
            achievements=(
                schemas.StoredAchievementState(locked, None),
                schemas.StoredAchievementState(unlocked, awarded_at),
            ),
            newly_awarded_ids=frozenset({2}),
        )

    monkeypatch.setattr(service, "sync_user_achievements", fake_sync)
    current_user = User(
        id=7,
        username="achievement-route-user",
        status=UserStatus.ACTIVE,
        role=UserRole.USER,
        created_date=awarded_at,
    )

    response = await router.check_achievements(None, current_user)

    assert response.newly_awarded_ids == [2]
    assert response.achievements[0].unlocked is False
    assert response.achievements[0].image == (
        "/angryfootball/locked-achievement-locked.webp"
    )
    assert response.achievements[1].unlocked is True
    assert response.achievements[1].image == (
        "/angryfootball/unlocked-achievement.webp"
    )
    assert response.achievements[1].awarded_at == awarded_at


def test_public_asset_url_handles_local_and_prefixed_paths(
    monkeypatch,
) -> None:
    monkeypatch.setattr(router.settings, "root_path", "")
    assert router._public_asset_url("/static/achievement.webp") == (
        "/static/achievement.webp"
    )

    monkeypatch.setattr(router.settings, "root_path", "/angryfootball/")
    assert router._public_asset_url("/static/achievement.webp") == (
        "/angryfootball/static/achievement.webp"
    )
    assert router._public_asset_url(
        "/angryfootball/static/achievement.webp"
    ) == "/angryfootball/static/achievement.webp"
    assert router._public_asset_url(
        "https://cdn.example/achievement.webp"
    ) == "https://cdn.example/achievement.webp"
