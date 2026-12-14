from dataclasses import replace

from .player_models import PLAYER_PROFILES
from .bot_models import BOT_PROFILES


STRESS_PLAYER_PROFILES = (
    replace(
        PLAYER_PROFILES[1],
        model_id="P11",
        name="釣り専門プレイヤー",
        active_hours=(1, 10),
        action_weights=(5, 5, 85, 5),
    ),
    replace(
        PLAYER_PROFILES[1],
        model_id="P12",
        name="フリマ専門プレイヤー",
        active_hours=(0.5, 6),
        action_weights=(5, 5, 5, 85),
    ),
    replace(
        PLAYER_PROFILES[3],
        model_id="P13",
        name="超長時間プレイヤー",
        active_hours=(12, 20),
    ),
)

STRESS_BOT_PROFILES = (
    replace(
        BOT_PROFILES[0],
        model_id="B09",
        name="デバッグ状態のBOT",
        cooldown_modes=("debug",),
    ),
)
