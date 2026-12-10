"""Evaluation of server-controlled achievement conditions."""

from __future__ import annotations

from hashlib import sha256
import json

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.achievements import repository, schemas
from backend.modules.achievements.models import (
    Achievement,
    AchievementMetric,
    AchievementScope,
)
from backend.modules.matches.models import MatchShotType


def _catalog_fingerprint(
    states: list[schemas.StoredAchievementState],
) -> str:
    """Fingerprint only fields that can change evaluation results."""

    definitions = [
        {
            "id": state.achievement.id,
            "metric": state.achievement.metric.value,
            "scope": state.achievement.scope.value,
            "target": state.achievement.target,
            "condition_filters": state.achievement.condition_filters,
        }
        for state in states
    ]
    payload = json.dumps(
        definitions,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def _build_statistics(
    user_id: int,
    matches: list[schemas.CompletedMatchStatistics],
) -> schemas.UserAchievementStatistics:
    attacks = [match for match in matches if match.attacker_id == user_id]
    defenses = [match for match in matches if match.defender_id == user_id]

    current_streak = 0
    best_streak = 0
    for match in attacks:
        if match.goals_scored > 0:
            current_streak += 1
            best_streak = max(best_streak, current_streak)
        else:
            current_streak = 0

    return schemas.UserAchievementStatistics(
        max_goals_single_match=max(
            (match.goals_scored for match in attacks),
            default=0,
        ),
        max_post_hits_single_match=max(
            (match.post_hits for match in attacks),
            default=0,
        ),
        max_bomb_goals_single_match=max(
            (match.bomb_goals for match in attacks),
            default=0,
        ),
        max_boost_goals_single_match=max(
            (match.boost_goals for match in attacks),
            default=0,
        ),
        lifetime_post_hits=sum(match.post_hits for match in attacks),
        lifetime_footballers_defeated=sum(
            match.footballers_defeated for match in attacks
        ),
        lifetime_teams_destroyed=sum(
            1 for match in attacks if match.team_destroyed
        ),
        best_scoring_streak=best_streak,
        lifetime_clean_sheets=sum(
            1 for match in defenses if match.goals_scored == 0
        ),
    )


def _resolve_achievement_value(
    achievement: Achievement,
    statistics: schemas.UserAchievementStatistics,
) -> int | None:
    filters = achievement.condition_filters

    if achievement.scope == AchievementScope.SINGLE_MATCH:
        if achievement.metric == AchievementMetric.POST_HITS and not filters:
            return statistics.max_post_hits_single_match
        if achievement.metric == AchievementMetric.GOALS_SCORED:
            if not filters:
                return statistics.max_goals_single_match
            if filters == {"shot_type": MatchShotType.BOMB.value}:
                return statistics.max_bomb_goals_single_match
            if filters == {"shot_type": MatchShotType.BOOST.value}:
                return statistics.max_boost_goals_single_match

    if achievement.scope == AchievementScope.LIFETIME and not filters:
        if achievement.metric == AchievementMetric.POST_HITS:
            return statistics.lifetime_post_hits
        if achievement.metric == AchievementMetric.FOOTBALLERS_DEFEATED:
            return statistics.lifetime_footballers_defeated
        if achievement.metric == AchievementMetric.TEAMS_DESTROYED:
            return statistics.lifetime_teams_destroyed
        if achievement.metric == AchievementMetric.CLEAN_SHEETS:
            return statistics.lifetime_clean_sheets

    if (
        achievement.scope == AchievementScope.STREAK
        and achievement.metric == AchievementMetric.MATCHES_WITH_GOAL
        and not filters
    ):
        return statistics.best_scoring_streak

    return None


async def evaluate_user_achievements(
    db: AsyncSession,
    user_id: int,
) -> list[Achievement]:
    """Evaluate one user and return only awards inserted by this call."""

    result = await sync_user_achievements(db, user_id)
    return [
        state.achievement
        for state in result.achievements
        if state.achievement.id in result.newly_awarded_ids
    ]


async def sync_user_achievements(
    db: AsyncSession,
    user_id: int,
) -> schemas.AchievementSyncResult:
    """Evaluate one user and return the complete current catalog state."""

    states = await repository.get_achievement_states(db, user_id)
    check_state = await repository.get_check_state(db, user_id)
    match_revision = (
        check_state.match_revision
        if check_state is not None
        else 0
    )
    catalog_fingerprint = _catalog_fingerprint(states)
    if (
        check_state is not None
        and check_state.checked_match_revision == match_revision
        and check_state.catalog_fingerprint == catalog_fingerprint
    ):
        return schemas.AchievementSyncResult(
            achievements=tuple(states),
            newly_awarded_ids=frozenset(),
        )

    pending = [
        state.achievement
        for state in states
        if state.awarded_at is None
    ]
    if not pending:
        await repository.save_check_state(
            db,
            user_id,
            checked_match_revision=match_revision,
            catalog_fingerprint=catalog_fingerprint,
        )
        return schemas.AchievementSyncResult(
            achievements=tuple(states),
            newly_awarded_ids=frozenset(),
        )

    matches = await repository.get_completed_match_statistics(db, user_id)
    statistics = _build_statistics(user_id, matches)
    grants = []
    for achievement in pending:
        value = _resolve_achievement_value(achievement, statistics)
        if value is None:
            logger.warning(
                "Unsupported achievement condition skipped",
                extra={
                    "event": "achievement.condition_unsupported",
                    "achievement_id": achievement.id,
                    "achievement_code": achievement.code,
                    "achievement_metric": achievement.metric.value,
                    "achievement_scope": achievement.scope.value,
                },
            )
            continue
        if value >= achievement.target:
            grants.append(
                schemas.AchievementGrant(
                    user_id=user_id,
                    achievement=achievement,
                )
            )

    if not grants:
        await repository.save_check_state(
            db,
            user_id,
            checked_match_revision=match_revision,
            catalog_fingerprint=catalog_fingerprint,
        )
        return schemas.AchievementSyncResult(
            achievements=tuple(states),
            newly_awarded_ids=frozenset(),
        )

    grant_result = await repository.grant_achievements(db, grants)
    requested_ids = {
        grant.achievement.id
        for grant in grants
        if grant.achievement.id is not None
    }
    if grant_result.achievement_ids != requested_ids:
        states = await repository.get_achievement_states(db, user_id)
    else:
        states = [
            schemas.StoredAchievementState(
                achievement=state.achievement,
                awarded_at=(
                    grant_result.awarded_at
                    if state.achievement.id in grant_result.achievement_ids
                    else state.awarded_at
                ),
            )
            for state in states
        ]
    await repository.save_check_state(
        db,
        user_id,
        checked_match_revision=match_revision,
        catalog_fingerprint=catalog_fingerprint,
    )
    logger.info(
        "User achievements evaluated",
        extra={
            "event": "achievement.evaluated",
            "user_id": user_id,
            "pending_count": len(pending),
            "awarded_count": len(grant_result.achievement_ids),
            "awarded_ids": sorted(grant_result.achievement_ids),
        },
    )
    return schemas.AchievementSyncResult(
        achievements=tuple(states),
        newly_awarded_ids=grant_result.achievement_ids,
    )
