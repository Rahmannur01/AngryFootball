from datetime import datetime
from enum import Enum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from backend.modules.matches import rules
from backend.modules.matches.models import MatchShotStatus, MatchStatus


class DefensePlayerSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    footballer_id: PositiveInt
    character_type_id: PositiveInt | None
    slot_id: int = Field(
        ge=rules.MIN_SLOT_ID,
        le=rules.MAX_SLOT_ID,
    )


class DefenseSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bus_id: PositiveInt
    players: list[DefensePlayerSnapshot] = Field(
        max_length=rules.MAX_DEFENSE_PLAYER_COUNT,
    )

    @model_validator(mode="after")
    def validate_complete_defense(self) -> Self:
        footballer_ids = [player.footballer_id for player in self.players]
        if len(set(footballer_ids)) != len(footballer_ids):
            raise ValueError("Защита содержит повторяющихся футболистов")

        slot_ids = [player.slot_id for player in self.players]
        if len(set(slot_ids)) != len(slot_ids):
            raise ValueError("Защита содержит повторяющиеся места")

        return self


class OpponentResponse(BaseModel):
    username: str
    avatar_url: str | None


class MatchCreatedResponse(BaseModel):
    match_key: UUID
    opponent: OpponentResponse


class MatchResponse(BaseModel):
    match_key: UUID
    status: MatchStatus
    expires_at: datetime
    opponent: OpponentResponse
    defense: DefenseSnapshot


class MatchHistoryRole(str, Enum):
    ATTACK = "attack"
    DEFENSE = "defense"


class MatchHistoryItemResponse(BaseModel):
    match_key: UUID
    status: MatchStatus
    created_at: datetime
    completed_at: datetime | None
    opponent: OpponentResponse
    shots_count: int = Field(ge=0, le=rules.MAX_MATCH_SHOT_COUNT)
    goals_scored: int = Field(ge=0, le=rules.MAX_MATCH_SHOT_COUNT)
    initial_objects: int | None = Field(default=None, ge=0)
    objects_remaining: int | None = Field(default=None, ge=0)
    objects_destroyed: int | None = Field(default=None, ge=0)
    initial_footballers: int | None = Field(
        default=None,
        ge=0,
        le=rules.MAX_DEFENSE_PLAYER_COUNT,
    )
    footballers_remaining: int | None = Field(
        default=None,
        ge=0,
        le=rules.MAX_DEFENSE_PLAYER_COUNT,
    )
    footballers_defeated: int | None = Field(
        default=None,
        ge=0,
        le=rules.MAX_DEFENSE_PLAYER_COUNT,
    )


class MatchHistoryResponse(BaseModel):
    matches: list[MatchHistoryItemResponse]


class MatchShotCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(
        ge=rules.INITIAL_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    goal_scored: bool
    objects_remaining: int = Field(ge=0)
    footballers_remaining: int = Field(
        ge=0,
        le=rules.MAX_DEFENSE_PLAYER_COUNT,
    )

    @model_validator(mode="after")
    def validate_initial_state(self) -> Self:
        if (
            self.sequence == rules.INITIAL_MATCH_SHOT_SEQUENCE
            and self.goal_scored
        ):
            raise ValueError("Начальное состояние не может содержать гол")
        return self


class MatchShotResponse(BaseModel):
    id: PositiveInt
    match_key: UUID
    sequence: int = Field(
        ge=rules.INITIAL_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    goal_scored: bool
    objects_remaining: int = Field(ge=0)
    footballers_remaining: int = Field(
        ge=0,
        le=rules.MAX_DEFENSE_PLAYER_COUNT,
    )
    status: MatchShotStatus
    match_status: MatchStatus
    created_at: datetime
