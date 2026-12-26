from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path as PathParam, Query
from fastapi.responses import FileResponse

from backend.database import DBSession
from backend.modules.admin import schemas, service
from backend.modules.auth import schemas as auth_schemas
from backend.modules.auth import service as auth_service


PROJECT_DIR = Path(__file__).resolve().parents[3]
ADMIN_FRONTEND_DIR = PROJECT_DIR / "public" / "frontend" / "admin"
USER_GET_COUNT_LIMIT = 100

router = APIRouter(tags=["Admin"])

CurrentAdmin = Annotated[
    auth_schemas.User,
    Depends(auth_service.get_current_admin_user),
]


@router.get(
    "/admin/football-statistics",
    response_class=FileResponse,
    include_in_schema=False,
)
async def football_statistics_page() -> FileResponse:
    return FileResponse(ADMIN_FRONTEND_DIR / "football-statistics.html")


@router.get(
    "/admin/users",
    response_class=FileResponse,
    include_in_schema=False,
)
async def users_page() -> FileResponse:
    return FileResponse(ADMIN_FRONTEND_DIR / "users.html")


@router.get(
    "/api/admin/users",
    response_model=list[schemas.AdminUserResponse],
)
async def get_all_users(
    db: DBSession,
    current_admin: CurrentAdmin,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[
        int,
        Query(ge=1, le=USER_GET_COUNT_LIMIT),
    ] = USER_GET_COUNT_LIMIT,
) -> list[schemas.AdminUserResponse]:
    try:
        users = await service.get_users(
            db,
            admin_id=current_admin.id,
            offset=offset,
            limit=limit,
        )
    except service.AdminServiceError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    return [schemas.AdminUserResponse.model_validate(user) for user in users]


@router.patch(
    "/api/admin/users/{user_id}",
    response_model=schemas.AdminUserResponse,
)
async def update_user(
    payload: schemas.AdminUserUpdate,
    db: DBSession,
    current_admin: CurrentAdmin,
    user_id: Annotated[int, PathParam(gt=0)],
) -> schemas.AdminUserResponse:
    try:
        user = await service.update_user(
            db,
            admin_id=current_admin.id,
            user_id=user_id,
            updates=payload.model_dump(exclude_unset=True),
        )
    except service.SelfModificationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except service.InvalidUserUpdateError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except service.UserNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except service.UserIdentityConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except service.AdminServiceError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    return schemas.AdminUserResponse.model_validate(user)
