from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SQLAlchemyEnum,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


FILTERS_TYPE = JSON().with_variant(JSONB, "postgresql")


class AchievementMetric(StrEnum):
    """Server-controlled statistic evaluated by an achievement."""

    POST_HITS = "post_hits"
    GOALS_SCORED = "goals_scored"
    FOOTBALLERS_DEFEATED = "footballers_defeated"
    TEAMS_DESTROYED = "teams_destroyed"
    MATCHES_WITH_GOAL = "matches_with_goal"
    CLEAN_SHEETS = "clean_sheets"


class AchievementScope(StrEnum):
    """Window in which an achievement condition must be satisfied."""

    SINGLE_MATCH = "single_match"
    LIFETIME = "lifetime"
    STREAK = "streak"


class AchievementDifficulty(StrEnum):
    """Reward class representing achievement difficulty."""

    CERTIFICATE = "certificate"
    MEDAL = "medal"
    CUP = "cup"


class Achievement(Base):
    """A reusable server-evaluated achievement definition."""

    __tablename__ = "achievements"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text)
    metric: Mapped[AchievementMetric] = mapped_column(
        SQLAlchemyEnum(
            AchievementMetric,
            name="achievement_metric",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                metric.value for metric in enum_class
            ],
        ),
    )
    scope: Mapped[AchievementScope] = mapped_column(
        SQLAlchemyEnum(
            AchievementScope,
            name="achievement_scope",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                scope.value for scope in enum_class
            ],
        ),
    )
    target: Mapped[int]
    condition_filters: Mapped[dict[str, Any]] = mapped_column(
        FILTERS_TYPE,
        default=dict,
    )
    locked_image: Mapped[str] = mapped_column(String(500))
    unlocked_image: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(50))
    difficulty: Mapped[AchievementDifficulty] = mapped_column(
        SQLAlchemyEnum(
            AchievementDifficulty,
            name="achievement_difficulty",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                difficulty.value for difficulty in enum_class
            ],
        ),
    )
    group_code: Mapped[str | None] = mapped_column(
        String(100),
        default=None,
    )
    tier: Mapped[int | None] = mapped_column(default=None)
    sort_order: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    awards: Mapped[list[UserAchievement]] = relationship(
        back_populates="achievement",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "code",
            name="uq_achievements_code",
        ),
        CheckConstraint(
            "target > 0",
            name="ck_achievements_target_positive",
        ),
        CheckConstraint(
            "tier IS NULL OR tier > 0",
            name="ck_achievements_tier_positive",
        ),
        CheckConstraint(
            "sort_order >= 0",
            name="ck_achievements_sort_order_nonnegative",
        ),
    )


class UserAchievement(Base):
    """An achievement permanently awarded to a user."""

    __tablename__ = "user_achievements"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
    )
    achievement_id: Mapped[int] = mapped_column(
        ForeignKey("achievements.id", ondelete="CASCADE"),
    )
    awarded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )

    achievement: Mapped[Achievement] = relationship(
        back_populates="awards",
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "achievement_id",
            name="uq_user_achievements_user_id_achievement_id",
        ),
    )


class UserAchievementCheckState(Base):
    """Lightweight revision checkpoint for lazy achievement evaluation."""

    __tablename__ = "user_achievement_check_states"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    match_revision: Mapped[int] = mapped_column(default=0)
    checked_match_revision: Mapped[int | None] = mapped_column(default=None)
    catalog_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        default=None,
    )
    checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )

    __table_args__ = (
        CheckConstraint(
            "match_revision >= 0",
            name="ck_user_achievement_check_states_match_revision",
        ),
        CheckConstraint(
            "checked_match_revision IS NULL "
            "OR checked_match_revision >= 0",
            name=(
                "ck_user_achievement_check_states_checked_match_revision"
            ),
        ),
    )
