from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from backend.database import DBSession
from backend.modules.auth import schemas as auth_schemas
from backend.modules.auth import service as auth_service
from backend.modules.matches import repository, schemas, service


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
