import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.modules.football_stats import api_client


@dataclass(slots=True)
class FixturePlayerStatisticsData:
    api_fixture_id: int
    api_league_id: int
    api_team_id: int
    api_player_id: int
    player_name: str
    player_photo: str | None
    fixture_date: datetime

    minutes: int | None
    shirt_number: int | None
    position: str | None
    rating: Decimal | None
    captain: bool | None
    substitute: bool | None
    offsides: int | None

    shots_total: int | None
    shots_on_target: int | None

    goals: int | None
    goals_conceded: int | None
    assists: int | None
    saves: int | None

    passes_total: int | None
    key_passes: int | None
    passes_accurate: int | None

    tackles: int | None
    blocks: int | None
    interceptions: int | None

    duels: int | None
    duels_won: int | None

    dribbles_attempted: int | None
    dribbles_successful: int | None
    dribbled_past: int | None

    fouls_drawn: int | None
    fouls_committed: int | None

    yellow_cards: int | None
    red_cards: int | None

    penalties_won: int | None
    penalties_committed: int | None
    penalties_scored: int | None
    penalties_missed: int | None
    penalties_saved: int | None


@dataclass(frozen=True, slots=True)
class FixtureReference:
    fixture_id: int
    league_id: int
    fixture_date: datetime


class FootballStatisticsService:
    def __init__(self, client: api_client.ApiFootballClient) -> None:
        self._client = client

    async def get_fixture_ids(
        self,
        *,
        league_id: int,
        season: int,
        date_from: date,
        date_to: date,
    ) -> list[FixtureReference]:
        if isinstance(league_id, bool) or not isinstance(league_id, int):
            raise ValueError("ID лиги должен быть целым числом")
        if league_id <= 0:
            raise ValueError("ID лиги должен быть больше нуля")
        if isinstance(season, bool) or not isinstance(season, int):
            raise ValueError("Сезон должен быть целым числом")
        if not 2000 <= season <= 2100:
            raise ValueError("Сезон должен быть в диапазоне от 2000 до 2100")
        if type(date_from) is not date or type(date_to) is not date:
            raise ValueError("Начало и конец периода должны быть датами")
        if date_from > date_to:
            raise ValueError("Начальная дата не может быть позже конечной")

        payload = await self._client.get(
            "fixtures",
            params={
                "league": league_id,
                "season": season,
                "from": date_from.isoformat(),
                "to": date_to.isoformat(),
            },
        )

        fixtures = payload["response"]
        if not isinstance(fixtures, list):
            raise api_client.ApiFootballResponseError(
                "Поле response со списком матчей имеет неверный формат"
            )

        fixture_references: list[FixtureReference] = []
        seen_fixture_ids: set[int] = set()
        for fixture_index, fixture_data in enumerate(fixtures):
            fixture_context = f"response[{fixture_index}]"
            fixture_item = self._require_mapping(
                fixture_data,
                fixture_context,
            )
            fixture = self._require_mapping(
                fixture_item.get("fixture"),
                f"{fixture_context}.fixture",
            )
            api_fixture_id = self._require_positive_int(
                fixture.get("id"),
                f"{fixture_context}.fixture.id",
            )
            if api_fixture_id in seen_fixture_ids:
                raise api_client.ApiFootballResponseError(
                    f"API-Football повторно вернул матч {api_fixture_id}"
                )

            league = self._require_mapping(
                fixture_item.get("league"),
                f"{fixture_context}.league",
            )
            response_league_id = self._require_positive_int(
                league.get("id"),
                f"{fixture_context}.league.id",
            )
            if response_league_id != league_id:
                raise api_client.ApiFootballResponseError(
                    "API-Football вернул матч из другой лиги: "
                    f"ожидалась {league_id}, получена {response_league_id}"
                )

            fixture_date = self._parse_fixture_datetime(
                fixture.get("date"),
                f"{fixture_context}.fixture.date",
            )
            if not date_from <= fixture_date.date() <= date_to:
                raise api_client.ApiFootballResponseError(
                    f"Матч {api_fixture_id} находится вне запрошенного периода"
                )

            seen_fixture_ids.add(api_fixture_id)
            fixture_references.append(
                FixtureReference(
                    fixture_id=api_fixture_id,
                    league_id=response_league_id,
                    fixture_date=fixture_date,
                )
            )

        return fixture_references

    async def get_fixture_statistics(
        self,
        fixture_reference: FixtureReference,
    ) -> list[FixturePlayerStatisticsData]:
        if not isinstance(fixture_reference, FixtureReference):
            raise ValueError("Ожидался объект FixtureReference")
        if (
            isinstance(fixture_reference.fixture_id, bool)
            or not isinstance(fixture_reference.fixture_id, int)
            or fixture_reference.fixture_id <= 0
        ):
            raise ValueError("ID матча должен быть положительным целым числом")
        if (
            isinstance(fixture_reference.league_id, bool)
            or not isinstance(fixture_reference.league_id, int)
            or fixture_reference.league_id <= 0
        ):
            raise ValueError("ID лиги должен быть положительным целым числом")
        if (
            not isinstance(fixture_reference.fixture_date, datetime)
            or fixture_reference.fixture_date.utcoffset() is None
        ):
            raise ValueError(
                "Дата матча должна содержать время и часовой пояс"
            )

        payload = await self._client.get(
            "fixtures/players",
            params={"fixture": fixture_reference.fixture_id},
        )

        fixture_response = payload["response"]
        if not isinstance(fixture_response, list):
            raise api_client.ApiFootballResponseError(
                "Поле response со списком статистики имеет неверный формат"
            )

        result: list[FixturePlayerStatisticsData] = []
        for team_index, team_data in enumerate(fixture_response):
            team = self._require_mapping(
                team_data,
                f"response[{team_index}]",
            )
            team_info = self._require_mapping(
                team.get("team"),
                f"response[{team_index}].team",
            )
            team_id = self._require_positive_int(
                team_info.get("id"),
                f"response[{team_index}].team.id",
            )

            fixture_players = team.get("players")
            if not isinstance(fixture_players, list):
                raise api_client.ApiFootballResponseError(
                    f"response[{team_index}].players должен быть списком"
                )

            for player_index, player_data in enumerate(fixture_players):
                player_context = (
                    f"response[{team_index}].players[{player_index}]"
                )
                fixture_player = self._require_mapping(
                    player_data,
                    player_context,
                )
                player = self._require_mapping(
                    fixture_player.get("player"),
                    f"{player_context}.player",
                )
                player_id = self._require_positive_int(
                    player.get("id"),
                    f"{player_context}.player.id",
                )
                player_name = self._require_nonempty_string(
                    player.get("name"),
                    f"{player_context}.player.name",
                )
                player_photo = self._optional_string(
                    player.get("photo"),
                    f"{player_context}.player.photo",
                )

                statistics_items = fixture_player.get("statistics")
                if not isinstance(statistics_items, list):
                    raise api_client.ApiFootballResponseError(
                        f"{player_context}.statistics должен быть списком"
                    )

                for statistics_index, statistics_data in enumerate(
                    statistics_items
                ):
                    statistics_context = (
                        f"{player_context}.statistics[{statistics_index}]"
                    )
                    statistics = self._require_mapping(
                        statistics_data,
                        statistics_context,
                    )
                    games = self._optional_section(
                        statistics,
                        "games",
                        statistics_context,
                    )
                    shots = self._optional_section(
                        statistics,
                        "shots",
                        statistics_context,
                    )
                    goals = self._optional_section(
                        statistics,
                        "goals",
                        statistics_context,
                    )
                    passes = self._optional_section(
                        statistics,
                        "passes",
                        statistics_context,
                    )
                    tackles = self._optional_section(
                        statistics,
                        "tackles",
                        statistics_context,
                    )
                    duels = self._optional_section(
                        statistics,
                        "duels",
                        statistics_context,
                    )
                    dribbles = self._optional_section(
                        statistics,
                        "dribbles",
                        statistics_context,
                    )
                    fouls = self._optional_section(
                        statistics,
                        "fouls",
                        statistics_context,
                    )
                    cards = self._optional_section(
                        statistics,
                        "cards",
                        statistics_context,
                    )
                    penalty = self._optional_section(
                        statistics,
                        "penalty",
                        statistics_context,
                    )

                    position = games.get("position")
                    if position is not None and not isinstance(position, str):
                        raise api_client.ApiFootballResponseError(
                            f"{statistics_context}.games.position "
                            "должен быть строкой или null"
                        )

                    result.append(
                        FixturePlayerStatisticsData(
                            api_fixture_id=fixture_reference.fixture_id,
                            api_league_id=fixture_reference.league_id,
                            api_team_id=team_id,
                            api_player_id=player_id,
                            player_name=player_name,
                            player_photo=player_photo,
                            fixture_date=fixture_reference.fixture_date,
                            minutes=self._optional_nonnegative_int(
                                games.get("minutes"),
                                f"{statistics_context}.games.minutes",
                            ),
                            shirt_number=self._optional_shirt_number(
                                games.get("number"),
                                f"{statistics_context}.games.number",
                            ),
                            position=position,
                            rating=self._optional_rating(
                                games.get("rating"),
                                f"{statistics_context}.games.rating",
                            ),
                            captain=self._optional_bool(
                                games.get("captain"),
                                f"{statistics_context}.games.captain",
                            ),
                            substitute=self._optional_bool(
                                games.get("substitute"),
                                f"{statistics_context}.games.substitute",
                            ),
                            offsides=self._optional_nonnegative_int(
                                statistics.get("offsides"),
                                f"{statistics_context}.offsides",
                            ),
                            shots_total=self._optional_nonnegative_int(
                                shots.get("total"),
                                f"{statistics_context}.shots.total",
                            ),
                            shots_on_target=self._optional_nonnegative_int(
                                shots.get("on"),
                                f"{statistics_context}.shots.on",
                            ),
                            goals=self._optional_nonnegative_int(
                                goals.get("total"),
                                f"{statistics_context}.goals.total",
                            ),
                            goals_conceded=self._optional_nonnegative_int(
                                goals.get("conceded"),
                                f"{statistics_context}.goals.conceded",
                            ),
                            assists=self._optional_nonnegative_int(
                                goals.get("assists"),
                                f"{statistics_context}.goals.assists",
                            ),
                            saves=self._optional_nonnegative_int(
                                goals.get("saves"),
                                f"{statistics_context}.goals.saves",
                            ),
                            passes_total=self._optional_nonnegative_int(
                                passes.get("total"),
                                f"{statistics_context}.passes.total",
                            ),
                            key_passes=self._optional_nonnegative_int(
                                passes.get("key"),
                                f"{statistics_context}.passes.key",
                            ),
                            passes_accurate=self._optional_nonnegative_int(
                                passes.get("accuracy"),
                                f"{statistics_context}.passes.accuracy",
                            ),
                            tackles=self._optional_nonnegative_int(
                                tackles.get("total"),
                                f"{statistics_context}.tackles.total",
                            ),
                            blocks=self._optional_nonnegative_int(
                                tackles.get("blocks"),
                                f"{statistics_context}.tackles.blocks",
                            ),
                            interceptions=self._optional_nonnegative_int(
                                tackles.get("interceptions"),
                                f"{statistics_context}.tackles.interceptions",
                            ),
                            duels=self._optional_nonnegative_int(
                                duels.get("total"),
                                f"{statistics_context}.duels.total",
                            ),
                            duels_won=self._optional_nonnegative_int(
                                duels.get("won"),
                                f"{statistics_context}.duels.won",
                            ),
                            dribbles_attempted=(
                                self._optional_nonnegative_int(
                                    dribbles.get("attempts"),
                                    f"{statistics_context}.dribbles.attempts",
                                )
                            ),
                            dribbles_successful=(
                                self._optional_nonnegative_int(
                                    dribbles.get("success"),
                                    f"{statistics_context}.dribbles.success",
                                )
                            ),
                            dribbled_past=self._optional_nonnegative_int(
                                dribbles.get("past"),
                                f"{statistics_context}.dribbles.past",
                            ),
                            fouls_drawn=self._optional_nonnegative_int(
                                fouls.get("drawn"),
                                f"{statistics_context}.fouls.drawn",
                            ),
                            fouls_committed=self._optional_nonnegative_int(
                                fouls.get("committed"),
                                f"{statistics_context}.fouls.committed",
                            ),
                            yellow_cards=self._optional_nonnegative_int(
                                cards.get("yellow"),
                                f"{statistics_context}.cards.yellow",
                            ),
                            red_cards=self._optional_nonnegative_int(
                                cards.get("red"),
                                f"{statistics_context}.cards.red",
                            ),
                            penalties_won=self._optional_nonnegative_int(
                                penalty.get("won"),
                                f"{statistics_context}.penalty.won",
                            ),
                            penalties_committed=(
                                self._optional_nonnegative_int(
                                    penalty.get(
                                        "commited",
                                        penalty.get("committed"),
                                    ),
                                    f"{statistics_context}.penalty.commited",
                                )
                            ),
                            penalties_scored=self._optional_nonnegative_int(
                                penalty.get("scored"),
                                f"{statistics_context}.penalty.scored",
                            ),
                            penalties_missed=self._optional_nonnegative_int(
                                penalty.get("missed"),
                                f"{statistics_context}.penalty.missed",
                            ),
                            penalties_saved=self._optional_nonnegative_int(
                                penalty.get("saved"),
                                f"{statistics_context}.penalty.saved",
                            ),
                        )
                    )

        return result

    @staticmethod
    def _require_mapping(value: Any, context: str) -> Mapping[str, Any]:
        if not isinstance(value, Mapping):
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть объектом"
            )
        return value

    @staticmethod
    def _require_positive_int(value: Any, context: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть положительным целым числом"
            )
        return value

    @staticmethod
    def _require_nonempty_string(value: Any, context: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть непустой строкой"
            )
        return value.strip()

    @staticmethod
    def _optional_string(value: Any, context: str) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть строкой или null"
            )
        normalized_value = value.strip()
        return normalized_value or None

    @staticmethod
    def _parse_fixture_datetime(value: Any, context: str) -> datetime:
        if not isinstance(value, str):
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть строкой с датой и временем"
            )

        try:
            fixture_date = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00")
            )
        except ValueError as error:
            raise api_client.ApiFootballResponseError(
                f"{context} содержит некорректную дату"
            ) from error

        if fixture_date.tzinfo is None:
            raise api_client.ApiFootballResponseError(
                f"{context} не содержит часовой пояс"
            )
        return fixture_date

    @classmethod
    def _optional_section(
        cls,
        statistics: Mapping[str, Any],
        section_name: str,
        context: str,
    ) -> Mapping[str, Any]:
        section = statistics.get(section_name)
        if section is None:
            return {}
        return cls._require_mapping(section, f"{context}.{section_name}")

    @staticmethod
    def _optional_nonnegative_int(value: Any, context: str) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool):
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть целым числом или null"
            )

        parsed_value: int
        if isinstance(value, int):
            parsed_value = value
        elif isinstance(value, float) and value.is_integer():
            parsed_value = int(value)
        elif isinstance(value, str):
            normalized_value = value.strip()
            try:
                parsed_value = int(normalized_value)
            except ValueError as error:
                raise api_client.ApiFootballResponseError(
                    f"{context} должен быть целым числом или null"
                ) from error
        else:
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть целым числом или null"
            )

        if parsed_value < 0:
            raise api_client.ApiFootballResponseError(
                f"{context} не может быть отрицательным"
            )
        return parsed_value

    @classmethod
    def _optional_shirt_number(cls, value: Any, context: str) -> int | None:
        shirt_number = cls._optional_nonnegative_int(value, context)
        if shirt_number is not None and shirt_number > 99:
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть в диапазоне от 0 до 99"
            )
        return shirt_number

    @staticmethod
    def _optional_bool(value: Any, context: str) -> bool | None:
        if value is None or isinstance(value, bool):
            return value
        raise api_client.ApiFootballResponseError(
            f"{context} должен быть логическим значением или null"
        )

    @staticmethod
    def _optional_rating(value: Any, context: str) -> Decimal | None:
        if value is None:
            return None
        if isinstance(value, bool):
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть числом или null"
            )

        try:
            rating = Decimal(str(value).strip())
        except (InvalidOperation, ValueError) as error:
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть числом или null"
            ) from error

        if not rating.is_finite() or not Decimal("0") <= rating <= Decimal("10"):
            raise api_client.ApiFootballResponseError(
                f"{context} должен быть в диапазоне от 0 до 10"
            )
        return rating



async def main() -> None:
    service = FootballStatisticsService(api_client.api_football_client)
    try:
        fixtures = await service.get_fixture_ids(
            league_id=39,
            season=2024,
            date_from=date(2024, 12, 1),
            date_to=date(2024, 12, 15),
        )
        if not fixtures:
            print("Матчи не найдены")
            return

        print(fixtures)
    finally:
        await api_client.api_football_client.close()


if __name__ == "__main__":
    asyncio.run(main())
