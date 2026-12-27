from dataclasses import replace

from .bot_models import BOT_PROFILES
from .stress_models import STRESS_BOT_PROFILES
from .player_models_v3 import PLAYER_PROFILES_V3


ADDITIONAL_BOT_PROFILES = (
    replace(
        BOT_PROFILES[0],
        model_id="B10",
        name="短時間稼働型",
        active_hours=(0.1, 1.5),
    ),
    replace(
        BOT_PROFILES[0],
        model_id="B11",
        name="探索自動化型",
        action_weights=(100, 0, 0, 0),
    ),
    replace(
        BOT_PROFILES[0],
        model_id="B12",
        name="闘技場自動化型",
        action_weights=(0, 100, 0, 0),
    ),
    replace(
        BOT_PROFILES[1],
        model_id="B13",
        name="フリマ自動化型",
        action_weights=(0, 0, 0, 100),
    ),
    replace(
        BOT_PROFILES[1],
        model_id="B14",
        name="低頻度自動化型",
        active_hours=(0.2, 2.0),
        reaction_delay=(10, 60),
    ),
    replace(
        BOT_PROFILES[7],
        model_id="B15",
        name="通信異常複合型",
        retry_rate=(0.15, 0.45),
        parallel_rate=(0.10, 0.35),
    ),
    replace(
        PLAYER_PROFILES_V3[13],
        model_id="B16",
        name="高速周回模倣型",
    ),
)


BOT_PROFILES_V3 = (
    BOT_PROFILES
    + STRESS_BOT_PROFILES
    + ADDITIONAL_BOT_PROFILES
)
