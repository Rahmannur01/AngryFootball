"""Business operations for matchmaking and immutable attack snapshots."""

from datetime import UTC, datetime, timedelta
from random import SystemRandom
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.matches import repository, rules, schemas
from backend.modules.matches.models import MatchStatus


class MatchServiceError(RuntimeError):
    """Base error for matchmaking rules."""


class OpponentNotFoundError(MatchServiceError):
    """Raised when no eligible opponent can be selected."""


class MatchExpiredError(MatchServiceError):
    """Raised when a match can no longer be started."""


class MatchUnavailableError(MatchServiceError):
    """Raised when a match is not in its initial state."""


_match_random = SystemRandom()


def _is_expired(expires_at: datetime) -> bool:
    """Compare timestamps safely for PostgreSQL and SQLite sessions."""

    now = datetime.now(UTC)
    if expires_at.tzinfo is None:
        now = now.replace(tzinfo=None)
    return expires_at <= now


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
