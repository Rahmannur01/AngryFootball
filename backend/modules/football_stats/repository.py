"""Database operations for real football statistics imports."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.logging import logger
from backend.modules.catalog.models import Footballer
from backend.modules.football_stats import service as football_statistics_service
from backend.modules.football_stats.models import (
    FootballerFixtureStatistic,
    FootballStatisticsFixtureImport,
    FootballStatisticsFixtureImportStatus,
    FootballStatisticsPeriod,
    FootballStatisticsPeriodStatus,
)


class FootballStatisticsRepositoryError(RuntimeError):
    """Base error for football statistics persistence operations."""


class InvalidFootballStatisticsPeriodError(FootballStatisticsRepositoryError):
    """Raised when an import period has invalid boundaries or season."""


class FootballStatisticsPeriodWriteError(FootballStatisticsRepositoryError):
    """Raised when an import period cannot be persisted."""


class InvalidFixtureImportsError(FootballStatisticsRepositoryError):
    """Raised when fixture import data is invalid."""


class InvalidFixtureStatisticsError(FootballStatisticsRepositoryError):
    """Raised when fixture player statistics data is invalid."""


async def get_or_create_football_statistics_period(
    db: AsyncSession,
    *,
    season: int,
    start_date: date,
    end_date: date,
) -> FootballStatisticsPeriod:
    """Return an existing loading period or create a new one."""

    if isinstance(season, bool) or not isinstance(season, int):
        raise InvalidFootballStatisticsPeriodError(
            "Сезон должен быть целым числом"
        )
    if not 2000 <= season <= 2100:
        raise InvalidFootballStatisticsPeriodError(
            "Сезон должен быть в диапазоне от 2000 до 2100"
        )
    if type(start_date) is not date or type(end_date) is not date:
        raise InvalidFootballStatisticsPeriodError(
            "Начало и конец периода должны быть датами"
        )
    if start_date > end_date:
        raise InvalidFootballStatisticsPeriodError(
            "Начальная дата периода не может быть позже конечной"
        )

    try:
        result = await db.execute(
            select(FootballStatisticsPeriod).where(
                FootballStatisticsPeriod.season == season,
                FootballStatisticsPeriod.start_date == start_date,
                FootballStatisticsPeriod.end_date == end_date,
                FootballStatisticsPeriod.status == FootballStatisticsPeriodStatus.LOADING
            )
        )

        saved_period = result.scalar_one_or_none()
        await db.commit()

        if saved_period is not None:
            return saved_period

    except SQLAlchemyError as error:
        await db.rollback()
        raise FootballStatisticsPeriodWriteError(
            "Не удалось получить период футбольной статистики"
        ) from error

    period = FootballStatisticsPeriod(
        season=season,
        start_date=start_date,
        end_date=end_date,
        status=FootballStatisticsPeriodStatus.LOADING,
    )
    db.add(period)

    try:
        await db.commit()
        await db.refresh(period)
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Football statistics period creation failed",
            extra={
                "event": "football_statistics.period_create_failed",
                "season": season,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
        )
        raise FootballStatisticsPeriodWriteError(
            "Не удалось создать период футбольной статистики"
        ) from error

    return period


async def get_loading_football_statistics_period(
    db: AsyncSession,
    *,
    period_id: int,
) -> FootballStatisticsPeriod:
    """Return a statistics period that is currently being loaded."""

    if (
        isinstance(period_id, bool)
        or not isinstance(period_id, int)
        or period_id <= 0
    ):
        raise InvalidFootballStatisticsPeriodError(
            "period_id должен быть положительным целым числом"
        )

    try:
        result = await db.execute(
            select(FootballStatisticsPeriod).where(
                FootballStatisticsPeriod.id == period_id,
                FootballStatisticsPeriod.status
                == FootballStatisticsPeriodStatus.LOADING,
            )
        )
        period = result.scalar_one_or_none()
        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        raise FootballStatisticsPeriodWriteError(
            "Не удалось получить период футбольной статистики"
        ) from error

    if period is None:
        raise InvalidFootballStatisticsPeriodError(
            "Загружаемый период футбольной статистики не найден"
        )

    return period


async def activate_football_statistics_period(
    db: AsyncSession,
    *,
    period_id: int,
) -> FootballStatisticsPeriod:
    """Activate a completed period and remove the previous active period."""

    if (
        isinstance(period_id, bool)
        or not isinstance(period_id, int)
        or period_id <= 0
    ):
        raise InvalidFootballStatisticsPeriodError(
            "period_id должен быть положительным целым числом"
        )

    try:
        result = await db.execute(
            select(FootballStatisticsPeriod).where(
                FootballStatisticsPeriod.id == period_id,
                FootballStatisticsPeriod.status
                == FootballStatisticsPeriodStatus.LOADING,
            )
        )
        period = result.scalar_one_or_none()
        if period is None:
            await db.rollback()
            raise InvalidFootballStatisticsPeriodError(
                "Загружаемый период футбольной статистики не найден"
            )

        fixtures_count = await db.scalar(
            select(func.count(FootballStatisticsFixtureImport.id)).where(
                FootballStatisticsFixtureImport.period_id == period_id
            )
        )
        if not fixtures_count:
            await db.rollback()
            raise InvalidFootballStatisticsPeriodError(
                "Нельзя активировать период без загруженных матчей"
            )

        incomplete_fixtures_count = await db.scalar(
            select(func.count(FootballStatisticsFixtureImport.id)).where(
                FootballStatisticsFixtureImport.period_id == period_id,
                FootballStatisticsFixtureImport.status
                != FootballStatisticsFixtureImportStatus.COMPLETED,
            )
        )
        if incomplete_fixtures_count:
            await db.rollback()
            raise InvalidFootballStatisticsPeriodError(
                "Не все матчи периода обработаны"
            )

        await db.execute(
            delete(FootballStatisticsPeriod).where(
                FootballStatisticsPeriod.status
                == FootballStatisticsPeriodStatus.ACTIVE,
                FootballStatisticsPeriod.id != period_id,
            )
        )
        period.status = FootballStatisticsPeriodStatus.ACTIVE
        period.activated_at = datetime.now(UTC)
        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        raise FootballStatisticsPeriodWriteError(
            "Не удалось активировать период футбольной статистики"
        ) from error

    return period


async def create_fixture_imports(
    db: AsyncSession,
    *,
    period_id: int,
    fixtures: Sequence[football_statistics_service.FixtureReference],
) -> list[FootballStatisticsFixtureImport]:
    """Create pending import checkpoints for a period's fixtures."""

    if (
        isinstance(period_id, bool)
        or not isinstance(period_id, int)
        or period_id <= 0
    ):
        raise InvalidFixtureImportsError(
            "period_id должен быть положительным целым числом"
        )
    if isinstance(fixtures, (str, bytes)) or not isinstance(fixtures, Sequence):
        raise InvalidFixtureImportsError(
            "fixtures должен быть последовательностью матчей"
        )
    if not all(
        isinstance(fixture, football_statistics_service.FixtureReference)
        for fixture in fixtures
    ):
        raise InvalidFixtureImportsError(
            "fixtures должен содержать только объекты FixtureReference"
        )
    if not fixtures:
        return []

    fixture_ids = [fixture.fixture_id for fixture in fixtures]
    if len(set(fixture_ids)) != len(fixture_ids):
        raise InvalidFixtureImportsError(
            "fixtures содержит повторяющиеся ID матчей"
        )

    try:
        result = await db.execute(
            select(FootballStatisticsFixtureImport).where(
                FootballStatisticsFixtureImport.period_id == period_id,
                FootballStatisticsFixtureImport.api_fixture_id.in_(
                    fixture_ids
                ),
            )
        )
        fixture_imports_by_id = {
            fixture_import.api_fixture_id: fixture_import
            for fixture_import in result.scalars().all()
        }

        new_fixture_imports = [
            FootballStatisticsFixtureImport(
                period_id=period_id,
                api_fixture_id=fixture.fixture_id,
                api_league_id=fixture.league_id,
                fixture_date=fixture.fixture_date,
                status=FootballStatisticsFixtureImportStatus.PENDING,
                attempts=0,
            )
            for fixture in fixtures
            if fixture.fixture_id not in fixture_imports_by_id
        ]
        if new_fixture_imports:
            db.add_all(new_fixture_imports)
            fixture_imports_by_id.update(
                {
                    fixture_import.api_fixture_id: fixture_import
                    for fixture_import in new_fixture_imports
                }
            )

        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Football statistics fixture imports creation failed",
            extra={
                "event": "football_statistics.fixture_imports_create_failed",
                "period_id": period_id,
                "fixtures_count": len(fixtures),
            },
        )
        raise FootballStatisticsPeriodWriteError(
            "Не удалось сохранить список матчей периода"
        ) from error

    return [
        fixture_imports_by_id[fixture.fixture_id]
        for fixture in fixtures
    ]


async def get_pending_fixture_imports(
    db: AsyncSession,
    *,
    period_id: int,
    league_id: int,
    fixtures_limit: int,
) -> list[FootballStatisticsFixtureImport]:
    if (
        isinstance(period_id, bool)
        or not isinstance(period_id, int)
        or period_id <= 0
    ):
        raise InvalidFixtureImportsError(
            "period_id должен быть положительным целым числом"
        )
    if (
        isinstance(league_id, bool)
        or not isinstance(league_id, int)
        or league_id <= 0
    ):
        raise InvalidFixtureImportsError(
            "league_id должен быть положительным целым числом"
        )
    if (
        isinstance(fixtures_limit, bool)
        or not isinstance(fixtures_limit, int)
        or fixtures_limit <= 0
    ):
        raise InvalidFixtureImportsError(
            "fixtures_limit должен быть положительным целым числом"
        )

    try:
        result = await db.execute(
            select(FootballStatisticsFixtureImport)
            .where(
                FootballStatisticsFixtureImport.period_id == period_id,
                FootballStatisticsFixtureImport.api_league_id == league_id,
                FootballStatisticsFixtureImport.status
                == FootballStatisticsFixtureImportStatus.PENDING,
            )
            .order_by(
                FootballStatisticsFixtureImport.fixture_date,
                FootballStatisticsFixtureImport.api_fixture_id,
            )
            .limit(fixtures_limit)
        )
        pending_fixtures = result.scalars().all()
        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        raise InvalidFixtureImportsError(
            "Не удалось получить список не обработанных матчей периода"
        ) from error

    return pending_fixtures


async def create_footballer_fixture_statistics(
    db: AsyncSession,
    *,
    period_id: int,
    players_statistics: Sequence[
        football_statistics_service.FixturePlayerStatisticsData
    ],
) -> list[FootballerFixtureStatistic]:
    """Persist all participating players and their statistics for one fixture."""

    if (
        isinstance(period_id, bool)
        or not isinstance(period_id, int)
        or period_id <= 0
    ):
        raise InvalidFixtureStatisticsError(
            "period_id должен быть положительным целым числом"
        )
    if (
        isinstance(players_statistics, (str, bytes))
        or not isinstance(players_statistics, Sequence)
    ):
        raise InvalidFixtureStatisticsError(
            "players_statistics должен быть последовательностью"
        )
    if not all(
        isinstance(
            item,
            football_statistics_service.FixturePlayerStatisticsData,
        )
        for item in players_statistics
    ):
        raise InvalidFixtureStatisticsError(
            "players_statistics содержит данные неверного типа"
        )

    participating_statistics = [
        item for item in players_statistics if item.minutes is not None
    ]
    if not participating_statistics:
        return []

    fixture_ids = {
        item.api_fixture_id for item in participating_statistics
    }
    if len(fixture_ids) != 1:
        raise InvalidFixtureStatisticsError(
            "За один вызов можно сохранить статистику только одного матча"
        )

    statistics_by_api_player_id = {
        item.api_player_id: item for item in participating_statistics
    }
    if len(statistics_by_api_player_id) != len(participating_statistics):
        raise InvalidFixtureStatisticsError(
            "Статистика содержит повторяющиеся ID футболистов"
        )

    api_player_ids = set(statistics_by_api_player_id)

    try:
        result = await db.execute(
            select(Footballer.id, Footballer.api_football_id).where(
                Footballer.api_football_id.in_(api_player_ids)
            )
        )
        footballer_ids = {
            api_football_id: footballer_id
            for footballer_id, api_football_id in result.all()
        }

        missing_footballers = [
            Footballer(
                api_football_id=api_player_id,
                name_en=item.player_name,
                name_ru=None,
                age=None,
                position=item.position,
                number=None,
                photo=item.player_photo,
                club_id=None,
            )
            for api_player_id, item in statistics_by_api_player_id.items()
            if api_player_id not in footballer_ids
        ]
        if missing_footballers:
            db.add_all(missing_footballers)
            await db.flush()
            footballer_ids.update(
                {
                    footballer.api_football_id: footballer.id
                    for footballer in missing_footballers
                }
            )

        fixture_statistics = [
            FootballerFixtureStatistic(
                period_id=period_id,
                footballer_id=footballer_ids[item.api_player_id],
                api_fixture_id=item.api_fixture_id,
                api_team_id=item.api_team_id,
                api_league_id=item.api_league_id,
                fixture_date=item.fixture_date,
                minutes=item.minutes,
                shirt_number=item.shirt_number,
                position=item.position,
                rating=item.rating,
                captain=item.captain,
                substitute=item.substitute,
                offsides=item.offsides,
                shots_total=item.shots_total,
                shots_on_target=item.shots_on_target,
                goals=item.goals,
                goals_conceded=item.goals_conceded,
                assists=item.assists,
                saves=item.saves,
                passes_total=item.passes_total,
                key_passes=item.key_passes,
                passes_accurate=item.passes_accurate,
                tackles=item.tackles,
                blocks=item.blocks,
                interceptions=item.interceptions,
                duels=item.duels,
                duels_won=item.duels_won,
                dribbles_attempted=item.dribbles_attempted,
                dribbles_successful=item.dribbles_successful,
                dribbled_past=item.dribbled_past,
                fouls_drawn=item.fouls_drawn,
                fouls_committed=item.fouls_committed,
                yellow_cards=item.yellow_cards,
                red_cards=item.red_cards,
                penalties_won=item.penalties_won,
                penalties_committed=item.penalties_committed,
                penalties_scored=item.penalties_scored,
                penalties_missed=item.penalties_missed,
                penalties_saved=item.penalties_saved,
            )
            for item in participating_statistics
        ]
        db.add_all(fixture_statistics)

        fixture_import_result = await db.execute(
            update(FootballStatisticsFixtureImport)
            .where(
                FootballStatisticsFixtureImport.period_id == period_id,
                FootballStatisticsFixtureImport.api_fixture_id
                == next(iter(fixture_ids)),
            )
            .values(
                status=FootballStatisticsFixtureImportStatus.COMPLETED,
                completed_at=datetime.now(UTC),
                error_message=None,
            )
        )
        if fixture_import_result.rowcount != 1:
            await db.rollback()
            raise InvalidFixtureStatisticsError(
                "Контрольная запись матча для этого периода не найдена"
            )

        await db.commit()
    except SQLAlchemyError as error:
        await db.rollback()
        logger.exception(
            "Footballer fixture statistics creation failed",
            extra={
                "event": "football_statistics.fixture_statistics_create_failed",
                "period_id": period_id,
                "api_fixture_id": next(iter(fixture_ids)),
                "players_count": len(participating_statistics),
            },
        )
        raise FootballStatisticsPeriodWriteError(
            "Не удалось сохранить статистику матча"
        ) from error

    return fixture_statistics
