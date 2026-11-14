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
