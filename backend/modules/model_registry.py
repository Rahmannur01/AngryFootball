"""Import every ORM model so SQLAlchemy and Alembic can discover them."""

from backend.modules.achievements.models import (
    Achievement,
    AchievementDifficulty,
    AchievementMetric,
    AchievementScope,
    UserAchievement,
    UserAchievementCheckState,
)
from backend.modules.auth.models import EmailVerificationChallenge, UserDB
from backend.modules.catalog.models import Club, Footballer
from backend.modules.football_stats.models import (
    FootballerFixtureStatistic,
    FootballStatisticsFixtureImport,
    FootballStatisticsFixtureImportStatus,
    FootballStatisticsPeriod,
    FootballStatisticsPeriodStatus,
)
from backend.modules.chests.models import ChestReward, UserChest
from backend.modules.lineup.models import Bus, UserBus
from backend.modules.matches.models import (
    Match,
    MatchShot,
    MatchShotSimulationStatus,
    MatchShotStatus,
    MatchShotType,
    MatchStatus,
)
from backend.modules.team.models import UserFootballer

__all__ = (
    "Achievement",
    "AchievementDifficulty",
    "AchievementMetric",
    "AchievementScope",
    "ChestReward",
    "Bus",
    "Club",
    "Footballer",
    "FootballerFixtureStatistic",
    "FootballStatisticsFixtureImport",
    "FootballStatisticsFixtureImportStatus",
    "FootballStatisticsPeriod",
    "FootballStatisticsPeriodStatus",
    "EmailVerificationChallenge",
    "Match",
    "MatchShot",
    "MatchShotSimulationStatus",
    "MatchShotStatus",
    "MatchShotType",
    "MatchStatus",
    "UserDB",
    "UserAchievement",
    "UserAchievementCheckState",
    "UserChest",
    "UserBus",
    "UserFootballer",
)
