from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from backend.core.config import settings
from backend.core.logging import logger
from backend.database import DBSession
from backend.modules.achievements import repository, schemas, service
from backend.modules.auth import schemas as auth_schemas
from backend.modules.auth import service as auth_service


CurrentUser = Annotated[
    auth_schemas.User,
    Depends(auth_service.get_current_active_user),
]

router = APIRouter(
    prefix="/api/achievements",
    tags=["Achievements"],
)


def _public_asset_url(path: str) -> str:
    """Add the externally visible application prefix to local assets."""

    root_path = settings.root_path.strip()
    if not root_path or not path.startswith("/"):
        return path

    prefix = f"/{root_path.strip('/')}"
    if path == prefix or path.startswith(f"{prefix}/"):
        return path
    return f"{prefix}{path}"


@router.post(
    "/check",
    response_model=schemas.AchievementCheckResponse,
)
async def check_achievements(
    db: DBSession,
    current_user: CurrentUser,
) -> schemas.AchievementCheckResponse:
    try:
        result = await service.sync_user_achievements(
            db,
            current_user.id,
        )
    except repository.InvalidAchievementDataError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except repository.AchievementRepositoryError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Не удалось проверить игровые задания.",
        ) from error

    logger.info(
        "Achievements checked",
        extra={
            "event": "achievement.checked",
            "user_id": current_user.id,
            "achievement_count": len(result.achievements),
            "awarded_count": len(result.newly_awarded_ids),
        },
    )
    return schemas.AchievementCheckResponse(
        achievements=[
            schemas.AchievementResponse(
                id=state.achievement.id,
                code=state.achievement.code,
                title=state.achievement.title,
                description=state.achievement.description,
                scope=state.achievement.scope,
                target=state.achievement.target,
                category=state.achievement.category,
                difficulty=state.achievement.difficulty,
                group_code=state.achievement.group_code,
                tier=state.achievement.tier,
                sort_order=state.achievement.sort_order,
                unlocked=state.awarded_at is not None,
                image=(
                    _public_asset_url(
                        state.achievement.unlocked_image
                        if state.awarded_at is not None
                        else state.achievement.locked_image
                    )
                ),
                awarded_at=state.awarded_at,
            )
            for state in result.achievements
        ],
        newly_awarded_ids=sorted(result.newly_awarded_ids),
    )
