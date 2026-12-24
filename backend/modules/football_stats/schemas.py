from __future__ import annotations

from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from backend.modules.football_stats.models import (
    FootballStatisticsPeriodStatus,
)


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
