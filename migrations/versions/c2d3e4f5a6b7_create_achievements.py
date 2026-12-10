"""create achievements and seed initial catalog

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-12-09

"""

from datetime import UTC, datetime
from typing import Any, Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


FILTERS_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _build_group(
    *,
    group_code: str,
    category: str,
    title: str,
    description: str,
    metric: str,
    scope: str,
    targets: tuple[int, ...],
    difficulties: tuple[str, ...],
    sort_base: int,
    condition_filters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if len(targets) != len(difficulties):
        raise ValueError("Every achievement target needs a difficulty")

    definitions = []
    for tier, (target, difficulty) in enumerate(
        zip(targets, difficulties, strict=True),
        start=1,
    ):
        code = f"{group_code}_{target}"
        definitions.append(
            {
                "code": code,
                "title": title.format(target=target),
                "description": description.format(target=target),
                "metric": metric,
                "scope": scope,
                "target": target,
                "condition_filters": dict(condition_filters or {}),
                "locked_image": (
                    f"/static/achievements/locked/{code}.webp"
                ),
                "unlocked_image": (
                    f"/static/achievements/unlocked/{code}.webp"
                ),
                "category": category,
                "difficulty": difficulty,
                "group_code": group_code,
                "tier": tier,
                "sort_order": sort_base + tier,
                "is_active": True,
            }
        )

    return definitions


C = "certificate"
M = "medal"
U = "cup"


INITIAL_ACHIEVEMENTS = (
    *_build_group(
        group_code="post_hits_single_match",
        category="post_hits",
        title="Перекладина за матч — {target}",
        description=(
            "Попади в перекладину {target} раз за один завершённый матч."
        ),
        metric="post_hits",
        scope="single_match",
        targets=(1, 5, 7),
        difficulties=(C, M, U),
        sort_base=100,
    ),
    *_build_group(
        group_code="post_hits_lifetime",
        category="post_hits",
        title="Попадания в перекладину — {target}",
        description="Попади в перекладину суммарно {target} раз.",
        metric="post_hits",
        scope="lifetime",
        targets=(10, 15, 25, 35, 40, 50),
        difficulties=(C, C, M, M, U, U),
        sort_base=200,
    ),
    *_build_group(
        group_code="teams_destroyed_lifetime",
        category="destruction",
        title="Уничтоженные команды — {target}",
        description=(
            "Полностью уничтожь команду соперника суммарно {target} раз."
        ),
        metric="teams_destroyed",
        scope="lifetime",
        targets=(1, 3, 6, 10, 15, 20, 30, 50),
        difficulties=(C, C, C, M, M, M, U, U),
        sort_base=300,
    ),
    *_build_group(
        group_code="goals_single_match",
        category="goals",
        title="Голы за матч — {target}",
        description="Забей {target} голов за один завершённый матч.",
        metric="goals_scored",
        scope="single_match",
        targets=(1, 2, 3, 4, 5, 6, 7, 8),
        difficulties=(C, C, C, M, M, M, U, U),
        sort_base=400,
    ),
    *_build_group(
        group_code="bomb_goals_single_match",
        category="special_goals",
        title="Голы взрывным мячом — {target}",
        description=(
            "Забей взрывным мячом {target} голов за один завершённый матч."
        ),
        metric="goals_scored",
        scope="single_match",
        targets=(1, 2),
        difficulties=(M, U),
        sort_base=500,
        condition_filters={"shot_type": "bomb"},
    ),
    *_build_group(
        group_code="boost_goals_single_match",
        category="special_goals",
        title="Голы усиленным мячом — {target}",
        description=(
            "Забей усиленным мячом {target} голов за один завершённый матч."
        ),
        metric="goals_scored",
        scope="single_match",
        targets=(1, 2),
        difficulties=(M, U),
        sort_base=600,
        condition_filters={"shot_type": "boost"},
    ),
    *_build_group(
        group_code="footballers_defeated_lifetime",
        category="destruction",
        title="Уничтоженные футболисты — {target}",
        description=(
            "Уничтожь суммарно {target} футболистов соперников, включая "
            "вратарей."
        ),
        metric="footballers_defeated",
        scope="lifetime",
        targets=(20, 50, 90, 130, 150, 200, 250, 350, 400, 600, 700, 1000),
        difficulties=(C, C, C, C, M, M, M, M, U, U, U, U),
        sort_base=700,
    ),
    *_build_group(
        group_code="scoring_streak",
        category="streaks",
        title="Забивная серия — {target}",
        description=(
            "Забивай хотя бы один гол в {target} завершённых матчах подряд."
        ),
        metric="matches_with_goal",
        scope="streak",
        targets=(2, 4, 7, 10, 15, 20),
        difficulties=(C, C, M, M, U, U),
        sort_base=800,
    ),
    *_build_group(
        group_code="clean_sheets_lifetime",
        category="defense",
        title="Сухие матчи — {target}",
        description=(
            "Не пропусти ни одного гола суммарно в {target} завершённых "
            "матчах."
        ),
        metric="clean_sheets",
        scope="lifetime",
        targets=(1, 3, 5, 9, 13, 15, 20, 30, 40, 50),
        difficulties=(C, C, C, M, M, M, U, U, U, U),
        sort_base=900,
    ),
)


def upgrade() -> None:
    op.create_table(
        "achievements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "metric",
            sa.Enum(
                "post_hits",
                "goals_scored",
                "footballers_defeated",
                "teams_destroyed",
                "matches_with_goal",
                "clean_sheets",
                name="achievement_metric",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "scope",
            sa.Enum(
                "single_match",
                "lifetime",
                "streak",
                name="achievement_scope",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("target", sa.Integer(), nullable=False),
        sa.Column("condition_filters", FILTERS_TYPE, nullable=False),
        sa.Column("locked_image", sa.String(length=500), nullable=False),
        sa.Column("unlocked_image", sa.String(length=500), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column(
            "difficulty",
            sa.Enum(
                "certificate",
                "medal",
                "cup",
                name="achievement_difficulty",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("group_code", sa.String(length=100), nullable=True),
        sa.Column("tier", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "target > 0",
            name="ck_achievements_target_positive",
        ),
        sa.CheckConstraint(
            "tier IS NULL OR tier > 0",
            name="ck_achievements_tier_positive",
        ),
        sa.CheckConstraint(
            "sort_order >= 0",
            name="ck_achievements_sort_order_nonnegative",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_achievements_code"),
    )
    op.create_table(
        "user_achievements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("achievement_id", sa.Integer(), nullable=False),
        sa.Column("awarded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["achievement_id"],
            ["achievements.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "achievement_id",
            name="uq_user_achievements_user_id_achievement_id",
        ),
    )

    now = datetime.now(UTC)
    achievements_table = sa.table(
        "achievements",
        sa.column("code", sa.String(length=100)),
        sa.column("title", sa.String(length=150)),
        sa.column("description", sa.Text()),
        sa.column("metric", sa.String(length=50)),
        sa.column("scope", sa.String(length=50)),
        sa.column("target", sa.Integer()),
        sa.column("condition_filters", FILTERS_TYPE),
        sa.column("locked_image", sa.String(length=500)),
        sa.column("unlocked_image", sa.String(length=500)),
        sa.column("category", sa.String(length=50)),
        sa.column("difficulty", sa.String(length=50)),
        sa.column("group_code", sa.String(length=100)),
        sa.column("tier", sa.Integer()),
        sa.column("sort_order", sa.Integer()),
        sa.column("is_active", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    rows = [
        {
            **definition,
            "created_at": now,
            "updated_at": now,
        }
        for definition in INITIAL_ACHIEVEMENTS
    ]
    op.bulk_insert(achievements_table, rows)


def downgrade() -> None:
    op.drop_table("user_achievements")
    op.drop_table("achievements")
