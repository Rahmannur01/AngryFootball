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
        CheckConstraint(
            "attacker_id <> defender_id",
            name="ck_matches_different_players",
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
    )


class MatchShot(Base):
    """A coarse client-side snapshot captured at start or after a shot."""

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
    objects_remaining: Mapped[int]
    footballers_remaining: Mapped[int]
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
    )
