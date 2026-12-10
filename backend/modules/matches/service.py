"""Business operations for matchmaking and immutable attack snapshots."""

from datetime import UTC, datetime, timedelta
from random import SystemRandom
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.matches import repository, rules, schemas
from backend.modules.matches import simulation_client as simulation
from backend.modules.matches.models import (
    Match,
    MatchShot,
    MatchShotStatus,
    MatchStatus,
    MatchWorldSource,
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


class MatchShotInProgressError(MatchServiceError):
    """Raised while another simulation still owns the match."""


class MatchSimulationUnavailableError(MatchServiceError):
    """Raised when the simulation service cannot process a shot now."""


class MatchSimulationFailedError(MatchServiceError):
    """Raised when the simulation service returns an invalid result."""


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
    *,
    world_snapshot: dict[str, Any] | None = None,
) -> schemas.MatchShotResponse:
    if (
        shot.shot_key is None
        or shot.angle is None
        or shot.power is None
        or shot.shot_type is None
        or shot.simulation_status is None
        or shot.ticks is None
        or shot.simulated_ms is None
    ):
        raise repository.MatchShotReadError(
            "Сохранённый результат удара повреждён"
        )
    snapshot = world_snapshot
    if snapshot is None and isinstance(match.world_snapshot, dict):
        if match.world_snapshot.get("sequence") == shot.sequence:
            snapshot = match.world_snapshot

    authoritative_state = None
    world_source = (
        match.world_source.value
        if match.world_source is not None
        else MatchWorldSource.SERVER.value
    )
    if snapshot is not None:
        if snapshot.get("world_source") in {"client", "server"}:
            world_source = snapshot["world_source"]
        raw_state = snapshot.get("state")
        if not isinstance(raw_state, dict):
            raise repository.MatchShotReadError(
                "Снимок мира не содержит состояние"
            )
        raw_entities = raw_state.get("entities")
        raw_bodies = raw_state.get("bodies")
        if not isinstance(raw_entities, dict) or not isinstance(
            raw_bodies,
            dict,
        ):
            raise repository.MatchShotReadError(
                "Состояние мира повреждено"
            )

        entities: dict[str, dict[str, float | bool]] = {}
        for entity_id, entity_state in raw_entities.items():
            if not isinstance(entity_id, str) or not isinstance(
                entity_state,
                dict,
            ):
                raise repository.MatchShotReadError(
                    "Состояние сущности повреждено"
                )
            if entity_state.get("destroyed") is True:
                entities[entity_id] = {"destroyed": True}
            elif isinstance(entity_state.get("hp"), (int, float)):
                entities[entity_id] = {"hp": float(entity_state["hp"])}
            else:
                raise repository.MatchShotReadError(
                    "Состояние сущности не содержит HP или уничтожение"
                )

        bodies: dict[str, dict[str, Any]] = {}
        for body_id, body_state in raw_bodies.items():
            if not isinstance(body_id, str) or not isinstance(
                body_state,
                dict,
            ):
                raise repository.MatchShotReadError(
                    "Состояние физического тела повреждено"
                )
            try:
                bodies[body_id] = {
                    "x": body_state["x"],
                    "y": body_state["y"],
                    "angle": body_state["angle"],
                }
            except KeyError as error:
                raise repository.MatchShotReadError(
                    "Состояние физического тела неполное"
                ) from error

        authoritative_state = {
            "sequence": shot.sequence,
            "entities": entities,
            "bodies": bodies,
        }

    return schemas.MatchShotResponse(
        id=shot.id,
        match_key=match.match_key,
        shot_key=shot.shot_key,
        sequence=shot.sequence,
        world_source=world_source,
        angle=shot.angle,
        power=shot.power,
        shot_type=shot.shot_type,
        ability_activation_ms=shot.ability_activation_ms,
        goal_scored=shot.goal_scored,
        post_hit=shot.post_hit,
        objects_remaining=shot.objects_remaining,
        footballers_remaining=shot.footballers_remaining,
        status=shot.status,
        simulation_status=shot.simulation_status,
        ticks=shot.ticks,
        simulated_ms=shot.simulated_ms,
        match_status=match.status,
        authoritative_state=authoritative_state,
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
    last_shot = await repository.get_last_match_shot(db, match.id)
    if last_shot is not None:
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
    simulator: simulation.ShotSimulator = simulation.simulation_client,
) -> schemas.MatchShotResponse:
    """Simulate and atomically persist one authoritative ordered shot."""

    record = await repository.get_match_for_attacker(
        db,
        match_key,
        attacker_id,
        for_update=True,
    )
    match = record.match
    existing_by_key = await repository.get_match_shot_by_key(
        db,
        payload.shot_key,
    )
    if existing_by_key is not None:
        matches_payload = (
            existing_by_key.match_id == match.id and
            existing_by_key.sequence == payload.sequence and
            existing_by_key.angle == payload.angle and
            existing_by_key.power == payload.power and
            existing_by_key.shot_type == payload.shot_type and
            existing_by_key.ability_activation_ms ==
                payload.ability_activation_ms
        )
        if not matches_payload:
            raise MatchShotConflictError(
                "Ключ удара уже использован с другими данными"
            )
        logger.info(
            "Duplicate simulated shot accepted",
            extra={
                "event": "match.shot_idempotent",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "attacker_id": attacker_id,
                "shot_id": existing_by_key.id,
                "shot_key": str(existing_by_key.shot_key),
                "shot_sequence": existing_by_key.sequence,
            },
        )
        return _shot_response(match, existing_by_key)

    existing = await repository.get_match_shot(
        db,
        match.id,
        payload.sequence,
    )
    if existing is not None:
        raise MatchShotConflictError(
            "Удар с таким номером уже сохранён с другим ключом"
        )

    await _ensure_match_available(db, match, attacker_id)

    now = datetime.now(UTC)
    if match.processing_shot_key is not None:
        started_at = match.processing_started_at
        if started_at is None:
            raise repository.MatchReadError(
                "Состояние обработки удара повреждено"
            )
        comparison_now = now
        if started_at.tzinfo is None:
            comparison_now = now.replace(tzinfo=None)
        processing_is_stale = (
            comparison_now - started_at
        ).total_seconds() >= rules.SHOT_PROCESSING_TIMEOUT_SECONDS
        if not processing_is_stale:
            raise MatchShotInProgressError(
                "Предыдущий удар ещё обрабатывается"
            )
        logger.warning(
            "Stale match shot claim replaced",
            extra={
                "event": "match.shot_claim_stale",
                "match_id": match.id,
                "match_key": str(match.match_key),
                "stale_shot_key": str(match.processing_shot_key),
                "stale_sequence": match.processing_sequence,
            },
        )

    last_shot = await repository.get_last_match_shot(
        db,
        match.id,
    )
    expected_sequence = (
        rules.FIRST_MATCH_SHOT_SEQUENCE
        if last_shot is None
        else last_shot.sequence + 1
    )
    if payload.sequence != expected_sequence:
        raise MatchShotSequenceError(
            f"Ожидается удар с номером {expected_sequence}"
        )
    needs_initial_state = (
        payload.sequence == rules.FIRST_MATCH_SHOT_SEQUENCE
        and last_shot is None
    )
    if payload.sequence == rules.FIRST_MATCH_SHOT_SEQUENCE:
        source = {
            "type": "defense",
            "defense": match.defense_snapshot,
        }
    else:
        if match.world_snapshot is None:
            raise MatchShotConflictError(
                "Состояние мира для следующего удара отсутствует"
            )
        source = {
            "type": "world_snapshot",
            "world_snapshot": match.world_snapshot,
        }
    await repository.claim_match_shot(
        db,
        match,
        shot_key=payload.shot_key,
        sequence=payload.sequence,
        started_at=now,
    )

    try:
        simulated = await simulator.simulate_shot(
            sequence=payload.sequence,
            source=source,
            angle=payload.angle,
            power=payload.power,
            shot_type=payload.shot_type,
            ability_activation_ms=payload.ability_activation_ms,
            initial_world=(
                payload.initial_world.model_dump()
                if payload.initial_world is not None
                else None
            ),
            client_trace=(
                payload.client_trace.model_dump()
                if payload.client_trace is not None
                else None
            ),
            client_world=payload.client_world.model_dump(),
        )
    except simulation.SimulationUnavailableError as error:
        await repository.release_match_shot_claim(
            db,
            match.id,
            payload.shot_key,
        )
        raise MatchSimulationUnavailableError(str(error)) from error
    except (
        simulation.SimulationRejectedError,
        simulation.SimulationResponseError,
    ) as error:
        await repository.release_match_shot_claim(
            db,
            match.id,
            payload.shot_key,
        )
        raise MatchSimulationFailedError(str(error)) from error

    if (
        simulated.sequence != payload.sequence
        or simulated.world_snapshot.get("sequence") != payload.sequence
    ):
        await repository.release_match_shot_claim(
            db,
            match.id,
            payload.shot_key,
        )
        raise MatchSimulationFailedError(
            "Сервис симуляции вернул результат другого удара"
        )

    record = await repository.get_match_for_attacker(
        db,
        match_key,
        attacker_id,
        for_update=True,
    )
    match = record.match
    if (
        match.processing_shot_key != payload.shot_key
        or match.processing_sequence != payload.sequence
    ):
        completed = await repository.get_match_shot_by_key(
            db,
            payload.shot_key,
        )
        if completed is not None and completed.match_id == match.id:
            return _shot_response(match, completed)
        raise MatchShotInProgressError(
            "Право обработки удара уже перешло другому запросу"
        )

    previous_shot = await repository.get_last_match_shot(db, match.id)
    if previous_shot is not None:
        baseline_objects = previous_shot.objects_remaining
        baseline_footballers = previous_shot.footballers_remaining
    elif simulated.initial_result is not None:
        baseline_objects = simulated.initial_result.objects_remaining
        baseline_footballers = simulated.initial_result.footballers_remaining
    else:
        baseline_objects = None
        baseline_footballers = None
    if (
        baseline_objects is not None
        and baseline_footballers is not None
        and (
            simulated.result.objects_remaining > baseline_objects
            or simulated.result.footballers_remaining >
                baseline_footballers
        )
    ):
        await repository.release_match_shot_claim(
            db,
            match.id,
            payload.shot_key,
        )
        raise MatchSimulationFailedError(
            "Сервис симуляции вернул возрастающее количество объектов"
        )

    completes_match = payload.sequence == rules.MAX_MATCH_SHOT_COUNT
    initial_result = simulated.initial_result if needs_initial_state else None
    shot = await repository.create_match_shot(
        db,
        match,
        sequence=payload.sequence,
        shot_status=MatchShotStatus.SHOT,
        shot_key=payload.shot_key,
        angle=payload.angle,
        power=payload.power,
        shot_type=payload.shot_type,
        ability_activation_ms=payload.ability_activation_ms,
        simulation_status=simulated.status,
        ticks=simulated.ticks,
        simulated_ms=simulated.simulated_ms,
        goal_scored=simulated.result.goal_scored,
        post_hit=simulated.post_hit,
        objects_remaining=simulated.result.objects_remaining,
        footballers_remaining=simulated.result.footballers_remaining,
        world_snapshot=simulated.world_snapshot,
        world_source=MatchWorldSource(simulated.world_source),
        initial_objects=(
            initial_result.objects_remaining
            if initial_result is not None
            else None
        ),
        initial_footballers=(
            initial_result.footballers_remaining
            if initial_result is not None
            else None
        ),
        next_status=MatchStatus.COMPLETED if completes_match else None,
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
            "shot_key": str(shot.shot_key),
            "shot_sequence": shot.sequence,
            "shot_type": shot.shot_type.value,
            "ability_activation_ms": shot.ability_activation_ms,
            "shot_status": shot.status.value,
            "goal_scored": shot.goal_scored,
            "post_hit": shot.post_hit,
            "objects_remaining": shot.objects_remaining,
            "footballers_remaining": shot.footballers_remaining,
            "simulation_status": shot.simulation_status.value,
            "simulation_ticks": shot.ticks,
            "match_status": match.status.value,
        },
    )
    return _shot_response(
        match,
        shot,
        world_snapshot=simulated.world_snapshot,
    )
