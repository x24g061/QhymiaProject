from dataclasses import dataclass

from .fishing_judgment_v3 import (
    MIN_FISHING_SECONDS,
    MAX_FISHING_SECONDS,
)


@dataclass(frozen=True, slots=True)
class FishingBehaviorProfile:

    typical_duration: tuple[float, float]
    variation: tuple[float, float]

    success_rate: tuple[float, float]
    early_rate: tuple[float, float]
    expiry_rate: tuple[float, float]
    abandon_rate: tuple[float, float]


@dataclass(frozen=True, slots=True)
class FishingParameters:

    typical_duration: float
    variation: float

    success_rate: float
    early_rate: float
    expiry_rate: float
    abandon_rate: float


@dataclass(frozen=True, slots=True)
class FishingFinishPlan:

    elapsed: float
    reported_success: bool


@dataclass(frozen=True, slots=True)
class FishingAttemptPlan:

    duration: float
    finish_requests: tuple[FishingFinishPlan, ...]


# ========================================
# 共通行動モデル
# ========================================

ORDINARY = FishingBehaviorProfile(
    typical_duration=(12, 30),
    variation=(3, 14),
    success_rate=(0.45, 0.85),
    early_rate=(0, 0.05),
    expiry_rate=(0, 0.03),
    abandon_rate=(0.01, 0.08),
)

SKILLED = FishingBehaviorProfile(
    typical_duration=(9, 17),
    variation=(0.5, 6),
    success_rate=(0.65, 0.95),
    early_rate=(0, 0.04),
    expiry_rate=(0, 0.02),
    abandon_rate=(0, 0.04),
)

DISTRACTED = FishingBehaviorProfile(
    typical_duration=(25, 80),
    variation=(10, 35),
    success_rate=(0.30, 0.80),
    early_rate=(0, 0.08),
    expiry_rate=(0.02, 0.18),
    abandon_rate=(0.04, 0.20),
)

UNSTABLE = FishingBehaviorProfile(
    typical_duration=(14, 45),
    variation=(5, 25),
    success_rate=(0.40, 0.90),
    early_rate=(0.02, 0.20),
    expiry_rate=(0.02, 0.15),
    abandon_rate=(0.02, 0.15),
)

CONSISTENT = FishingBehaviorProfile(
    typical_duration=(8.25, 12),
    variation=(0.06, 1.2),
    success_rate=(0.65, 0.95),
    early_rate=(0, 0.06),
    expiry_rate=(0, 0.03),
    abandon_rate=(0, 0.04),
)


# ========================================
# 正常プレイヤー20種類
# ========================================

PLAYER_FISHING_PROFILES = {

    "P01": DISTRACTED,
    "P02": ORDINARY,
    "P03": ORDINARY,
    "P04": SKILLED,
    "P05": ORDINARY,
    "P06": SKILLED,
    "P07": ORDINARY,
    "P08": UNSTABLE,
    "P09": UNSTABLE,
    "P10": DISTRACTED,

    "P11": SKILLED,
    "P12": ORDINARY,
    "P13": ORDINARY,
    "P14": SKILLED,
    "P15": ORDINARY,
    "P16": ORDINARY,
    "P17": SKILLED,
    "P18": UNSTABLE,
    "P19": ORDINARY,
    "P20": CONSISTENT,
}


# ========================================
# BOT16種類
# ========================================

BOT_FISHING_PROFILES = {

    "B01": CONSISTENT,
    "B02": ORDINARY,
    "B03": ORDINARY,
    "B04": UNSTABLE,

    # 熟練プレイヤーと同一分布
    "B05": PLAYER_FISHING_PROFILES["P11"],

    "B06": UNSTABLE,
    "B07": PLAYER_FISHING_PROFILES["P02"],
    "B08": SKILLED,
    "B09": ORDINARY,
    "B10": DISTRACTED,
    "B11": ORDINARY,
    "B12": ORDINARY,
    "B13": ORDINARY,
    "B14": DISTRACTED,
    "B15": PLAYER_FISHING_PROFILES["P18"],
    "B16": PLAYER_FISHING_PROFILES["P14"],
}


FISHING_PROFILES = {
    **PLAYER_FISHING_PROFILES,
    **BOT_FISHING_PROFILES,
}


def sample_fishing_parameters(model_id, rng):

    profile = FISHING_PROFILES[model_id]

    return FishingParameters(
        typical_duration=rng.uniform(
            *profile.typical_duration
        ),
        variation=rng.uniform(
            *profile.variation
        ),
        success_rate=rng.uniform(
            *profile.success_rate
        ),
        early_rate=rng.uniform(
            *profile.early_rate
        ),
        expiry_rate=rng.uniform(
            *profile.expiry_rate
        ),
        abandon_rate=rng.uniform(
            *profile.abandon_rate
        ),
    )


# ========================================
# 釣り行動の生成
# ========================================

def generate_fishing_attempt(parameters, rng):

    low = max(
        MIN_FISHING_SECONDS,
        parameters.typical_duration
        - parameters.variation,
    )

    high = min(
        MAX_FISHING_SECONDS,
        parameters.typical_duration
        + parameters.variation,
    )

    duration = rng.triangular(
        low,
        high,
        parameters.typical_duration,
    )

    success = (
        rng.random()
        < parameters.success_rate
    )

    roll = rng.random()

    # 途中離脱：終了要求なし

    if roll < parameters.abandon_rate:

        return FishingAttemptPlan(
            duration=rng.uniform(
                1, min(60, duration)
            ),
            finish_requests=(),
        )

    # 有効期限切れ

    if roll < (
        parameters.abandon_rate
        + parameters.expiry_rate
    ):

        duration = rng.uniform(
            MAX_FISHING_SECONDS + 0.1,
            MAX_FISHING_SECONDS + 30,
        )

        return FishingAttemptPlan(
            duration=duration,
            finish_requests=(
                FishingFinishPlan(
                    elapsed=duration,
                    reported_success=success,
                ),
            ),
        )

    requests = []

    # 早期終了要求

    if rng.random() < parameters.early_rate:

        requests.append(
            FishingFinishPlan(
                elapsed=rng.uniform(
                    0.1,
                    MIN_FISHING_SECONDS - 0.1,
                ),
                reported_success=success,
            )
        )

    # 正常終了要求

    requests.append(
        FishingFinishPlan(
            elapsed=duration,
            reported_success=success,
        )
    )

    return FishingAttemptPlan(
        duration=duration,
        finish_requests=tuple(requests),
    )
