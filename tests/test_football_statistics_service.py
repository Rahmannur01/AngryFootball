import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal

import httpx
import pytest

from backend.modules.football_stats import api_client
from Project.backend.modules.football_stats.service import (
    FixtureReference,
    FootballStatisticsService,
)


def test_get_fixture_ids_returns_validated_references() -> None:
    async def run() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/fixtures"
            assert request.url.params["league"] == "39"
            assert request.url.params["season"] == "2024"
            assert request.url.params["from"] == "2024-12-01"
            assert request.url.params["to"] == "2024-12-15"
            return httpx.Response(
                200,
                json={
                    "errors": [],
                    "response": [
                        {
                            "fixture": {
                                "id": 1208148,
                                "date": "2024-12-01T13:30:00+00:00",
                            },
                            "league": {"id": 39},
                        }
                    ],
                },
            )

        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            result = await FootballStatisticsService(client).get_fixture_ids(
                league_id=39,
                season=2024,
                date_from=date(2024, 12, 1),
                date_to=date(2024, 12, 15),
            )
        finally:
            await client.close()

        assert len(result) == 1
        assert result[0].fixture_id == 1208148
        assert result[0].league_id == 39
        assert result[0].fixture_date == datetime(
            2024,
            12,
            1,
            13,
            30,
            tzinfo=timezone.utc,
        )

    asyncio.run(run())


@pytest.mark.parametrize(
    ("league_id", "season", "date_from", "date_to"),
    [
        (0, 2024, date(2024, 12, 1), date(2024, 12, 15)),
        (39, True, date(2024, 12, 1), date(2024, 12, 15)),
        (39, 2024, date(2024, 12, 15), date(2024, 12, 1)),
    ],
)
def test_get_fixture_ids_rejects_invalid_input(
    league_id: int,
    season: int,
    date_from: date,
    date_to: date,
) -> None:
    async def run() -> None:
        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
        )
        try:
            with pytest.raises(ValueError):
                await FootballStatisticsService(client).get_fixture_ids(
                    league_id=league_id,
                    season=season,
                    date_from=date_from,
                    date_to=date_to,
                )
        finally:
            await client.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "response",
    [
        [{"fixture": {"id": 1, "date": "bad-date"}, "league": {"id": 39}}],
        [
            {
                "fixture": {"id": 1, "date": "2024-12-01T12:00:00+00:00"},
                "league": {"id": 78},
            }
        ],
        [{"fixture": {"id": 1}, "league": {"id": 39}}],
    ],
)
def test_get_fixture_ids_rejects_invalid_api_data(response: object) -> None:
    async def run() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"errors": [], "response": response},
            )

        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(api_client.ApiFootballResponseError):
                await FootballStatisticsService(client).get_fixture_ids(
                    league_id=39,
                    season=2024,
                    date_from=date(2024, 12, 1),
                    date_to=date(2024, 12, 15),
                )
        finally:
            await client.close()

    asyncio.run(run())


def test_get_fixture_statistics_normalizes_api_response() -> None:
    async def run() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/fixtures/players"
            assert request.url.params["fixture"] == "1208148"
            return httpx.Response(
                200,
                json={
                    "errors": [],
                    "response": [
                        {
                            "team": {"id": 33},
                            "players": [
                                {
                                    "player": {
                                        "id": 290,
                                        "name": "David de Gea",
                                        "photo": "https://example.test/290.png",
                                    },
                                    "statistics": [
                                        {
                                            "games": {
                                                "minutes": 90,
                                                "number": 1,
                                                "position": "G",
                                                "rating": "7.250000",
                                                "captain": True,
                                                "substitute": False,
                                            },
                                            "offsides": 0,
                                            "shots": {"total": None, "on": 0},
                                            "goals": {
                                                "total": 0,
                                                "conceded": 1,
                                                "assists": None,
                                                "saves": 4,
                                            },
                                            "passes": {
                                                "total": 31,
                                                "key": 1,
                                                "accuracy": 27,
                                            },
                                            "tackles": {
                                                "total": 0,
                                                "blocks": 1,
                                                "interceptions": 1,
                                            },
                                            "duels": {"total": 2, "won": 2},
                                            "dribbles": {
                                                "attempts": 1,
                                                "success": None,
                                                "past": 0,
                                            },
                                            "fouls": {
                                                "drawn": 1,
                                                "committed": 0,
                                            },
                                            "cards": {"yellow": 0, "red": 0},
                                            "penalty": {
                                                "won": 0,
                                                "commited": 0,
                                                "scored": 0,
                                                "missed": 0,
                                                "saved": 1,
                                            },
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                },
            )

        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            fixture = FixtureReference(
                fixture_id=1208148,
                league_id=39,
                fixture_date=datetime(
                    2024,
                    12,
                    1,
                    13,
                    30,
                    tzinfo=timezone.utc,
                ),
            )
            result = await FootballStatisticsService(
                client
            ).get_fixture_statistics(fixture)
        finally:
            await client.close()

        assert len(result) == 1
        statistics = result[0]
        assert statistics.api_fixture_id == 1208148
        assert statistics.api_league_id == 39
        assert statistics.api_team_id == 33
        assert statistics.api_player_id == 290
        assert statistics.player_name == "David de Gea"
        assert statistics.player_photo == "https://example.test/290.png"
        assert statistics.fixture_date == datetime(
            2024,
            12,
            1,
            13,
            30,
            tzinfo=timezone.utc,
        )
        assert statistics.rating == Decimal("7.250000")
        assert statistics.shirt_number == 1
        assert statistics.captain is True
        assert statistics.substitute is False
        assert statistics.passes_accurate == 27
        assert statistics.saves == 4
        assert statistics.blocks == 1
        assert statistics.dribbles_attempted == 1
        assert statistics.fouls_drawn == 1
        assert statistics.penalties_saved == 1
        assert statistics.shots_total is None

    asyncio.run(run())


@pytest.mark.parametrize(
    ("fixture_id", "response"),
    [
        (0, []),
        (1, [{"team": {"id": 33}, "players": {}}]),
        (
            1,
            [
                {
                    "team": {"id": 33},
                    "players": [
                        {
                            "player": {
                                "id": 290,
                                "name": "Test Player",
                                "photo": None,
                            },
                            "statistics": [{"games": {"rating": "unknown"}}],
                        }
                    ],
                }
            ],
        ),
    ],
)
def test_get_fixture_statistics_rejects_invalid_data(
    fixture_id: int,
    response: object,
) -> None:
    async def run() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"errors": [], "response": response},
            )

        client = api_client.ApiFootballClient(
            "test-key",
            "https://api-football.test",
            1,
            transport=httpx.MockTransport(handler),
        )
        try:
            fixture = FixtureReference(
                fixture_id=fixture_id,
                league_id=39,
                fixture_date=datetime(
                    2024,
                    12,
                    1,
                    13,
                    30,
                    tzinfo=timezone.utc,
                ),
            )
            error_type = (
                ValueError
                if fixture_id == 0
                else api_client.ApiFootballResponseError
            )
            with pytest.raises(error_type):
                await FootballStatisticsService(
                    client
                ).get_fixture_statistics(fixture)
        finally:
            await client.close()

    asyncio.run(run())
