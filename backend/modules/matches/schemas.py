from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from backend.modules.matches import rules
from backend.modules.matches.models import MatchStatus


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
