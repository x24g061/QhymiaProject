from dataclasses import dataclass

from .simulator import DayObservation


WEIGHTS = {
    "F01": 30,
    "F02": 25,
    "F03": 20,
    "F04": 15,
    "F05": 25,
    "F07": 15,
    "F08": 10,
}

DETECTOR_IDS = ("A1", "A2", "A3", "A4", "A5")

DECAY = 0.60


@dataclass(frozen=True)
class DetectionResult:
    peak_score: float
    final_score: float
    daily_scores: tuple[float, ...]


def ramp(value, low, high):
    """数値を0～1の異常度へ変換する。"""

    return max(
        0.0,
        min(1.0, (value - low) / (high - low)),
    )


def extract_features(
    observation: DayObservation,
    *,
    adaptive=False,
):
    d = observation

    features = {
        key: 0.0 for key in WEIGHTS
    }

    if d.active_seconds <= 0:
        return features

    hours = d.active_seconds / 3600

    battle_runs = (
        d.exploration_runs
        + d.arena_runs
    )

    action_counts = (
        d.exploration_runs,
        d.arena_runs,
        d.fishing_runs,
        d.market_actions,
    )

    total_actions = sum(action_counts)

    base_requests = (
        battle_runs
        + d.fishing_runs * 2
        + d.market_actions
    )

    # =====================================
    # F01: 通信頻度
    # =====================================

    if d.active_seconds >= 300:
        if adaptive:

            # シミュレーション上の最短操作時間
            minimum_seconds = (
                battle_runs
                * max(0.25, d.cooldown_seconds)
                + d.fishing_runs * 8
                + d.market_actions * 2
            )

            if minimum_seconds > 0:
                capacity = (
                    base_requests
                    * d.active_seconds
                    / minimum_seconds
                )

                features["F01"] = ramp(
                    d.total_requests / max(capacity, 1),
                    1.05,
                    2.5,
                )

        else:
            requests_per_hour = (
                d.total_requests / hours
            )

            features["F01"] = ramp(
                requests_per_hour,
                300,
                1500,
            )

    # =====================================
    # F02: CT違反
    # =====================================

    if (
        d.cooldown_seconds > 0
        and d.cooldown_rejections >= 3
    ):
        rejection_rate = (
            d.cooldown_rejections
            / max(
                battle_runs + d.cooldown_rejections,
                1,
            )
        )

        features["F02"] = ramp(
            rejection_rate,
            0.03,
            0.30,
        )

    # =====================================
    # F03: 操作間隔の規則性
    # =====================================

    if d.timing_sample_count >= 12:

        regularity = 1 - ramp(
            d.timing_stddev,
            0.05,
            0.70,
        )

        confidence = min(
            1.0,
            d.timing_sample_count / 32,
        )

        features["F03"] = (
            regularity * confidence
        )

        # デバッグ利用者の高速操作を考慮
        if adaptive and d.cooldown_seconds == 0:
            features["F03"] *= 0.60

    # =====================================
    # F04: 長時間の連続稼働
    # =====================================

    features["F04"] = ramp(
        d.longest_session_seconds / 3600,
        4,
        12,
    )

    # =====================================
    # F05: 並行操作の異常
    # =====================================

    if d.parallel_requests >= 5:

        parallel_rate = (
            d.parallel_requests
            / max(d.total_requests, 1)
        )

        features["F05"] = ramp(
            parallel_rate,
            0.03,
            0.30,
        )

    # =====================================
    # F07: 特定操作への集中
    # =====================================

    if total_actions >= 30:

        concentration = (
            max(action_counts) / total_actions
        )

        features["F07"] = ramp(
            concentration,
            0.74,
            0.95,
        )

    # =====================================
    # F08: 休憩の偏り
    # =====================================

    if d.session_count > 0:

        features["F08"] = (
            ramp(hours, 8, 18)
            / d.session_count
        )

    return features


def weighted_score(features):
    return (
        sum(
            features[key] * weight
            for key, weight in WEIGHTS.items()
        )
        / sum(WEIGHTS.values())
        * 100
    )


def fixed_score(features):
    return max(features.values()) * 100


def score_all(observations):
    history = {
        key: [] for key in DETECTOR_IDS
    }

    previous_a3 = 0.0
    previous_a5 = 0.0

    for observation in observations:

        fixed_features = extract_features(
            observation,
            adaptive=False,
        )

        adaptive_features = extract_features(
            observation,
            adaptive=True,
        )

        # A1: 単独指標の最大異常度
        a1 = fixed_score(fixed_features)

        # A2: 固定加算スコア
        a2 = weighted_score(fixed_features)

        # A3: 時間減衰
        a3 = (
            previous_a3 * DECAY
            + a2 * (1 - DECAY)
        )

        # A4: プレイヤー状態への適応
        a4 = weighted_score(adaptive_features)

        # A5: 状態適応 + 時間減衰
        a5 = (
            previous_a5 * DECAY
            + a4 * (1 - DECAY)
        )

        previous_a3 = a3
        previous_a5 = a5

        for key, value in zip(
            DETECTOR_IDS,
            (a1, a2, a3, a4, a5),
        ):
            history[key].append(
                max(0.0, min(100.0, value))
            )

    return {
        key: DetectionResult(
            peak_score=max(values, default=0.0),
            final_score=values[-1] if values else 0.0,
            daily_scores=tuple(values),
        )
        for key, values in history.items()
    }
