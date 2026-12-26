from __future__ import annotations

from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from backend.modules.football_stats.models import (
    FootballStatisticsPeriodStatus,
)
from backend.modules.team import schemas as team_schemas


class FootballStatisticsPeriodCreateRequest(BaseModel):
    """Admin input for creating or continuing a statistics period."""

    model_config = ConfigDict(extra="forbid")

    season: int = Field(ge=2000, le=2100)
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_date_order(self) -> Self:
        if self.start_date > self.end_date:
            raise ValueError(
                "Начальная дата периода не может быть позже конечной"
            )
        return self


class FootballStatisticsPeriodResponse(BaseModel):
    """Created or existing statistics period returned to an admin."""

    model_config = ConfigDict(from_attributes=True)

    id: PositiveInt
    season: int = Field(ge=2000, le=2100)
    start_date: date
    end_date: date
    status: FootballStatisticsPeriodStatus


class FootballStatisticsLeagueProgressResponse(BaseModel):
    league_id: PositiveInt
    total: int = Field(ge=0)
    pending: int = Field(ge=0)
    completed: int = Field(ge=0)


class FootballStatisticsPeriodProgressResponse(BaseModel):
    period_id: PositiveInt
    total: int = Field(ge=0)
    pending: int = Field(ge=0)
    completed: int = Field(ge=0)
    leagues: list[FootballStatisticsLeagueProgressResponse]


class CreateFixturesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    league_id: PositiveInt


class CreateFixturesResponse(BaseModel):
    period_id: PositiveInt
    league_id: PositiveInt
    fixtures_count: int = Field(ge=0)


class CreateFixtureStatisticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    league_id: PositiveInt
    fixtures_limit: PositiveInt


class CreateFixtureStatisticsResponse(BaseModel):
    period_id: PositiveInt
    league_id: PositiveInt
    completed_fixtures_count: int = Field(ge=0)
    statistics_count: int = Field(ge=0)


class FootballerStatisticsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    matches: int = Field(ge=0)
    minutes: int = Field(ge=0)
    average_rating: float | None = Field(default=None, ge=0, le=10)

    saves: int = Field(ge=0)
    goals_conceded: int = Field(ge=0)

    tackles: int = Field(ge=0)
    interceptions: int = Field(ge=0)
    duels_won: int = Field(ge=0)

    key_passes: int = Field(ge=0)
    dribbles_successful: int = Field(ge=0)

    shots_on_target: int = Field(ge=0)
    goals: int = Field(ge=0)
    assists: int = Field(ge=0)


class UserFootballerStatisticsResponse(
    team_schemas.UserFootballer
):
    statistics: FootballerStatisticsResponse | None