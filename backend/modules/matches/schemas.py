from datetime import datetime
from enum import Enum
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from backend.modules.matches import rules
from backend.modules.matches.models import (
    MatchShotSimulationStatus,
    MatchShotStatus,
    MatchShotType,
    MatchStatus,
)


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
        le=rules.MAX_COUNTED_FOOTBALLER_COUNT,
    )
    footballers_remaining: int | None = Field(
        default=None,
        ge=0,
        le=rules.MAX_COUNTED_FOOTBALLER_COUNT,
    )
    footballers_defeated: int | None = Field(
        default=None,
        ge=0,
        le=rules.MAX_COUNTED_FOOTBALLER_COUNT,
    )


class MatchHistoryResponse(BaseModel):
    matches: list[MatchHistoryItemResponse]


class ClientWorldEntityState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destroyed: bool
    hp: float = Field(ge=0, allow_inf_nan=False)


class ClientWorldBodyState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    angle: float = Field(allow_inf_nan=False)


class ClientWorldSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(
        ge=rules.FIRST_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    entities: dict[str, ClientWorldEntityState]
    bodies: dict[str, ClientWorldBodyState]


class InitialWorldBodyState(ClientWorldBodyState):
    velocity_x: float = Field(allow_inf_nan=False)
    velocity_y: float = Field(allow_inf_nan=False)
    angular_velocity: float = Field(allow_inf_nan=False)
    is_sleeping: bool
    position_prev_x: float = Field(allow_inf_nan=False)
    position_prev_y: float = Field(allow_inf_nan=False)
    angle_prev: float = Field(allow_inf_nan=False)
    constraint_impulse_x: float = Field(allow_inf_nan=False)
    constraint_impulse_y: float = Field(allow_inf_nan=False)
    constraint_impulse_angle: float = Field(allow_inf_nan=False)


class InitialWorldSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(
        ge=rules.FIRST_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    bodies: dict[str, InitialWorldBodyState]


class ClientDamageEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tick: PositiveInt
    entity_id: str = Field(min_length=1, max_length=200)
    source_id: str | None = Field(default=None, min_length=1, max_length=200)
    impact_speed: float = Field(ge=0, allow_inf_nan=False)
    damage: float = Field(ge=0, allow_inf_nan=False)
    destroyed: bool


class ClientEventTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(
        ge=rules.FIRST_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    preparation_ticks: PositiveInt
    preparation_status: Literal["settled", "max_ticks"]
    events: list[ClientDamageEvent] = Field(max_length=500)


class MatchShotCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shot_key: UUID
    sequence: int = Field(
        ge=rules.FIRST_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    angle: float = Field(allow_inf_nan=False)
    power: float = Field(
        ge=0,
        le=1,
        allow_inf_nan=False,
    )
    shot_type: MatchShotType = MatchShotType.NORMAL
    ability_activation_ms: float | None = Field(
        default=None,
        ge=0,
        le=rules.MAX_SHOT_ABILITY_ACTIVATION_MS,
        allow_inf_nan=False,
    )
    initial_world: InitialWorldSnapshot | None = None
    client_trace: ClientEventTrace | None = None
    client_world: ClientWorldSnapshot

    @model_validator(mode="after")
    def validate_shot_ability(self) -> Self:
        if (
            self.shot_type == MatchShotType.BOMB
            and self.ability_activation_ms is None
        ):
            raise ValueError("Для взрывного удара требуется момент активации")
        if (
            self.shot_type != MatchShotType.BOMB
            and self.ability_activation_ms is not None
        ):
            raise ValueError(
                "Момент активации допустим только для взрывного удара"
            )
        if self.client_world.sequence != self.sequence:
            raise ValueError("Состояние клиента относится к другому удару")
        if self.initial_world is not None:
            if self.sequence != rules.FIRST_MATCH_SHOT_SEQUENCE:
                raise ValueError(
                    "Начальное состояние допустимо только для первого удара"
                )
            if self.initial_world.sequence != self.sequence:
                raise ValueError(
                    "Начальное состояние относится к другому удару"
                )
        if self.client_trace is not None:
            if self.sequence != rules.FIRST_MATCH_SHOT_SEQUENCE:
                raise ValueError(
                    "Трассировка допустима только для первого удара"
                )
            if self.client_trace.sequence != self.sequence:
                raise ValueError(
                    "Трассировка относится к другому удару"
                )
        return self


class MatchShotResponse(BaseModel):
    id: PositiveInt
    match_key: UUID
    shot_key: UUID
    sequence: int = Field(
        ge=rules.FIRST_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    world_source: Literal["client", "server"]
    angle: float
    power: float = Field(ge=0, le=1)
    shot_type: MatchShotType
    ability_activation_ms: float | None = Field(default=None, ge=0)
    goal_scored: bool
    post_hit: bool
    objects_remaining: int = Field(ge=0)
    footballers_remaining: int = Field(
        ge=0,
        le=rules.MAX_COUNTED_FOOTBALLER_COUNT,
    )
    status: MatchShotStatus
    simulation_status: MatchShotSimulationStatus
    ticks: PositiveInt
    simulated_ms: float = Field(gt=0)
    match_status: MatchStatus
    authoritative_state: dict[str, Any] | None = None
    created_at: datetime
