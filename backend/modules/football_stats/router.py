import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status

from backend.database import DBSession
from backend.modules.auth import schemas as auth_schemas
from backend.modules.auth import service as auth_service

from backend.modules.football_stats import api_client as football_stats_api_client
from backend.modules.football_stats import repository as football_stats_repo
from backend.modules.football_stats import schemas as football_stats_schemas
from backend.modules.football_stats import service as football_stats_service

FIXTURE_STATISTICS_REQUEST_DELAY_SECONDS = 7.0

CurrentUser = Annotated[
    auth_schemas.User,
    Depends(auth_service.get_current_active_user),
]

router = APIRouter(
    prefix="/api/footballstatistics",
    tags=["Apifootball"],
)


@router.post(
    "/create_period",
    response_model=football_stats_schemas.FootballStatisticsPeriodResponse,
)
async def create_period(
    db: DBSession,
    period_data: football_stats_schemas.FootballStatisticsPeriodCreateRequest,
    current_user: CurrentUser,
) -> football_stats_schemas.FootballStatisticsPeriodResponse:
    try:
        period = (
            await football_stats_repo.get_or_create_football_statistics_period(
                db,
                season=period_data.season,
                start_date=period_data.start_date,
                end_date=period_data.end_date,
            )
        )
    except football_stats_repo.InvalidFootballStatisticsPeriodError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except football_stats_repo.FootballStatisticsRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось создать период футбольной статистики",
        ) from error

    return football_stats_schemas.FootballStatisticsPeriodResponse.model_validate(
        period
    )


@router.post(
    "/periods/{period_id}/fixtures",
    response_model=football_stats_schemas.CreateFixturesResponse,
)
async def create_fixtures(
    db: DBSession,
    period_id: Annotated[int, Path(gt=0)],
    fixture_request: football_stats_schemas.CreateFixturesRequest,
    current_user: CurrentUser,
) -> football_stats_schemas.CreateFixturesResponse:
    try:
        period = (
            await football_stats_repo.get_loading_football_statistics_period(
                db,
                period_id=period_id,
            )
        )
        statistics_service = football_stats_service.FootballStatisticsService(
            client=football_stats_api_client.api_football_client
        )
        fixtures = await statistics_service.get_fixture_ids(
            league_id=fixture_request.league_id,
            season=period.season,
            date_from=period.start_date,
            date_to=period.end_date,
        )

        print(f"Полученные матчи: {len(fixtures)}")

        fixture_imports = await football_stats_repo.create_fixture_imports(
            db,
            period_id=period.id,
            fixtures=fixtures,
        )
    except football_stats_repo.InvalidFootballStatisticsPeriodError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except football_stats_repo.InvalidFixtureImportsError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except football_stats_api_client.ApiFootballRateLimitError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
        ) from error
    except football_stats_api_client.ApiFootballError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except football_stats_repo.FootballStatisticsRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось сохранить матчи периода",
        ) from error

    print(
        f"league id: {fixture_request.league_id}, fixture_imports: {len(fixture_imports)}"
    )

    return football_stats_schemas.CreateFixturesResponse(
        period_id=period.id,
        league_id=fixture_request.league_id,
        fixtures_count=len(fixture_imports),
    )


@router.post(
    "/periods/{period_id}/fixtures/statistics",
    response_model=football_stats_schemas.CreateFixtureStatisticsResponse,
)
async def create_fixture_statistics(
    db: DBSession,
    period_id: Annotated[int, Path(gt=0)],
    statistics_request: football_stats_schemas.CreateFixtureStatisticsRequest,
    current_user: CurrentUser,
) -> football_stats_schemas.CreateFixtureStatisticsResponse:
    try:
        period = (
            await football_stats_repo.get_loading_football_statistics_period(
                db,
                period_id=period_id,
            )
        )
        pending_fixtures = (
            await football_stats_repo.get_pending_fixture_imports(
                db,
                period_id=period.id,
                league_id=statistics_request.league_id,
                fixtures_limit=statistics_request.fixtures_limit,
            )
        )
        statistics_service = football_stats_service.FootballStatisticsService(
            client=football_stats_api_client.api_football_client
        )

        completed_fixtures_count = 0
        statistics_count = 0
        for fixture_index, fixture_import in enumerate(pending_fixtures):
            if fixture_index > 0:
                await asyncio.sleep(
                    FIXTURE_STATISTICS_REQUEST_DELAY_SECONDS
                )

            fixture = football_stats_service.FixtureReference(
                fixture_id=fixture_import.api_fixture_id,
                league_id=fixture_import.api_league_id,
                fixture_date=fixture_import.fixture_date,
            )

            try:
                players_statistics = (
                    await statistics_service.get_fixture_statistics(fixture)
                )
                if not any(
                    item.minutes is not None for item in players_statistics
                ):
                    raise football_stats_api_client.ApiFootballResponseError(
                        "API-Football не вернул игровую статистику матча"
                    )
            except (
                football_stats_api_client.ApiFootballUnavailableError,
                football_stats_api_client.ApiFootballResponseError,
            ):
                await asyncio.sleep(
                    FIXTURE_STATISTICS_REQUEST_DELAY_SECONDS
                )
                players_statistics = (
                    await statistics_service.get_fixture_statistics(fixture)
                )
                if not any(
                    item.minutes is not None for item in players_statistics
                ):
                    raise football_stats_api_client.ApiFootballResponseError(
                        "API-Football не вернул игровую статистику матча"
                    )

            saved_statistics = (
                await football_stats_repo.create_footballer_fixture_statistics(
                    db,
                    period_id=period.id,
                    players_statistics=players_statistics,
                )
            )
            if not saved_statistics:
                raise football_stats_repo.InvalidFixtureStatisticsError(
                    "В матче нет футболистов с игровым временем"
                )
            completed_fixtures_count += 1
            statistics_count += len(saved_statistics)
    except football_stats_repo.InvalidFootballStatisticsPeriodError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except (
        football_stats_repo.InvalidFixtureImportsError,
        football_stats_repo.InvalidFixtureStatisticsError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except football_stats_api_client.ApiFootballRateLimitError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(error),
        ) from error
    except football_stats_api_client.ApiFootballError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except football_stats_repo.FootballStatisticsRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось сохранить статистику матчей",
        ) from error

    return football_stats_schemas.CreateFixtureStatisticsResponse(
        period_id=period.id,
        league_id=statistics_request.league_id,
        completed_fixtures_count=completed_fixtures_count,
        statistics_count=statistics_count,
    )


@router.post(
    "/periods/{period_id}/activate",
    response_model=football_stats_schemas.FootballStatisticsPeriodResponse,
)
async def activate_period(
    db: DBSession,
    period_id: Annotated[int, Path(gt=0)],
    current_user: CurrentUser,
) -> football_stats_schemas.FootballStatisticsPeriodResponse:
    try:
        period = await football_stats_repo.activate_football_statistics_period(
            db,
            period_id=period_id,
        )
    except football_stats_repo.InvalidFootballStatisticsPeriodError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except football_stats_repo.FootballStatisticsRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось активировать период футбольной статистики",
        ) from error

    return football_stats_schemas.FootballStatisticsPeriodResponse.model_validate(
        period
    )
