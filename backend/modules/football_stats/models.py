from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum as SQLAlchemyEnum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base
from backend.modules.catalog.models import Footballer


class FootballStatisticsPeriodStatus(StrEnum):
    """Lifecycle state of a half-month football statistics import."""

    LOADING = "loading"
    ACTIVE = "active"
    FAILED = "failed"
    COMPLETED = "completed"


class FootballStatisticsFixtureImportStatus(StrEnum):
    """Lifecycle state of one fixture statistics import."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class FootballStatisticsPeriod(Base):
    """A completed or in-progress half-month statistics import window."""

    __tablename__ = "football_statistics_periods"

    id: Mapped[int] = mapped_column(primary_key=True)
    season: Mapped[int]
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[FootballStatisticsPeriodStatus] = mapped_column(
        SQLAlchemyEnum(
            FootballStatisticsPeriodStatus,
            name="football_statistics_period_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                period_status.value for period_status in enum_class
            ],
        ),
        default=FootballStatisticsPeriodStatus.LOADING,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )

    fixture_statistics: Mapped[list[FootballerFixtureStatistic]] = relationship(
        back_populates="period",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    fixture_imports: Mapped[list[FootballStatisticsFixtureImport]] = relationship(
        back_populates="period",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "season",
            "start_date",
            "end_date",
            name="uq_football_statistics_periods_window",
        ),
        CheckConstraint(
            "season >= 2000 AND season <= 2100",
            name="ck_football_statistics_periods_season_range",
        ),
        CheckConstraint(
            "end_date >= start_date",
            name="ck_football_statistics_periods_date_order",
        ),
        Index(
            "ix_football_statistics_periods_status",
            "status",
        ),
    )


class FootballStatisticsFixtureImport(Base):
    """Tracks fetching and persistence of one fixture in an import period."""

    __tablename__ = "football_statistics_fixture_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(
        ForeignKey("football_statistics_periods.id", ondelete="CASCADE"),
    )
    api_fixture_id: Mapped[int]
    api_league_id: Mapped[int]
    fixture_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[FootballStatisticsFixtureImportStatus] = mapped_column(
        SQLAlchemyEnum(
            FootballStatisticsFixtureImportStatus,
            name="football_statistics_fixture_import_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                import_status.value for import_status in enum_class
            ],
        ),
        default=FootballStatisticsFixtureImportStatus.PENDING,
    )
    attempts: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    period: Mapped[FootballStatisticsPeriod] = relationship(
        back_populates="fixture_imports",
    )

    __table_args__ = (
        UniqueConstraint(
            "period_id",
            "api_fixture_id",
            name="uq_football_statistics_fixture_imports_period_fixture",
        ),
        CheckConstraint(
            "attempts >= 0",
            name="ck_football_statistics_fixture_imports_attempts_nonnegative",
        ),
        Index(
            "ix_football_statistics_fixture_imports_period_status",
            "period_id",
            "status",
        ),
        Index(
            "ix_football_statistics_fixture_imports_league_date",
            "api_league_id",
            "fixture_date",
        ),
    )


class FootballerFixtureStatistic(Base):
    """A real footballer's statistics from one fixture in an import period."""

    __tablename__ = "footballer_fixture_statistics"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(
        ForeignKey("football_statistics_periods.id", ondelete="CASCADE"),
    )
    footballer_id: Mapped[int] = mapped_column(
        ForeignKey("footballers.id", ondelete="CASCADE"),
    )
    api_fixture_id: Mapped[int]
    api_team_id: Mapped[int]
    api_league_id: Mapped[int]
    fixture_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    minutes: Mapped[int | None]
    shirt_number: Mapped[int | None]
    position: Mapped[str | None] = mapped_column(String(10))
    rating: Mapped[Decimal | None] = mapped_column(Numeric(8, 6))
    captain: Mapped[bool | None]
    substitute: Mapped[bool | None]
    offsides: Mapped[int | None]

    shots_total: Mapped[int | None]
    shots_on_target: Mapped[int | None]

    goals: Mapped[int | None]
    goals_conceded: Mapped[int | None]
    assists: Mapped[int | None]
    saves: Mapped[int | None]

    passes_total: Mapped[int | None]
    key_passes: Mapped[int | None]
    passes_accurate: Mapped[int | None]

    tackles: Mapped[int | None]
    blocks: Mapped[int | None]
    interceptions: Mapped[int | None]

    duels: Mapped[int | None]
    duels_won: Mapped[int | None]

    dribbles_attempted: Mapped[int | None]
    dribbles_successful: Mapped[int | None]
    dribbled_past: Mapped[int | None]

    fouls_drawn: Mapped[int | None]
    fouls_committed: Mapped[int | None]

    yellow_cards: Mapped[int | None]
    red_cards: Mapped[int | None]

    penalties_won: Mapped[int | None]
    penalties_committed: Mapped[int | None]
    penalties_scored: Mapped[int | None]
    penalties_missed: Mapped[int | None]
    penalties_saved: Mapped[int | None]

    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )

    period: Mapped[FootballStatisticsPeriod] = relationship(
        back_populates="fixture_statistics",
    )
    footballer: Mapped[Footballer] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "api_fixture_id",
            "footballer_id",
            name="uq_footballer_fixture_statistics_fixture_footballer",
        ),
        CheckConstraint(
            "minutes IS NULL OR minutes >= 0",
            name="ck_footballer_fixture_statistics_minutes_nonnegative",
        ),
        CheckConstraint(
            "shirt_number IS NULL OR shirt_number BETWEEN 0 AND 99",
            name="ck_footballer_fixture_statistics_shirt_number_range",
        ),
        CheckConstraint(
            "rating IS NULL OR rating BETWEEN 0 AND 10",
            name="ck_footballer_fixture_statistics_rating_range",
        ),
        Index(
            "ix_footballer_fixture_statistics_period_footballer",
            "period_id",
            "footballer_id",
        ),
        Index(
            "ix_footballer_fixture_statistics_league_date",
            "api_league_id",
            "fixture_date",
        ),
        Index(
            "ix_footballer_fixture_statistics_footballer_date",
            "footballer_id",
            "fixture_date",
        ),
    )
