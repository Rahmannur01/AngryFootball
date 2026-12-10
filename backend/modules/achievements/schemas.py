from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

from backend.modules.achievements.models import (
    Achievement as AchievementModel,
)
from backend.modules.achievements.models import (
    AchievementDifficulty,
    AchievementScope,
)


@dataclass(frozen=True)
class CompletedMatchStatistics:
    """Authoritative per-match values derived from persisted shots."""

    match_id: int
    attacker_id: int
    defender_id: int
    completed_at: datetime
    goals_scored: int
    post_hits: int
    bomb_goals: int
    boost_goals: int
    initial_footballers: int
    footballers_remaining: int

    @property
    def footballers_defeated(self) -> int:
        return max(
            0,
            self.initial_footballers - self.footballers_remaining,
        )

    @property
    def team_destroyed(self) -> bool:
        return self.footballers_remaining == 0


@dataclass(frozen=True)
class UserAchievementStatistics:
    """Values needed to evaluate every supported achievement condition."""

    max_goals_single_match: int
    max_post_hits_single_match: int
    max_bomb_goals_single_match: int
    max_boost_goals_single_match: int
    lifetime_post_hits: int
    lifetime_footballers_defeated: int
    lifetime_teams_destroyed: int
    best_scoring_streak: int
    lifetime_clean_sheets: int


@dataclass(frozen=True)
class AchievementGrant:
    """A new permanent achievement award for one user."""

    user_id: int
    achievement: AchievementModel


@dataclass(frozen=True)
class StoredAchievementState:
    """An achievement definition and its award state for one user."""

    achievement: AchievementModel
    awarded_at: datetime | None


@dataclass(frozen=True)
class AchievementGrantResult:
    """Rows inserted by one idempotent award operation."""

    achievement_ids: frozenset[int]
    awarded_at: datetime | None


@dataclass(frozen=True)
class AchievementSyncResult:
    """Full catalog state after evaluating one user."""

    achievements: tuple[StoredAchievementState, ...]
    newly_awarded_ids: frozenset[int]


class AchievementResponse(BaseModel):
    id: int
    code: str
    title: str
    description: str
    scope: AchievementScope
    target: int
    category: str
    difficulty: AchievementDifficulty
    group_code: str | None
    tier: int | None
    sort_order: int
    unlocked: bool
    image: str
    awarded_at: datetime | None


class AchievementCheckResponse(BaseModel):
    achievements: list[AchievementResponse]
    newly_awarded_ids: list[int]
