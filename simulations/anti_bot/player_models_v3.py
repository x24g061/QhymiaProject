from dataclasses import replace

from .player_models import PLAYER_PROFILES
from .stress_models import STRESS_PLAYER_PROFILES


ADDITIONAL_PLAYER_PROFILES = (
    replace(
        PLAYER_PROFILES[3],
        model_id="P14",
        name="超高速周回型",
        active_hours=(2, 12),
        reaction_delay=(0.1, 1.5),
        timing_jitter=(0.05, 1.0),
        cooldown_modes=("boost", "both"),
        action_weights=(80, 15, 3, 2),
    ),
    replace(
        PLAYER_PROFILES[2],
        model_id="P15",
        name="探索専門型",
        action_weights=(98, 2, 0, 0),
    ),
    replace(
        PLAYER_PROFILES[2],
        model_id="P16",
        name="闘技場専門型",
        action_weights=(2, 98, 0, 0),
    ),
    replace(
        PLAYER_PROFILES[3],
        model_id="P17",
        name="短時間集中型",
        active_hours=(0.1, 1.5),
        reaction_delay=(0.1, 2.0),
        timing_jitter=(0.1, 2.0),
    ),
    replace(
        PLAYER_PROFILES[7],
        model_id="P18",
        name="通信障害・複数タブ型",
        retry_rate=(0.15, 0.45),
        parallel_rate=(0.10, 0.35),
    ),
    replace(
        PLAYER_PROFILES[6],
        model_id="P19",
        name="長時間デバッグ型",
        active_hours=(6, 16),
    ),
    replace(
        PLAYER_PROFILES[3],
        model_id="P20",
        name="低ばらつき型",
        active_hours=(1, 8),
        reaction_delay=(0.5, 3.0),
        timing_jitter=(0.03, 0.3),
    ),
)


PLAYER_PROFILES_V3 = (
    PLAYER_PROFILES
    + STRESS_PLAYER_PROFILES
    + ADDITIONAL_PLAYER_PROFILES
)
