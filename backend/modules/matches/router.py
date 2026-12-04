from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.database import DBSession
from backend.modules.auth import schemas as auth_schemas
from backend.modules.auth import service as auth_service
from backend.modules.matches import repository, rules, schemas, service


CurrentUser = Annotated[
    auth_schemas.User,
    Depends(auth_service.get_current_active_user),
]

router = APIRouter(
    prefix="/api/matches",
    tags=["Matches"],
)


@router.post(
    "/search",
    response_model=schemas.MatchCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def search_match(
    db: DBSession,
    current_user: CurrentUser,
) -> schemas.MatchCreatedResponse:
    try:
        return await service.search_match(db, current_user.id)
    except service.LineupNotReadyError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except service.OpponentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except repository.InvalidMatchDataError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except repository.MatchRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось создать матч.",
        ) from error


@router.get(
    "/history",
    response_model=schemas.MatchHistoryResponse,
)
async def read_match_history(
    db: DBSession,
    current_user: CurrentUser,
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=rules.MAX_MATCH_HISTORY_LIMIT,
        ),
    ] = rules.DEFAULT_MATCH_HISTORY_LIMIT,
    role: Annotated[
        schemas.MatchHistoryRole,
        Query(),
    ] = schemas.MatchHistoryRole.ATTACK,
) -> schemas.MatchHistoryResponse:
    try:
        return await service.get_match_history(
            db,
            current_user.id,
            limit,
            role,
        )
    except repository.InvalidMatchDataError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except repository.MatchRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось получить историю матчей.",
        ) from error


@router.get(
    "/{match_key}",
    response_model=schemas.MatchResponse,
)
async def read_match(
    match_key: UUID,
    db: DBSession,
    current_user: CurrentUser,
) -> schemas.MatchResponse:
    try:
        return await service.get_match(db, match_key, current_user.id)
    except repository.MatchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Матч не найден.",
        ) from error
    except service.MatchExpiredError as error:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(error),
        ) from error
    except service.MatchUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except repository.InvalidMatchDataError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except repository.MatchRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось получить матч.",
        ) from error


@router.post(
    "/{match_key}/shots",
    response_model=schemas.MatchShotResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_409_CONFLICT: {
            "description": "Нарушена последовательность или удар уже занят",
        },
        status.HTTP_502_BAD_GATEWAY: {
            "description": "Симулятор вернул некорректный результат",
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "Сервис симуляции временно недоступен",
        },
    },
)
async def create_match_shot(
    match_key: UUID,
    payload: schemas.MatchShotCreateRequest,
    db: DBSession,
    current_user: CurrentUser,
) -> schemas.MatchShotResponse:
    try:
        return await service.record_match_shot(
            db,
            match_key,
            current_user.id,
            payload,
        )
    except repository.MatchNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Матч не найден.",
        ) from error
    except service.MatchExpiredError as error:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(error),
        ) from error
    except (
        service.MatchUnavailableError,
        service.MatchShotConflictError,
        service.MatchShotInProgressError,
        service.MatchShotSequenceError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except service.MatchSimulationUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
            headers={"Retry-After": "1"},
        ) from error
    except service.MatchSimulationFailedError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except repository.InvalidMatchDataError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except repository.MatchRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось сохранить статистику удара.",
        ) from error
