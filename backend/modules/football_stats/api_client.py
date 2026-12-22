"""Asynchronous client for API-Football."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from backend.core.config import settings


class ApiFootballError(RuntimeError):
    """Base error raised while calling API-Football."""


class ApiFootballConfigurationError(ApiFootballError):
    """Raised when API-Football credentials are not configured."""


class ApiFootballUnavailableError(ApiFootballError):
    """Raised when API-Football cannot be reached or returns a server error."""


class ApiFootballRequestError(ApiFootballError):
    """Raised when API-Football rejects a request."""


class ApiFootballRateLimitError(ApiFootballRequestError):
    """Raised when the API-Football request quota is exhausted."""


class ApiFootballResponseError(ApiFootballError):
    """Raised when API-Football returns an invalid response."""


class ApiFootballClient:
    """Reusable asynchronous API-Football client."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_seconds: float,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )

    async def get(
        self,
        endpoint: str,
        *,
        params: Mapping[str, str | int | float | bool | None] | None = None,
    ) -> dict[str, Any]:
        """Send a GET request and return the complete API-Football payload."""

        if not self._api_key:
            raise ApiFootballConfigurationError(
                "Ключ API-Football не настроен в API_FOOTBALL_KEY"
            )

        try:
            response = await self._client.get(
                f"/{endpoint.lstrip('/')}",
                params=params,
                headers={"x-apisports-key": self._api_key},
            )
        except httpx.TimeoutException as error:
            raise ApiFootballUnavailableError(
                "API-Football не ответил вовремя"
            ) from error
        except httpx.TransportError as error:
            raise ApiFootballUnavailableError(
                "API-Football временно недоступен"
            ) from error

        if response.status_code == 429:
            raise ApiFootballRateLimitError(
                "Превышен лимит запросов API-Football"
            )
        if response.status_code >= 500:
            raise ApiFootballUnavailableError(
                "API-Football временно недоступен"
            )
        if response.is_error:
            raise ApiFootballRequestError(
                f"API-Football отклонил запрос: HTTP {response.status_code}"
            )

        try:
            payload = response.json()
        except ValueError as error:
            raise ApiFootballResponseError(
                "API-Football вернул некорректный JSON"
            ) from error

        if not isinstance(payload, dict):
            raise ApiFootballResponseError(
                "API-Football вернул JSON неверного формата"
            )

        api_errors = payload.get("errors")
        if api_errors:
            raise ApiFootballRequestError(
                f"API-Football сообщил об ошибке: {api_errors}"
            )

        if "response" not in payload:
            raise ApiFootballResponseError(
                "Ответ API-Football не содержит поле response"
            )

        return payload

    async def close(self) -> None:
        """Close the underlying connection pool."""

        await self._client.aclose()


api_football_client = ApiFootballClient(
    api_key=settings.api_football_key.get_secret_value(),
    base_url=settings.api_football_base_url,
    timeout_seconds=settings.api_football_timeout_seconds,
)
