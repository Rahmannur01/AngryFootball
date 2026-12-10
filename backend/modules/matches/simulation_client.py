"""Async HTTP client for the authoritative Matter.js simulation service."""

from __future__ import annotations

from typing import Any, Literal, Protocol, Self

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    ValidationError,
    model_validator,
)

from backend.core.config import settings
from backend.modules.matches import rules
from backend.modules.matches.models import (
    MatchShotSimulationStatus,
    MatchShotType,
)


class SimulationClientError(RuntimeError):
    """Base error raised while calling the simulation service."""


class SimulationUnavailableError(SimulationClientError):
    """Raised when the simulation service cannot be reached in time."""


class SimulationRejectedError(SimulationClientError):
    """Raised when the simulation service rejects FastAPI's request."""


class SimulationResponseError(SimulationClientError):
    """Raised when the simulation service returns an invalid response."""


class SimulationShotResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal_scored: bool
    objects_remaining: int = Field(ge=0)
    footballers_remaining: int = Field(
        ge=0,
        le=rules.MAX_COUNTED_FOOTBALLER_COUNT,
    )


class SimulationShotResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sequence: int = Field(
        ge=rules.FIRST_MATCH_SHOT_SEQUENCE,
        le=rules.MAX_MATCH_SHOT_COUNT,
    )
    world_source: Literal["client", "server"]
    post_hit: bool
    status: MatchShotSimulationStatus
    ticks: PositiveInt
    simulated_ms: float = Field(gt=0, allow_inf_nan=False)
    initial_result: SimulationShotResult | None = None
    result: SimulationShotResult
    world_snapshot: dict[str, Any]

    @model_validator(mode="after")
    def validate_initial_result(self) -> Self:
        if (
            self.sequence == rules.FIRST_MATCH_SHOT_SEQUENCE
            and self.initial_result is None
        ):
            raise ValueError("Первый удар не содержит начальное состояние")
        return self


class ShotSimulator(Protocol):
    async def simulate_shot(
        self,
        *,
        sequence: int,
        source: dict[str, Any],
        angle: float,
        power: float,
        shot_type: MatchShotType = MatchShotType.NORMAL,
        ability_activation_ms: float | None = None,
        initial_world: dict[str, Any] | None = None,
        client_trace: dict[str, Any] | None = None,
        client_world: dict[str, Any] | None = None,
    ) -> SimulationShotResponse: ...


class SimulationClient:
    """Validated asynchronous client with one reusable connection pool."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )

    async def simulate_shot(
        self,
        *,
        sequence: int,
        source: dict[str, Any],
        angle: float,
        power: float,
        shot_type: MatchShotType = MatchShotType.NORMAL,
        ability_activation_ms: float | None = None,
        initial_world: dict[str, Any] | None = None,
        client_trace: dict[str, Any] | None = None,
        client_world: dict[str, Any] | None = None,
    ) -> SimulationShotResponse:
        payload = {
            "sequence": sequence,
            "source": source,
            "initial_world": initial_world,
            "client_trace": client_trace,
            "client_world": client_world,
            "shot": {
                "angle": angle,
                "power": power,
                "type": shot_type.value,
                "ability_activation_ms": ability_activation_ms,
            },
        }
        try:
            response = await self._client.post(
                "/simulate/shot",
                json=payload,
            )
        except httpx.TransportError as error:
            raise SimulationUnavailableError(
                "Сервис симуляции временно недоступен"
            ) from error

        if response.status_code >= 500:
            raise SimulationUnavailableError(
                "Сервис симуляции временно недоступен"
            )
        if response.is_error:
            raise SimulationRejectedError(
                "Сервис симуляции отклонил удар"
            )

        try:
            return SimulationShotResponse.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise SimulationResponseError(
                "Сервис симуляции вернул некорректный результат"
            ) from error

    async def close(self) -> None:
        await self._client.aclose()


simulation_client = SimulationClient(
    settings.simulation_service_url,
    settings.simulation_timeout_seconds,
)
