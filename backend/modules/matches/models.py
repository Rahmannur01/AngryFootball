from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum as SQLAlchemyEnum,
    Float,
    ForeignKey,
    Index,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


SNAPSHOT_TYPE = JSON().with_variant(JSONB, "postgresql")


class MatchStatus(StrEnum):
    """Lifecycle states of an asynchronous attack."""

    CREATED = "created"
    COMPLETED = "completed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class MatchShotStatus(StrEnum):
    """Kind of state stored in a match shot row."""

    START = "start"
    SHOT = "shot"


class MatchShotSimulationStatus(StrEnum):
    """Terminal state returned by the physics simulator."""

    SETTLED = "settled"
    MAX_TICKS = "max_ticks"


class MatchShotType(StrEnum):
    """Player-selected behavior reproduced by the simulator."""

    NORMAL = "normal"
    BOOST = "boost"
    BOMB = "bomb"


class MatchWorldSource(StrEnum):
    """World selected as authoritative after a simulated shot."""

    CLIENT = "client"
    SERVER = "server"


class Match(Base):
    """An attack bound to an immutable defense snapshot."""

    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_key: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        default=uuid4,
    )
    attacker_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
    )
    defender_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
    )
    defense_snapshot: Mapped[dict[str, Any]] = mapped_column(SNAPSHOT_TYPE)
    world_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        SNAPSHOT_TYPE,
        default=None,
    )
    world_source: Mapped[MatchWorldSource | None] = mapped_column(
        SQLAlchemyEnum(
            MatchWorldSource,
            name="match_world_source",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                source.value for source in enum_class
            ],
        ),
        default=None,
    )
    processing_shot_key: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        default=None,
    )
    processing_sequence: Mapped[int | None] = mapped_column(default=None)
    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )
    status: Mapped[MatchStatus] = mapped_column(
        SQLAlchemyEnum(
            MatchStatus,
            name="match_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                status.value for status in enum_class
            ],
        ),
        default=MatchStatus.CREATED,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )

    __table_args__ = (
        UniqueConstraint(
            "match_key",
            name="uq_matches_match_key",
        ),
        UniqueConstraint(
            "processing_shot_key",
            name="uq_matches_processing_shot_key",
        ),
        CheckConstraint(
            "attacker_id <> defender_id",
            name="ck_matches_different_players",
        ),
        CheckConstraint(
            "processing_sequence BETWEEN 1 AND 10",
            name="ck_matches_processing_sequence_range",
        ),
        CheckConstraint(
            "(processing_shot_key IS NULL "
            "AND processing_sequence IS NULL "
            "AND processing_started_at IS NULL) "
            "OR (processing_shot_key IS NOT NULL "
            "AND processing_sequence IS NOT NULL "
            "AND processing_started_at IS NOT NULL)",
            name="ck_matches_processing_fields_complete",
        ),
        Index(
            "ix_matches_attacker_id_created_at",
            "attacker_id",
            "created_at",
        ),
        Index(
            "ix_matches_defender_id_created_at",
            "defender_id",
            "created_at",
        ),
        Index(
            "ix_matches_status_expires_at",
            "status",
            "expires_at",
        ),
        Index(
            "ix_matches_processing_started_at",
            "processing_started_at",
        ),
    )


class MatchShot(Base):
    """An initial state or an authoritative result of one simulated shot."""

    __tablename__ = "match_shots"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"),
    )
    sequence: Mapped[int]
    status: Mapped[MatchShotStatus] = mapped_column(
        SQLAlchemyEnum(
            MatchShotStatus,
            name="match_shot_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                status.value for status in enum_class
            ],
        ),
    )
    goal_scored: Mapped[bool] = mapped_column(default=False)
    post_hit: Mapped[bool] = mapped_column(default=False)
    objects_remaining: Mapped[int]
    footballers_remaining: Mapped[int]
    shot_key: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        default=None,
    )
    angle: Mapped[float | None] = mapped_column(Float, default=None)
    power: Mapped[float | None] = mapped_column(Float, default=None)
    shot_type: Mapped[MatchShotType | None] = mapped_column(
        SQLAlchemyEnum(
            MatchShotType,
            name="match_shot_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                shot_type.value for shot_type in enum_class
            ],
        ),
        default=None,
    )
    ability_activation_ms: Mapped[float | None] = mapped_column(
        Float,
        default=None,
    )
    simulation_status: Mapped[MatchShotSimulationStatus | None] = mapped_column(
        SQLAlchemyEnum(
            MatchShotSimulationStatus,
            name="match_shot_simulation_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [
                status.value for status in enum_class
            ],
        ),
        default=None,
    )
    ticks: Mapped[int | None] = mapped_column(default=None)
    simulated_ms: Mapped[float | None] = mapped_column(Float, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )

    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "sequence",
            name="uq_match_shots_match_id_sequence",
        ),
        UniqueConstraint(
            "shot_key",
            name="uq_match_shots_shot_key",
        ),
        CheckConstraint(
            "sequence BETWEEN 0 AND 10",
            name="ck_match_shots_sequence_range",
        ),
        CheckConstraint(
            "objects_remaining >= 0",
            name="ck_match_shots_objects_remaining_nonnegative",
        ),
        CheckConstraint(
            "footballers_remaining BETWEEN 0 AND 10",
            name="ck_match_shots_footballers_remaining_range",
        ),
        CheckConstraint(
            "power BETWEEN 0 AND 1",
            name="ck_match_shots_power_range",
        ),
        CheckConstraint(
            "ability_activation_ms >= 0",
            name="ck_match_shots_ability_activation_ms_nonnegative",
        ),
        CheckConstraint(
            "(sequence = 0 AND shot_type IS NULL) "
            "OR (sequence <> 0 AND shot_type IS NOT NULL)",
            name="ck_match_shots_shot_type_by_sequence",
        ),
        CheckConstraint(
            "(shot_type = 'bomb' AND ability_activation_ms IS NOT NULL) "
            "OR (shot_type IN ('normal', 'boost') "
            "AND ability_activation_ms IS NULL) "
            "OR (shot_type IS NULL AND ability_activation_ms IS NULL)",
            name="ck_match_shots_ability_matches_type",
        ),
        CheckConstraint(
            "ticks > 0",
            name="ck_match_shots_ticks_positive",
        ),
        CheckConstraint(
            "simulated_ms > 0",
            name="ck_match_shots_simulated_ms_positive",
        ),
        CheckConstraint(
            "(shot_key IS NULL "
            "AND angle IS NULL "
            "AND power IS NULL "
            "AND simulation_status IS NULL "
            "AND ticks IS NULL "
            "AND simulated_ms IS NULL) "
            "OR (shot_key IS NOT NULL "
            "AND angle IS NOT NULL "
            "AND power IS NOT NULL "
            "AND simulation_status IS NOT NULL "
            "AND ticks IS NOT NULL "
            "AND simulated_ms IS NOT NULL)",
            name="ck_match_shots_simulation_fields_complete",
        ),
        CheckConstraint(
            "sequence <> 0 OR shot_key IS NULL",
            name="ck_match_shots_initial_state_not_simulated",
        ),
    )
