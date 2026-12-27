from dataclasses import dataclass
from random import Random


COOLDOWNS = {
    "normal": 40,
    "boost": 20,
    "beginner": 20,
    "both": 10,
    "debug": 0,
}

ACTIONS = ("exploration", "arena", "fishing", "market")


@dataclass(frozen=True)
class BehaviorProfile:
    model_id: str
    name: str
    active_hours: tuple[float, float]
    reaction_delay: tuple[float, float]
    timing_jitter: tuple[float, float]
    retry_rate: tuple[float, float]
    parallel_rate: tuple[float, float]
    cooldown_modes: tuple[str, ...]
    action_weights: tuple[int, ...]


@dataclass(frozen=True)
class PlayerParameters:
    active_hours: float
    reaction_delay: float
    timing_jitter: float
    retry_rate: float
    parallel_rate: float
    cooldown_mode: str
    action_weights: tuple[int, ...]

    @property
    def cooldown(self):
        return COOLDOWNS[self.cooldown_mode]


PLAYER_PROFILES = (
    # ID, 名前, 活動時間, 反応遅延, 時間のばらつき,
    # 再送率, 並行操作率, CT状態, 行動比率

    BehaviorProfile(
        "P01", "ライトユーザー",
        (0.2, 1.5), (5, 35), (2, 20),
        (0, 0.03), (0, 0.01),
        ("normal",),
        (50, 20, 20, 10),
    ),
    BehaviorProfile(
        "P02", "一般ユーザー",
        (1, 4), (1, 15), (0.5, 10),
        (0, 0.05), (0, 0.03),
        ("normal", "boost"),
        (45, 30, 15, 10),
    ),
    BehaviorProfile(
        "P03", "ヘビーユーザー",
        (4, 12), (0.3, 5), (0.2, 4),
        (0, 0.05), (0, 0.03),
        ("normal", "boost"),
        (55, 30, 10, 5),
    ),
    BehaviorProfile(
        "P04", "高頻度プレイヤー",
        (6, 18), (0.1, 2), (0.05, 1.5),
        (0, 0.08), (0, 0.05),
        ("normal", "boost"),
        (65, 25, 5, 5),
    ),
    BehaviorProfile(
        "P05", "初心者",
        (0.5, 6), (1, 20), (0.5, 10),
        (0, 0.08), (0, 0.03),
        ("beginner", "both"),
        (60, 20, 15, 5),
    ),
    BehaviorProfile(
        "P06", "高速周回プレイヤー",
        (3, 14), (0.1, 3), (0.1, 2),
        (0, 0.08), (0, 0.05),
        ("boost", "both"),
        (70, 25, 3, 2),
    ),
    BehaviorProfile(
        "P07", "デバッグ利用者",
        (0.1, 8), (0.1, 3), (0.05, 2),
        (0, 0.05), (0, 0.03),
        ("debug",),
        (50, 35, 10, 5),
    ),
    BehaviorProfile(
        "P08", "通信不安定ユーザー",
        (1, 6), (1, 15), (0.5, 15),
        (0.05, 0.35), (0.02, 0.15),
        ("normal", "boost"),
        (45, 30, 15, 10),
    ),
    BehaviorProfile(
        "P09", "複数タブ利用者",
        (1, 10), (0.3, 10), (0.2, 5),
        (0.01, 0.15), (0.05, 0.25),
        ("normal", "boost"),
        (30, 30, 20, 20),
    ),
    BehaviorProfile(
        "P10", "ながらプレイ",
        (0.5, 8), (3, 90), (2, 60),
        (0, 0.05), (0, 0.02),
        ("normal", "boost"),
        (50, 20, 20, 10),
    ),
)


def sample_parameters(profile: BehaviorProfile, rng: Random):
    return PlayerParameters(
        active_hours=rng.uniform(*profile.active_hours),
        reaction_delay=rng.uniform(*profile.reaction_delay),
        timing_jitter=rng.uniform(*profile.timing_jitter),
        retry_rate=rng.uniform(*profile.retry_rate),
        parallel_rate=rng.uniform(*profile.parallel_rate),
        cooldown_mode=rng.choice(profile.cooldown_modes),
        action_weights=profile.action_weights,
    )
