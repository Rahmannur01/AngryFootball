"""Persistence operations for matchmaking and immutable match snapshots."""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from backend.core.logging import logger
from backend.modules.achievements.models import UserAchievementCheckState
from backend.modules.auth.models import UserDB, UserStatus
from backend.modules.catalog.models import Footballer
from backend.modules.lineup.models import UserBus
from backend.modules.matches import rules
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


class MatchRepositoryError(RuntimeError):
    """Base error for match persistence operations."""


class InvalidMatchDataError(MatchRepositoryError):
    """Raised when a match operation receives invalid data."""


class DefenseReadError(MatchRepositoryError):
    """Raised when the current opponent construction cannot be read."""


class MatchReadError(MatchRepositoryError):
    """Raised when matches cannot be read."""


class MatchWriteError(MatchRepositoryError):
    """Raised when a match cannot be created or updated."""


class MatchNotFoundError(MatchRepositoryError):
    """Raised when a match does not exist or belongs to another attacker."""


class MatchShotReadError(MatchRepositoryError):
    """Raised when persisted shot statistics cannot be read."""


class MatchShotWriteError(MatchRepositoryError):
    """Raised when shot statistics cannot be persisted."""


@dataclass(frozen=True)
class DefenseSourcePlayer:
    footballer_id: int
    character_type_id: int | None
    slot_id: int
    position: str | None


@dataclass(frozen=True)
class DefenseCandidate:
    user_id: int
    username: str
    avatar_url: str | None


@dataclass(frozen=True)
class MatchRecord:
    match: Match
    username: str
    avatar_url: str | None


@dataclass(frozen=True)
class MatchHistoryRecord:
    match_key: UUID
    status: MatchStatus
    created_at: datetime
    completed_at: datetime | None
    username: str
    avatar_url: str | None
    shots_count: int
    goals_scored: int
    initial_objects: int | None
    objects_remaining: int | None
    initial_footballers: int | None
    footballers_remaining: int | None


async def _increment_achievement_match_revisions(
    db: AsyncSession,
    user_ids: tuple[int, int],
) -> None:
    """Mark both match participants for a future lazy evaluation."""

    values = [
        {"user_id": user_id, "match_revision": 1}
        for user_id in sorted(set(user_ids))
    ]
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        insert_statement = postgresql_insert(UserAchievementCheckState)
    elif dialect_name == "sqlite":
        insert_statement = sqlite_insert(UserAchievementCheckState)
    else:
        raise MatchWriteError(
            f"Неподдерживаемая база данных: {dialect_name}"
        )
    statement = insert_statement.values(values).on_conflict_do_update(
        index_elements=["user_id"],
        set_={
            "match_revision": (
                UserAchievementCheckState.match_revision + 1
            ),
        },
    )
    await db.execute(statement)


def _validate_positive_id(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InvalidMatchDataError(
            f"{field_name} должен быть положительным целым числом"
        )


def _validate_match_key(match_key: UUID) -> None:
    if not isinstance(match_key, UUID):
        raise InvalidMatchDataError("match_key должен быть UUID")


def _validate_shot_sequence(value: int) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not rules.INITIAL_MATCH_SHOT_SEQUENCE
        <= value
        <= rules.MAX_MATCH_SHOT_COUNT
    ):
        raise InvalidMatchDataError(
            "sequence должен быть целым числом от 0 до 10"
        )


async def get_current_defense(
    db: AsyncSession,
    user_id: int,
) -> tuple[int | None, list[DefenseSourcePlayer]]:
    """Read the current bus and occupied slots in one database statement."""

    _validate_positive_id(user_id, "user_id")
    statement = (
        select(
            UserBus.bus_id,
            UserFootballer.footballer_id,
            UserFootballer.character_type_id,
            UserFootballer.slot_id,
            Footballer.position,
        )
        .outerjoin(
            UserFootballer,
            and_(
                UserFootballer.user_id == UserBus.user_id,
                UserFootballer.slot_id.is_not(None),
            ),
        )
        .outerjoin(
            Footballer,
            Footballer.id == UserFootballer.footballer_id,
        )
        .where(UserBus.user_id == user_id)
        .order_by(UserFootballer.slot_id)
    )

    try:
        rows = (await db.execute(statement)).all()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Current opponent construction read failed",
            extra={
                "event": "matchmaking.defense_read_failed",
                "defender_id": user_id,
            },
        )
        raise DefenseReadError(
            "Не удалось получить текущую конструкцию противника"
        ) from error

    if not rows:
        return None, []

    bus_id = rows[0].bus_id
    players = [
        DefenseSourcePlayer(
            footballer_id=row.footballer_id,
            character_type_id=row.character_type_id,
            slot_id=row.slot_id,
            position=row.position,
        )
        for row in rows
        if row.footballer_id is not None and row.slot_id is not None
    ]
    return bus_id, players


async def is_user_lineup_ready(
    db: AsyncSession,
    user_id: int,
) -> bool:
    """Return the persisted readiness of a user's saved construction."""

    _validate_positive_id(user_id, "user_id")
    statement = select(UserBus.is_lineup_ready).where(
        UserBus.user_id == user_id
    )

    try:
        return bool(await db.scalar(statement))
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Lineup readiness read failed",
            extra={
                "event": "matchmaking.lineup_readiness_failed",
                "user_id": user_id,
            },
        )
        raise DefenseReadError(
            "Не удалось проверить готовность состава"
        ) from error


async def find_defense_candidates(
    db: AsyncSession,
    attacker_id: int,
    *,
    exclude_recent_opponents: bool = True,
) -> list[DefenseCandidate]:
    """Return users whose current bus can be used for an attack."""

    _validate_positive_id(attacker_id, "attacker_id")
    last_attack = (
        select(
            Match.defender_id.label("defender_id"),
            func.max(Match.created_at).label("last_attacked_at"),
        )
        .group_by(Match.defender_id)
        .subquery()
    )
    statement = (
        select(UserDB.id, UserDB.username, UserDB.avatar_url)
        .join(UserBus, UserBus.user_id == UserDB.id)
        .outerjoin(
            last_attack,
            last_attack.c.defender_id == UserDB.id,
        )
        .where(
            UserDB.id != attacker_id,
            UserDB.status == UserStatus.ACTIVE,
            UserBus.is_lineup_ready.is_(True),
        )
    )

    if exclude_recent_opponents:
        recent_opponents = (
            select(Match.defender_id)
            .where(Match.attacker_id == attacker_id)
            .order_by(Match.created_at.desc())
            .limit(rules.RECENT_OPPONENT_LIMIT)
            .subquery()
        )
        statement = statement.where(
            UserDB.id.not_in(select(recent_opponents.c.defender_id))
        )

    statement = statement.order_by(
        last_attack.c.last_attacked_at.asc().nulls_first(),
        UserDB.id,
    ).limit(rules.MATCH_CANDIDATE_POOL_SIZE)

    try:
        rows = (await db.execute(statement)).all()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Matchmaking candidates read failed",
            extra={
                "event": "matchmaking.candidates_read_failed",
                "attacker_id": attacker_id,
                "excluded_recent": exclude_recent_opponents,
            },
        )
        raise DefenseReadError(
            "Не удалось найти подходящего противника"
        ) from error

    return [
        DefenseCandidate(
            user_id=user_id,
            username=username,
            avatar_url=avatar_url,
        )
        for user_id, username, avatar_url in rows
    ]


async def create_match(
    db: AsyncSession,
    attacker_id: int,
    candidate: DefenseCandidate,
    defense_snapshot: dict[str, Any],
    *,
    created_at: datetime,
    expires_at: datetime,
) -> MatchRecord:
    """Create a match with the opponent construction selected right now."""

    _validate_positive_id(attacker_id, "attacker_id")
    _validate_positive_id(candidate.user_id, "defender_id")
    if attacker_id == candidate.user_id:
        raise InvalidMatchDataError("Пользователь не может атаковать себя")
    if not isinstance(defense_snapshot, dict):
        raise InvalidMatchDataError("defense_snapshot должен быть объектом")
    if expires_at <= created_at:
        raise InvalidMatchDataError(
            "Время истечения матча должно быть позже времени создания"
        )

    match = Match(
        attacker_id=attacker_id,
        defender_id=candidate.user_id,
        defense_snapshot=defense_snapshot,
        status=MatchStatus.CREATED,
        created_at=created_at,
        expires_at=expires_at,
    )

    try:
        db.add(match)
        await db.commit()
        await db.refresh(match)
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match creation failed",
            extra={
                "event": "match.creation_failed",
                "attacker_id": attacker_id,
                "defender_id": candidate.user_id,
            },
        )
        raise MatchWriteError("Не удалось создать матч") from error

    return MatchRecord(
        match=match,
        username=candidate.username,
        avatar_url=candidate.avatar_url,
    )


async def get_match_for_attacker(
    db: AsyncSession,
    match_key: UUID,
    attacker_id: int,
    *,
    for_update: bool = False,
) -> MatchRecord:
    """Return a match only when it belongs to the authenticated attacker."""

    _validate_match_key(match_key)
    _validate_positive_id(attacker_id, "attacker_id")
    statement = (
        select(Match, UserDB.username, UserDB.avatar_url)
        .join(UserDB, UserDB.id == Match.defender_id)
        .where(
            Match.match_key == match_key,
            Match.attacker_id == attacker_id,
        )
    )
    if for_update:
        statement = statement.with_for_update(of=Match)

    try:
        row = (await db.execute(statement)).one_or_none()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match read failed",
            extra={
                "event": "match.read_failed",
                "match_key": str(match_key),
                "attacker_id": attacker_id,
            },
        )
        raise MatchReadError("Не удалось получить матч") from error

    if row is None:
        logger.warning(
            "Match access rejected",
            extra={
                "event": "match.access_rejected",
                "match_key": str(match_key),
                "attacker_id": attacker_id,
                "reason": "not_found_or_not_owner",
            },
        )
        raise MatchNotFoundError("Матч не найден")

    match, username, avatar_url = row
    return MatchRecord(
        match=match,
        username=username,
        avatar_url=avatar_url,
    )


async def get_match_history(
    db: AsyncSession,
    user_id: int,
    limit: int,
    *,
    as_defender: bool = False,
) -> list[MatchHistoryRecord]:
    """Return recent attacks for either side of a match."""

    _validate_positive_id(user_id, "user_id")
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit < 1
        or limit > rules.MAX_MATCH_HISTORY_LIMIT
    ):
        raise InvalidMatchDataError(
            "limit должен быть целым числом от 1 до 20"
        )

    shot_statistics = (
        select(
            MatchShot.match_id.label("match_id"),
            func.sum(
                case((MatchShot.sequence > 0, 1), else_=0)
            ).label("shots_count"),
            func.sum(
                case((MatchShot.goal_scored.is_(True), 1), else_=0)
            ).label("goals_scored"),
            func.max(MatchShot.sequence).label("latest_sequence"),
            func.max(
                case(
                    (
                        MatchShot.sequence ==
                        rules.INITIAL_MATCH_SHOT_SEQUENCE,
                        MatchShot.objects_remaining,
                    )
                )
            ).label("initial_objects"),
            func.max(
                case(
                    (
                        MatchShot.sequence ==
                        rules.INITIAL_MATCH_SHOT_SEQUENCE,
                        MatchShot.footballers_remaining,
                    )
                )
            ).label("initial_footballers"),
        )
        .group_by(MatchShot.match_id)
        .subquery()
    )
    latest_shot = aliased(MatchShot)
    participant_id = (
        Match.defender_id if as_defender else Match.attacker_id
    )
    counterpart_id = (
        Match.attacker_id if as_defender else Match.defender_id
    )
    statement = (
        select(
            Match.match_key,
            Match.status,
            Match.created_at,
            Match.completed_at,
            UserDB.username,
            UserDB.avatar_url,
            func.coalesce(shot_statistics.c.shots_count, 0).label(
                "shots_count"
            ),
            func.coalesce(shot_statistics.c.goals_scored, 0).label(
                "goals_scored"
            ),
            shot_statistics.c.initial_objects,
            latest_shot.objects_remaining,
            shot_statistics.c.initial_footballers,
            latest_shot.footballers_remaining,
        )
        .join(UserDB, UserDB.id == counterpart_id)
        .outerjoin(
            shot_statistics,
            shot_statistics.c.match_id == Match.id,
        )
        .outerjoin(
            latest_shot,
            and_(
                latest_shot.match_id == Match.id,
                latest_shot.sequence == shot_statistics.c.latest_sequence,
            ),
        )
        .where(participant_id == user_id)
        .order_by(Match.created_at.desc(), Match.id.desc())
        .limit(limit)
    )

    try:
        rows = (await db.execute(statement)).all()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match history read failed",
            extra={
                "event": "match.history_read_failed",
                "user_id": user_id,
                "history_role": "defense" if as_defender else "attack",
                "limit": limit,
            },
        )
        raise MatchReadError(
            "Не удалось получить историю матчей"
        ) from error

    return [
        MatchHistoryRecord(
            match_key=row.match_key,
            status=row.status,
            created_at=row.created_at,
            completed_at=row.completed_at,
            username=row.username,
            avatar_url=row.avatar_url,
            shots_count=row.shots_count,
            goals_scored=row.goals_scored,
            initial_objects=row.initial_objects,
            objects_remaining=row.objects_remaining,
            initial_footballers=row.initial_footballers,
            footballers_remaining=row.footballers_remaining,
        )
        for row in rows
    ]


async def expire_stale_matches(
    db: AsyncSession,
    expired_before: datetime,
) -> int:
    """Persist expiration for every match whose start window has elapsed."""

    if not isinstance(expired_before, datetime):
        raise InvalidMatchDataError("expired_before должен быть datetime")

    statement = (
        update(Match)
        .where(
            Match.status == MatchStatus.CREATED,
            Match.expires_at <= expired_before,
        )
        .values(
            status=MatchStatus.EXPIRED,
            world_snapshot=None,
            world_source=None,
            processing_shot_key=None,
            processing_sequence=None,
            processing_started_at=None,
        )
        .execution_options(synchronize_session=False)
    )

    try:
        result = await db.execute(statement)
        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Stale match expiration failed",
            extra={
                "event": "match.expiration_failed",
                "expired_before": expired_before.isoformat(),
            },
        )
        raise MatchWriteError(
            "Не удалось обновить просроченные матчи"
        ) from error

    expired_count = max(result.rowcount or 0, 0)
    if expired_count:
        logger.info(
            "Stale matches expired",
            extra={
                "event": "match.expired_bulk",
                "expired_before": expired_before.isoformat(),
                "expired_count": expired_count,
            },
        )
    return expired_count


async def get_match_shot(
    db: AsyncSession,
    match_id: int,
    sequence: int,
) -> MatchShot | None:
    """Return one recorded shot for idempotency checks."""

    _validate_positive_id(match_id, "match_id")
    _validate_shot_sequence(sequence)
    statement = select(MatchShot).where(
        MatchShot.match_id == match_id,
        MatchShot.sequence == sequence,
    )

    try:
        return (await db.execute(statement)).scalar_one_or_none()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match shot read failed",
            extra={
                "event": "match.shot_read_failed",
                "match_id": match_id,
                "shot_sequence": sequence,
            },
        )
        raise MatchShotReadError(
            "Не удалось получить статистику удара"
        ) from error


async def get_match_shot_by_key(
    db: AsyncSession,
    shot_key: UUID,
) -> MatchShot | None:
    """Return a completed shot by its globally unique idempotency key."""

    _validate_match_key(shot_key)
    statement = select(MatchShot).where(MatchShot.shot_key == shot_key)

    try:
        return (await db.execute(statement)).scalar_one_or_none()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match shot idempotency read failed",
            extra={
                "event": "match.shot_key_read_failed",
                "shot_key": str(shot_key),
            },
        )
        raise MatchShotReadError(
            "Не удалось проверить ключ удара"
        ) from error


async def get_last_match_shot(
    db: AsyncSession,
    match_id: int,
) -> MatchShot | None:
    """Return the latest persisted shot for sequence and state checks."""

    _validate_positive_id(match_id, "match_id")
    statement = (
        select(MatchShot)
        .where(MatchShot.match_id == match_id)
        .order_by(MatchShot.sequence.desc())
        .limit(1)
    )

    try:
        return (await db.execute(statement)).scalar_one_or_none()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Last match shot read failed",
            extra={
                "event": "match.last_shot_read_failed",
                "match_id": match_id,
            },
        )
        raise MatchShotReadError(
            "Не удалось получить последний удар"
        ) from error


async def claim_match_shot(
    db: AsyncSession,
    match: Match,
    *,
    shot_key: UUID,
    sequence: int,
    started_at: datetime,
) -> None:
    """Persist an in-flight marker before calling the simulation service."""

    if not isinstance(match, Match) or match.id is None:
        raise InvalidMatchDataError("Передан некорректный матч")
    _validate_match_key(shot_key)
    _validate_shot_sequence(sequence)
    if sequence < rules.FIRST_MATCH_SHOT_SEQUENCE:
        raise InvalidMatchDataError("Начальное состояние нельзя симулировать")
    if not isinstance(started_at, datetime):
        raise InvalidMatchDataError("started_at должен быть datetime")

    match.processing_shot_key = shot_key
    match.processing_sequence = sequence
    match.processing_started_at = started_at
    try:
        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match shot claim failed",
            extra={
                "event": "match.shot_claim_failed",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "shot_key": str(shot_key),
                "shot_sequence": sequence,
            },
        )
        raise MatchShotWriteError(
            "Не удалось начать обработку удара"
        ) from error


async def release_match_shot_claim(
    db: AsyncSession,
    match_id: int,
    shot_key: UUID,
) -> bool:
    """Clear only the matching in-flight marker after a failed simulation."""

    _validate_positive_id(match_id, "match_id")
    _validate_match_key(shot_key)
    statement = (
        update(Match)
        .where(
            Match.id == match_id,
            Match.processing_shot_key == shot_key,
        )
        .values(
            processing_shot_key=None,
            processing_sequence=None,
            processing_started_at=None,
        )
        .execution_options(synchronize_session="fetch")
    )
    try:
        result = await db.execute(statement)
        await db.commit()
        return bool(result.rowcount)
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match shot claim release failed",
            extra={
                "event": "match.shot_claim_release_failed",
                "match_id": match_id,
                "shot_key": str(shot_key),
            },
        )
        raise MatchShotWriteError(
            "Не удалось освободить обработку удара"
        ) from error


async def create_match_shot(
    db: AsyncSession,
    match: Match,
    *,
    sequence: int,
    shot_status: MatchShotStatus,
    shot_key: UUID,
    angle: float,
    power: float,
    shot_type: MatchShotType,
    ability_activation_ms: float | None,
    simulation_status: MatchShotSimulationStatus,
    ticks: int,
    simulated_ms: float,
    goal_scored: bool,
    post_hit: bool,
    objects_remaining: int,
    footballers_remaining: int,
    world_snapshot: dict[str, Any],
    world_source: MatchWorldSource,
    initial_objects: int | None = None,
    initial_footballers: int | None = None,
    next_status: MatchStatus | None = None,
    completed_at: datetime | None = None,
) -> MatchShot:
    """Persist a shot and optionally complete its match atomically."""

    if not isinstance(match, Match) or match.id is None:
        raise InvalidMatchDataError("Передан некорректный матч")
    _validate_shot_sequence(sequence)
    if sequence < rules.FIRST_MATCH_SHOT_SEQUENCE:
        raise InvalidMatchDataError("Начальное состояние нельзя симулировать")
    if not isinstance(shot_status, MatchShotStatus):
        raise InvalidMatchDataError("Передан некорректный статус удара")
    expected_shot_status = (
        MatchShotStatus.START
        if sequence == rules.INITIAL_MATCH_SHOT_SEQUENCE
        else MatchShotStatus.SHOT
    )
    if shot_status != expected_shot_status:
        raise InvalidMatchDataError(
            "Статус удара не соответствует его номеру"
        )
    _validate_match_key(shot_key)
    if match.processing_shot_key != shot_key:
        raise InvalidMatchDataError("Ключ обрабатываемого удара не совпадает")
    if match.processing_sequence != sequence:
        raise InvalidMatchDataError("Номер обрабатываемого удара не совпадает")
    for value, field_name in ((angle, "angle"), (power, "power")):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not isfinite(value)
        ):
            raise InvalidMatchDataError(
                f"{field_name} должен быть конечным числом"
            )
    if not 0 <= power <= 1:
        raise InvalidMatchDataError("power должен быть числом от 0 до 1")
    if not isinstance(shot_type, MatchShotType):
        raise InvalidMatchDataError("Передан некорректный тип удара")
    if shot_type == MatchShotType.BOMB:
        if (
            isinstance(ability_activation_ms, bool)
            or not isinstance(ability_activation_ms, (int, float))
            or not isfinite(ability_activation_ms)
            or not 0 <= ability_activation_ms <=
                rules.MAX_SHOT_ABILITY_ACTIVATION_MS
        ):
            raise InvalidMatchDataError(
                "Для взрывного удара нужен корректный момент активации"
            )
    elif ability_activation_ms is not None:
        raise InvalidMatchDataError(
            "Момент активации допустим только для взрывного удара"
        )
    if not isinstance(simulation_status, MatchShotSimulationStatus):
        raise InvalidMatchDataError("Передан некорректный статус симуляции")
    if isinstance(ticks, bool) or not isinstance(ticks, int) or ticks <= 0:
        raise InvalidMatchDataError("ticks должен быть положительным целым")
    if (
        isinstance(simulated_ms, bool)
        or not isinstance(simulated_ms, (int, float))
        or not isfinite(simulated_ms)
        or simulated_ms <= 0
    ):
        raise InvalidMatchDataError("simulated_ms должен быть положительным")
    if not isinstance(world_snapshot, dict):
        raise InvalidMatchDataError("world_snapshot должен быть объектом")
    if not isinstance(world_source, MatchWorldSource):
        raise InvalidMatchDataError("Передан некорректный источник мира")
    if not isinstance(goal_scored, bool):
        raise InvalidMatchDataError("goal_scored должен быть boolean")
    if not isinstance(post_hit, bool):
        raise InvalidMatchDataError("post_hit должен быть boolean")
    for value, field_name in (
        (objects_remaining, "objects_remaining"),
        (footballers_remaining, "footballers_remaining"),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise InvalidMatchDataError(
                f"{field_name} должен быть неотрицательным целым числом"
            )
    if footballers_remaining > rules.MAX_COUNTED_FOOTBALLER_COUNT:
        raise InvalidMatchDataError(
            "footballers_remaining превышает размер защиты"
        )
    initial_values = (initial_objects, initial_footballers)
    if any(value is None for value in initial_values) and not all(
        value is None for value in initial_values
    ):
        raise InvalidMatchDataError(
            "Начальные количества должны передаваться вместе"
        )
    if initial_objects is not None:
        if sequence != rules.FIRST_MATCH_SHOT_SEQUENCE:
            raise InvalidMatchDataError(
                "Начальное состояние допустимо только с первым ударом"
            )
        if (
            isinstance(initial_objects, bool)
            or not isinstance(initial_objects, int)
            or initial_objects < 0
        ):
            raise InvalidMatchDataError(
                "initial_objects должен быть неотрицательным целым"
            )
        if (
            isinstance(initial_footballers, bool)
            or not isinstance(initial_footballers, int)
            or not 0 <= initial_footballers <=
                rules.MAX_COUNTED_FOOTBALLER_COUNT
        ):
            raise InvalidMatchDataError(
                "initial_footballers должен быть целым числом от 0 до 11"
            )

    shot = MatchShot(
        match_id=match.id,
        sequence=sequence,
        status=shot_status,
        shot_key=shot_key,
        angle=angle,
        power=power,
        shot_type=shot_type,
        ability_activation_ms=ability_activation_ms,
        simulation_status=simulation_status,
        ticks=ticks,
        simulated_ms=simulated_ms,
        goal_scored=goal_scored,
        post_hit=post_hit,
        objects_remaining=objects_remaining,
        footballers_remaining=footballers_remaining,
    )
    initial_shot = None
    if initial_objects is not None and initial_footballers is not None:
        initial_shot = MatchShot(
            match_id=match.id,
            sequence=rules.INITIAL_MATCH_SHOT_SEQUENCE,
            status=MatchShotStatus.START,
            goal_scored=False,
            post_hit=False,
            objects_remaining=initial_objects,
            footballers_remaining=initial_footballers,
        )
    if next_status is not None and not isinstance(next_status, MatchStatus):
        raise InvalidMatchDataError("Передан некорректный статус матча")
    if next_status == MatchStatus.COMPLETED and completed_at is None:
        raise InvalidMatchDataError(
            "Для завершённого матча требуется completed_at"
        )
    if completed_at is not None and next_status != MatchStatus.COMPLETED:
        raise InvalidMatchDataError(
            "completed_at допустим только при завершении матча"
        )
    if next_status is not None:
        match.status = next_status
    if completed_at is not None:
        match.completed_at = completed_at
    if next_status == MatchStatus.COMPLETED:
        match.world_snapshot = None
        match.world_source = None
    else:
        match.world_snapshot = world_snapshot
        match.world_source = world_source
    match.processing_shot_key = None
    match.processing_sequence = None
    match.processing_started_at = None

    try:
        if initial_shot is not None:
            db.add(initial_shot)
        db.add(shot)
        if next_status == MatchStatus.COMPLETED:
            await _increment_achievement_match_revisions(
                db,
                (match.attacker_id, match.defender_id),
            )
        await db.commit()
        await db.refresh(shot)
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match shot creation failed",
            extra={
                "event": "match.shot_creation_failed",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "shot_sequence": sequence,
                "shot_key": str(shot_key),
            },
        )
        raise MatchShotWriteError(
            "Не удалось сохранить статистику удара"
        ) from error
    return shot


async def set_match_status(
    db: AsyncSession,
    match: Match,
    status: MatchStatus,
) -> Match:
    """Persist a server-controlled match status transition."""

    if not isinstance(match, Match):
        raise InvalidMatchDataError("Передан некорректный матч")
    if not isinstance(status, MatchStatus):
        raise InvalidMatchDataError("Передан некорректный статус матча")

    match.status = status
    if status == MatchStatus.EXPIRED:
        match.world_snapshot = None
        match.world_source = None
        match.processing_shot_key = None
        match.processing_sequence = None
        match.processing_started_at = None
    try:
        await db.commit()
        await db.refresh(match)
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Match status update failed",
            extra={
                "event": "match.status_update_failed",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "match_status": status.value,
            },
        )
        raise MatchWriteError("Не удалось обновить статус матча") from error
    return match
