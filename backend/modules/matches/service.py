"""Business operations for matchmaking and immutable attack snapshots."""

from datetime import UTC, datetime, timedelta
from random import SystemRandom
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.matches import repository, rules, schemas
from backend.modules.matches.models import (
    Match,
    MatchShot,
    MatchShotStatus,
    MatchStatus,
)


class MatchServiceError(RuntimeError):
    """Base error for matchmaking rules."""


class OpponentNotFoundError(MatchServiceError):
    """Raised when no eligible opponent can be selected."""


class LineupNotReadyError(MatchServiceError):
    """Raised when the attacker has not saved a complete lineup."""


class MatchExpiredError(MatchServiceError):
    """Raised when a match can no longer be started."""


class MatchUnavailableError(MatchServiceError):
    """Raised when a match is not in its initial state."""


class MatchAlreadyStartedError(MatchUnavailableError):
    """Raised when a playable match was already opened by the attacker."""


class MatchShotConflictError(MatchServiceError):
    """Raised when a shot number was already recorded with other values."""


class MatchShotSequenceError(MatchServiceError):
    """Raised when shots are submitted out of order."""


_match_random = SystemRandom()


def _is_expired(expires_at: datetime) -> bool:
    """Compare timestamps safely for PostgreSQL and SQLite sessions."""

    now = datetime.now(UTC)
    if expires_at.tzinfo is None:
        now = now.replace(tzinfo=None)
    return expires_at <= now


async def _ensure_match_available(
    db: AsyncSession,
    match: Match,
    attacker_id: int,
) -> None:
    if match.status == MatchStatus.CREATED and _is_expired(match.expires_at):
        await repository.set_match_status(
            db,
            match,
            MatchStatus.EXPIRED,
        )
        logger.info(
            "Match expired",
            extra={
                "event": "match.expired",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "attacker_id": attacker_id,
                "defender_id": match.defender_id,
                "match_status": MatchStatus.EXPIRED.value,
            },
        )
        raise MatchExpiredError("Срок действия матча истёк")
    if match.status == MatchStatus.EXPIRED:
        logger.info(
            "Expired match access rejected",
            extra={
                "event": "match.access_rejected",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "attacker_id": attacker_id,
                "reason": "expired",
                "match_status": match.status.value,
            },
        )
        raise MatchExpiredError("Срок действия матча истёк")
    if match.status != MatchStatus.CREATED:
        logger.info(
            "Unavailable match access rejected",
            extra={
                "event": "match.access_rejected",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "attacker_id": attacker_id,
                "reason": "status_unavailable",
                "match_status": match.status.value,
            },
        )
        raise MatchUnavailableError("Матч уже недоступен для атаки")


def _shot_response(
    match: Match,
    shot: MatchShot,
) -> schemas.MatchShotResponse:
    return schemas.MatchShotResponse(
        id=shot.id,
        match_key=match.match_key,
        sequence=shot.sequence,
        goal_scored=shot.goal_scored,
        objects_remaining=shot.objects_remaining,
        footballers_remaining=shot.footballers_remaining,
        status=shot.status,
        match_status=match.status,
        created_at=shot.created_at,
    )


def _response_from_record(
    record: repository.MatchRecord,
) -> schemas.MatchResponse:
    try:
        defense = schemas.DefenseSnapshot.model_validate(
            record.match.defense_snapshot
        )
    except ValidationError as error:
        logger.error(
            "Stored match snapshot validation failed",
            extra={
                "event": "match.snapshot_invalid",
                "match_id": record.match.id,
                "match_key": str(record.match.match_key),
            },
        )
        raise repository.MatchReadError(
            "Снимок защиты матча повреждён"
        ) from error

    return schemas.MatchResponse(
        match_key=record.match.match_key,
        status=record.match.status,
        expires_at=record.match.expires_at,
        opponent=schemas.OpponentResponse(
            username=record.username,
            avatar_url=record.avatar_url,
        ),
        defense=defense,
    )


async def _snapshot_candidate(
    db: AsyncSession,
    candidate: repository.DefenseCandidate,
) -> schemas.DefenseSnapshot | None:
    bus_id, players = await repository.get_current_defense(
        db,
        candidate.user_id,
    )
    if bus_id is None:
        logger.warning(
            "Matchmaking candidate skipped",
            extra={
                "event": "matchmaking.candidate_skipped",
                "defender_id": candidate.user_id,
                "reason": "bus_missing",
            },
        )
        return None

    if (
        len(players) != rules.MAX_DEFENSE_PLAYER_COUNT
        or any(
            player.character_type_id is None
            or player.character_type_id <= 0
            or player.position == "Goalkeeper"
            for player in players
        )
    ):
        logger.warning(
            "Matchmaking candidate skipped",
            extra={
                "event": "matchmaking.candidate_skipped",
                "defender_id": candidate.user_id,
                "bus_id": bus_id,
                "player_count": len(players),
                "reason": "incomplete_current_construction",
            },
        )
        return None

    try:
        return schemas.DefenseSnapshot(
            bus_id=bus_id,
            players=[
                schemas.DefensePlayerSnapshot(
                    footballer_id=player.footballer_id,
                    character_type_id=player.character_type_id,
                    slot_id=player.slot_id,
                )
                for player in players
            ],
        )
    except ValidationError:
        logger.warning(
            "Matchmaking candidate skipped",
            extra={
                "event": "matchmaking.candidate_skipped",
                "defender_id": candidate.user_id,
                "bus_id": bus_id,
                "player_count": len(players),
                "reason": "invalid_current_construction",
            },
        )
        return None


async def search_match(
    db: AsyncSession,
    attacker_id: int,
) -> schemas.MatchCreatedResponse:
    """Select an opponent and freeze their current construction in a match."""

    logger.info(
        "Matchmaking search started",
        extra={
            "event": "matchmaking.search_started",
            "attacker_id": attacker_id,
        },
    )
    if not await repository.is_user_lineup_ready(db, attacker_id):
        logger.info(
            "Matchmaking rejected for incomplete lineup",
            extra={
                "event": "matchmaking.lineup_not_ready",
                "attacker_id": attacker_id,
            },
        )
        raise LineupNotReadyError(
            "Сначала сохраните полный состав из 10 футболистов"
        )

    candidates = await repository.find_defense_candidates(
        db,
        attacker_id,
        exclude_recent_opponents=True,
    )
    fallback_used = not candidates
    if fallback_used:
        logger.info(
            "No candidates after recent opponents exclusion",
            extra={
                "event": "matchmaking.fallback_started",
                "attacker_id": attacker_id,
                "candidate_count": 0,
            },
        )
        candidates = await repository.find_defense_candidates(
            db,
            attacker_id,
            exclude_recent_opponents=False,
        )

    candidates = list(candidates)
    logger.info(
        "Matchmaking candidate pool loaded",
        extra={
            "event": "matchmaking.candidates_loaded",
            "attacker_id": attacker_id,
            "candidate_count": len(candidates),
            "fallback_used": fallback_used,
        },
    )
    _match_random.shuffle(candidates)
    selected_candidate = None
    selected_snapshot = None
    for candidate in candidates:
        snapshot = await _snapshot_candidate(db, candidate)
        if snapshot is not None:
            selected_candidate = candidate
            selected_snapshot = snapshot
            break

    if selected_candidate is None or selected_snapshot is None:
        logger.warning(
            "Matchmaking search returned no opponent",
            extra={
                "event": "matchmaking.opponent_not_found",
                "attacker_id": attacker_id,
                "candidate_count": len(candidates),
                "fallback_used": fallback_used,
            },
        )
        raise OpponentNotFoundError("Подходящий противник не найден")

    logger.info(
        "Matchmaking opponent selected",
        extra={
            "event": "matchmaking.opponent_selected",
            "attacker_id": attacker_id,
            "defender_id": selected_candidate.user_id,
            "bus_id": selected_snapshot.bus_id,
            "player_count": len(selected_snapshot.players),
        },
    )
    created_at = datetime.now(UTC)
    record = await repository.create_match(
        db,
        attacker_id,
        selected_candidate,
        selected_snapshot.model_dump(mode="json"),
        created_at=created_at,
        expires_at=created_at + timedelta(
            minutes=rules.MATCH_LIFETIME_MINUTES
        ),
    )
    logger.info(
        "Match created",
        extra={
            "event": "match.created",
            "match_id": record.match.id,
            "match_key": str(record.match.match_key),
            "attacker_id": record.match.attacker_id,
            "defender_id": record.match.defender_id,
            "bus_id": selected_snapshot.bus_id,
            "player_count": len(selected_snapshot.players),
            "match_status": record.match.status.value,
        },
    )
    return schemas.MatchCreatedResponse(
        match_key=record.match.match_key,
        opponent=schemas.OpponentResponse(
            username=record.username,
            avatar_url=record.avatar_url,
        ),
    )


async def get_match(
    db: AsyncSession,
    match_key: UUID,
    attacker_id: int,
) -> schemas.MatchResponse:
    """Load a playable match owned by the authenticated attacker."""

    logger.info(
        "Match read requested",
        extra={
            "event": "match.read_requested",
            "match_key": str(match_key),
            "attacker_id": attacker_id,
        },
    )
    record = await repository.get_match_for_attacker(
        db,
        match_key,
        attacker_id,
    )
    match = record.match
    await _ensure_match_available(db, match, attacker_id)
    initial_state = await repository.get_match_shot(
        db,
        match.id,
        rules.INITIAL_MATCH_SHOT_SEQUENCE,
    )
    if initial_state is not None:
        logger.info(
            "Repeated match launch rejected",
            extra={
                "event": "match.relaunch_rejected",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "attacker_id": attacker_id,
                "defender_id": match.defender_id,
                "match_status": match.status.value,
            },
        )
        raise MatchAlreadyStartedError(
            "Матч уже был запущен. Повторный запуск недоступен"
        )

    logger.info(
        "Match read completed",
        extra={
            "event": "match.read_completed",
            "match_id": match.id,
            "match_key": str(match.match_key),
            "attacker_id": attacker_id,
            "defender_id": match.defender_id,
            "match_status": match.status.value,
        },
    )
    return _response_from_record(record)


async def get_match_history(
    db: AsyncSession,
    user_id: int,
    limit: int = rules.DEFAULT_MATCH_HISTORY_LIMIT,
    role: schemas.MatchHistoryRole = schemas.MatchHistoryRole.ATTACK,
) -> schemas.MatchHistoryResponse:
    """Return recent attacks made by or directed at the current user."""

    logger.info(
        "Match history requested",
        extra={
            "event": "match.history_requested",
            "user_id": user_id,
            "history_role": role.value,
            "limit": limit,
        },
    )
    expired_count = await repository.expire_stale_matches(
        db,
        datetime.now(UTC),
    )
    records = await repository.get_match_history(
        db,
        user_id,
        limit,
        as_defender=role == schemas.MatchHistoryRole.DEFENSE,
    )
    matches = [
        schemas.MatchHistoryItemResponse(
            match_key=record.match_key,
            status=record.status,
            created_at=record.created_at,
            completed_at=record.completed_at,
            opponent=schemas.OpponentResponse(
                username=record.username,
                avatar_url=record.avatar_url,
            ),
            shots_count=record.shots_count,
            goals_scored=record.goals_scored,
            initial_objects=record.initial_objects,
            objects_remaining=record.objects_remaining,
            objects_destroyed=(
                max(
                    0,
                    record.initial_objects - record.objects_remaining,
                )
                if record.initial_objects is not None
                and record.objects_remaining is not None
                else None
            ),
            initial_footballers=record.initial_footballers,
            footballers_remaining=record.footballers_remaining,
            footballers_defeated=(
                max(
                    0,
                    record.initial_footballers -
                        record.footballers_remaining,
                )
                if record.initial_footballers is not None
                and record.footballers_remaining is not None
                else None
            ),
        )
        for record in records
    ]
    logger.info(
        "Match history loaded",
        extra={
            "event": "match.history_loaded",
            "user_id": user_id,
            "history_role": role.value,
            "limit": limit,
            "match_count": len(matches),
            "expired_count": expired_count,
        },
    )
    return schemas.MatchHistoryResponse(matches=matches)


async def record_match_shot(
    db: AsyncSession,
    match_key: UUID,
    attacker_id: int,
    payload: schemas.MatchShotCreateRequest,
) -> schemas.MatchShotResponse:
    """Persist one ordered client-side shot snapshot."""

    record = await repository.get_match_for_attacker(
        db,
        match_key,
        attacker_id,
        for_update=True,
    )
    match = record.match
    existing = await repository.get_match_shot(
        db,
        match.id,
        payload.sequence,
    )
    if existing is not None:
        matches_payload = (
            existing.goal_scored == payload.goal_scored and
            existing.objects_remaining == payload.objects_remaining and
            existing.footballers_remaining == payload.footballers_remaining
        )
        if not matches_payload:
            raise MatchShotConflictError(
                "Удар с таким номером уже сохранён с другими данными"
            )
        logger.info(
            "Duplicate match shot accepted",
            extra={
                "event": "match.shot_idempotent",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "attacker_id": attacker_id,
                "shot_id": existing.id,
                "shot_sequence": existing.sequence,
                "shot_status": existing.status.value,
            },
        )
        return _shot_response(match, existing)

    await _ensure_match_available(db, match, attacker_id)
    last_shot = await repository.get_last_match_shot(
        db,
        match.id,
    )
    expected_sequence = (
        rules.INITIAL_MATCH_SHOT_SEQUENCE
        if last_shot is None
        else last_shot.sequence + 1
    )
    if payload.sequence != expected_sequence:
        raise MatchShotSequenceError(
            f"Ожидается удар с номером {expected_sequence}"
        )
    if payload.sequence == rules.INITIAL_MATCH_SHOT_SEQUENCE:
        try:
            defense = schemas.DefenseSnapshot.model_validate(
                match.defense_snapshot
            )
        except ValidationError as error:
            raise repository.MatchReadError(
                "Снимок защиты матча повреждён"
            ) from error
        expected_footballers = sum(
            player.character_type_id is not None
            for player in defense.players
        )
        if payload.footballers_remaining != expected_footballers:
            raise MatchShotConflictError(
                "Начальное количество футболистов не соответствует защите"
            )
    elif last_shot is not None and (
        payload.objects_remaining > last_shot.objects_remaining or
        payload.footballers_remaining > last_shot.footballers_remaining
    ):
        raise MatchShotConflictError(
            "Количество оставшихся объектов и футболистов "
            "не может увеличиваться"
        )

    completes_match = payload.sequence == rules.MAX_MATCH_SHOT_COUNT
    shot_status = (
        MatchShotStatus.START
        if payload.sequence == rules.INITIAL_MATCH_SHOT_SEQUENCE
        else MatchShotStatus.SHOT
    )
    shot = await repository.create_match_shot(
        db,
        match,
        sequence=payload.sequence,
        shot_status=shot_status,
        goal_scored=payload.goal_scored,
        objects_remaining=payload.objects_remaining,
        footballers_remaining=payload.footballers_remaining,
        next_status=(
            MatchStatus.COMPLETED if completes_match else None
        ),
        completed_at=datetime.now(UTC) if completes_match else None,
    )
    logger.info(
        "Match shot recorded",
        extra={
            "event": "match.shot_recorded",
            "match_id": match.id,
            "match_key": str(match.match_key),
            "attacker_id": attacker_id,
            "defender_id": match.defender_id,
            "shot_id": shot.id,
            "shot_sequence": shot.sequence,
            "shot_status": shot.status.value,
            "goal_scored": shot.goal_scored,
            "objects_remaining": shot.objects_remaining,
            "footballers_remaining": shot.footballers_remaining,
            "match_status": match.status.value,
        },
    )
    return _shot_response(match, shot)
