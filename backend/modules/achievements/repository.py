"""Database operations for achievement evaluation and awards."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.achievements import schemas
from backend.modules.achievements.models import (
    Achievement,
    UserAchievement,
    UserAchievementCheckState,
)
from backend.modules.matches import rules
from backend.modules.matches.models import (
    Match,
    MatchShot,
    MatchShotType,
    MatchStatus,
)


class AchievementRepositoryError(RuntimeError):
    """Base error for achievement persistence operations."""


class InvalidAchievementDataError(AchievementRepositoryError):
    """Raised when achievement persistence receives invalid input."""


class AchievementReadError(AchievementRepositoryError):
    """Raised when achievements or authoritative statistics cannot be read."""


class AchievementWriteError(AchievementRepositoryError):
    """Raised when earned achievements cannot be persisted."""


def _validate_user_id(user_id: int) -> None:
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id <= 0
    ):
        raise InvalidAchievementDataError(
            "user_id должен быть положительным целым числом"
        )


async def get_achievement_states(
    db: AsyncSession,
    user_id: int,
) -> list[schemas.StoredAchievementState]:
    """Return the active catalog and current user's award state."""

    _validate_user_id(user_id)
    statement = (
        select(Achievement, UserAchievement.awarded_at)
        .outerjoin(
            UserAchievement,
            and_(
                UserAchievement.user_id == user_id,
                UserAchievement.achievement_id == Achievement.id,
            ),
        )
        .where(Achievement.is_active.is_(True))
        .order_by(Achievement.sort_order, Achievement.id)
    )

    try:
        rows = (await db.execute(statement)).all()
        return [
            schemas.StoredAchievementState(
                achievement=achievement,
                awarded_at=awarded_at,
            )
            for achievement, awarded_at in rows
        ]
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Unearned achievements read failed",
            extra={
                "event": "achievement.unearned_read_failed",
                "user_id": user_id,
            },
        )
        raise AchievementReadError(
            "Не удалось получить невыполненные задания"
        ) from error


async def get_check_state(
    db: AsyncSession,
    user_id: int,
) -> UserAchievementCheckState | None:
    """Return the lightweight evaluation checkpoint for one user."""

    _validate_user_id(user_id)
    statement = select(UserAchievementCheckState).where(
        UserAchievementCheckState.user_id == user_id
    )
    try:
        return (await db.execute(statement)).scalar_one_or_none()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Achievement check state read failed",
            extra={
                "event": "achievement.check_state_read_failed",
                "user_id": user_id,
            },
        )
        raise AchievementReadError(
            "Не удалось получить состояние проверки заданий"
        ) from error


async def save_check_state(
    db: AsyncSession,
    user_id: int,
    *,
    checked_match_revision: int,
    catalog_fingerprint: str,
) -> None:
    """Save a processed revision without overwriting concurrent changes."""

    _validate_user_id(user_id)
    if checked_match_revision < 0:
        raise InvalidAchievementDataError(
            "checked_match_revision должен быть неотрицательным"
        )
    if len(catalog_fingerprint) != 64:
        raise InvalidAchievementDataError(
            "catalog_fingerprint должен быть SHA-256 отпечатком"
        )

    values = {
        "user_id": user_id,
        "match_revision": 0,
        "checked_match_revision": checked_match_revision,
        "catalog_fingerprint": catalog_fingerprint,
        "checked_at": datetime.now(UTC),
    }
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        insert_statement = postgresql_insert(UserAchievementCheckState)
    elif dialect_name == "sqlite":
        insert_statement = sqlite_insert(UserAchievementCheckState)
    else:
        raise AchievementWriteError(
            f"Неподдерживаемая база данных: {dialect_name}"
        )
    statement = insert_statement.values(values).on_conflict_do_update(
        index_elements=["user_id"],
        set_={
            "checked_match_revision": checked_match_revision,
            "catalog_fingerprint": catalog_fingerprint,
            "checked_at": values["checked_at"],
        },
    )
    try:
        await db.execute(statement)
        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Achievement check state write failed",
            extra={
                "event": "achievement.check_state_write_failed",
                "user_id": user_id,
            },
        )
        raise AchievementWriteError(
            "Не удалось сохранить состояние проверки заданий"
        ) from error


async def get_completed_match_statistics(
    db: AsyncSession,
    user_id: int,
) -> list[schemas.CompletedMatchStatistics]:
    """Read all completed attacks involving the user in one query."""

    _validate_user_id(user_id)
    positive_shot = MatchShot.sequence > rules.INITIAL_MATCH_SHOT_SEQUENCE
    statement = (
        select(
            Match.id.label("match_id"),
            Match.attacker_id,
            Match.defender_id,
            Match.completed_at,
            func.sum(
                case(
                    (
                        and_(positive_shot, MatchShot.goal_scored.is_(True)),
                        1,
                    ),
                    else_=0,
                )
            ).label("goals_scored"),
            func.sum(
                case(
                    (
                        and_(positive_shot, MatchShot.post_hit.is_(True)),
                        1,
                    ),
                    else_=0,
                )
            ).label("post_hits"),
            func.sum(
                case(
                    (
                        and_(
                            positive_shot,
                            MatchShot.goal_scored.is_(True),
                            MatchShot.shot_type == MatchShotType.BOMB,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("bomb_goals"),
            func.sum(
                case(
                    (
                        and_(
                            positive_shot,
                            MatchShot.goal_scored.is_(True),
                            MatchShot.shot_type == MatchShotType.BOOST,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("boost_goals"),
            func.max(
                case(
                    (
                        MatchShot.sequence ==
                            rules.INITIAL_MATCH_SHOT_SEQUENCE,
                        MatchShot.footballers_remaining,
                    )
                )
            ).label("initial_footballers"),
            func.max(
                case(
                    (
                        MatchShot.sequence == rules.MAX_MATCH_SHOT_COUNT,
                        MatchShot.footballers_remaining,
                    )
                )
            ).label("footballers_remaining"),
        )
        .join(MatchShot, MatchShot.match_id == Match.id)
        .where(
            Match.status == MatchStatus.COMPLETED,
            or_(
                Match.attacker_id == user_id,
                Match.defender_id == user_id,
            ),
        )
        .group_by(
            Match.id,
            Match.attacker_id,
            Match.defender_id,
            Match.completed_at,
        )
        .order_by(Match.completed_at, Match.id)
    )

    try:
        rows = (await db.execute(statement)).all()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Achievement match statistics read failed",
            extra={
                "event": "achievement.statistics_read_failed",
                "user_id": user_id,
            },
        )
        raise AchievementReadError(
            "Не удалось получить статистику завершённых матчей"
        ) from error

    statistics = []
    for row in rows:
        if (
            row.completed_at is None
            or row.initial_footballers is None
            or row.footballers_remaining is None
        ):
            raise AchievementReadError(
                f"Статистика завершённого матча {row.match_id} неполная"
            )
        statistics.append(
            schemas.CompletedMatchStatistics(
                match_id=row.match_id,
                attacker_id=row.attacker_id,
                defender_id=row.defender_id,
                completed_at=row.completed_at,
                goals_scored=int(row.goals_scored or 0),
                post_hits=int(row.post_hits or 0),
                bomb_goals=int(row.bomb_goals or 0),
                boost_goals=int(row.boost_goals or 0),
                initial_footballers=row.initial_footballers,
                footballers_remaining=row.footballers_remaining,
            )
        )
    return statistics


async def grant_achievements(
    db: AsyncSession,
    grants: Sequence[schemas.AchievementGrant],
) -> schemas.AchievementGrantResult:
    """Persist new awards in one idempotent database statement."""

    unique_pairs = {
        (grant.user_id, grant.achievement.id)
        for grant in grants
        if grant.achievement.id is not None
    }
    if not unique_pairs:
        return schemas.AchievementGrantResult(
            achievement_ids=frozenset(),
            awarded_at=None,
        )
    for user_id, achievement_id in unique_pairs:
        _validate_user_id(user_id)
        if achievement_id <= 0:
            raise InvalidAchievementDataError(
                "achievement_id должен быть положительным целым числом"
            )

    awarded_at = datetime.now(UTC)
    rows = [
        {
            "user_id": user_id,
            "achievement_id": achievement_id,
            "awarded_at": awarded_at,
        }
        for user_id, achievement_id in sorted(unique_pairs)
    ]
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        insert_statement = postgresql_insert(UserAchievement)
    elif dialect_name == "sqlite":
        insert_statement = sqlite_insert(UserAchievement)
    else:
        raise AchievementWriteError(
            f"Неподдерживаемая база данных: {dialect_name}"
        )
    statement = (
        insert_statement
        .values(rows)
        .on_conflict_do_nothing(
            index_elements=["user_id", "achievement_id"],
        )
        .returning(UserAchievement.achievement_id)
    )

    try:
        result = await db.execute(statement)
        inserted_ids = frozenset(result.scalars().all())
        await db.commit()
        return schemas.AchievementGrantResult(
            achievement_ids=inserted_ids,
            awarded_at=awarded_at,
        )
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Achievement grant failed",
            extra={
                "event": "achievement.grant_failed",
                "award_count": len(rows),
            },
        )
        raise AchievementWriteError(
            "Не удалось сохранить полученные награды"
        ) from error
