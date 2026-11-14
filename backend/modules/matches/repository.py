"""Persistence operations for matchmaking and immutable match snapshots."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.auth.models import UserDB
from backend.modules.lineup.models import UserBus
from backend.modules.matches import rules
from backend.modules.matches.models import Match, MatchStatus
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


@dataclass(frozen=True)
class DefenseSourcePlayer:
    footballer_id: int
    character_type_id: int | None
    slot_id: int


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


def _validate_positive_id(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InvalidMatchDataError(
            f"{field_name} должен быть положительным целым числом"
        )


def _validate_match_key(match_key: UUID) -> None:
    if not isinstance(match_key, UUID):
        raise InvalidMatchDataError("match_key должен быть UUID")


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
        )
        .outerjoin(
            UserFootballer,
            and_(
                UserFootballer.user_id == UserBus.user_id,
                UserFootballer.slot_id.is_not(None),
            ),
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
        )
        for row in rows
        if row.footballer_id is not None and row.slot_id is not None
    ]
    return bus_id, players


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
            UserDB.disabled.is_(False),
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
