import asyncio

import httpx
import pytest

from backend.modules.football_stats import api_client


def test_api_football_client_returns_complete_payload() -> None:
    async def run() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/fixtures"
            assert request.url.params["league"] == "39"
            assert request.headers["x-apisports-key"] == "test-key"
            return httpx.Response(
                200,
                json={
                    "get": "fixtures",
                    "parameters": {"league": "39"},
                    "errors": [],
                    "results": 1,
                    "paging": {"current": 1, "total": 1},
                    "response": [{"fixture": {"id": 1208148}}],
                },
            )

        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            result = await client.get("fixtures", params={"league": 39})
        finally:
            await client.close()

        assert result["response"][0]["fixture"]["id"] == 1208148

    asyncio.run(run())


def test_api_football_client_handles_failures() -> None:
    async def run() -> None:
        responses = iter(
            [
                httpx.Response(429),
                httpx.Response(503),
                httpx.Response(200, json={"errors": {"season": "invalid"}}),
                httpx.Response(200, text="not-json"),
            ]
        )

        async def handler(_: httpx.Request) -> httpx.Response:
            return next(responses)

        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(api_client.ApiFootballRateLimitError):
                await client.get("fixtures")
            with pytest.raises(api_client.ApiFootballUnavailableError):
                await client.get("fixtures")
            with pytest.raises(api_client.ApiFootballRequestError):
                await client.get("fixtures")
            with pytest.raises(api_client.ApiFootballResponseError):
                await client.get("fixtures")
        finally:
            await client.close()

    asyncio.run(run())


def test_api_football_client_requires_api_key() -> None:
    async def run() -> None:
        client = api_client.ApiFootballClient(
            "",
            "https://api-football.test",
            1,
        )
        try:
            with pytest.raises(api_client.ApiFootballConfigurationError):
                await client.get("fixtures")
        finally:
            await client.close()

    asyncio.run(run())
