from dataclasses import dataclass

from .detectors import (
    extract_features,
    ramp,
    DetectionResult,
)


@dataclass(frozen=True)
class A6DailyResult:
    communication_score: float
    behavior_score: float
    combined_score: float


def score_a6_day(observation):
    d = observation

    if d.active_seconds <= 0:
        return A6DailyResult(0.0, 0.0, 0.0)

    f = extract_features(d, adaptive=True)

    # 通信再送・並行操作の割合
    retry_rate = (
        d.retry_requests / max(d.total_requests, 1)
    )

    parallel_rate = (
        d.parallel_requests / max(d.total_requests, 1)
    )

    retry_anomaly = ramp(
        retry_rate, 0.25, 0.70
    )

    parallel_anomaly = ramp(
        parallel_rate, 0.20, 0.50
    )

    # 通信異常
    communication = 100 * (
        f["F01"] * 0.35
        + f["F02"] * 0.20
        + retry_anomaly * 0.20
        + parallel_anomaly * 0.25
    )

    # 行動異常
    behavior = 100 * (
        f["F03"] * 0.45
        + f["F04"] * 0.25
        + f["F07"] * 0.15
        + f["F08"] * 0.15
    )

    # 両方の異常が存在する場合は加点
    combined = (
        max(communication, behavior) * 0.70
        + min(communication, behavior) * 0.30
    )

    return A6DailyResult(
        communication_score=communication,
        behavior_score=behavior,
        combined_score=min(100.0, combined),
    )


def score_a6(observations):
    scores = tuple(
        score_a6_day(d).combined_score
        for d in observations
    )

    return DetectionResult(
        peak_score=max(scores, default=0.0),
        final_score=scores[-1] if scores else 0.0,
        daily_scores=scores,
    )
