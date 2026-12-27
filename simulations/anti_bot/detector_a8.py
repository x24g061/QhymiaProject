from .detectors import DetectionResult, score_all
from .detector_a6 import score_a6_day
from .detector_a7 import score_a7


def score_a8(observations):
    observations = tuple(observations)
    base = tuple(d.base for d in observations)

    a4 = score_all(base)["A4"]
    a7 = score_a7(observations)

    daily_scores = []
    previous = 0.0

    for index, day in enumerate(observations):
        a6 = score_a6_day(day.base)

        communication = a6.communication_score
        behavior = a6.behavior_score
        timing = a7.daily_scores[index]
        adaptive = a4.daily_scores[index]

        # 通信系の異常
        network_risk = (
            communication * 0.65
            + adaptive * 0.35
        )

        # 行動系の異常
        behavior_risk = (
            behavior * 0.45
            + timing * 0.55
        )

        # 通信と行動の両方を評価
        agreement = min(
            network_risk,
            behavior_risk,
        )

        current = (
            max(network_risk, behavior_risk) * 0.65
            + agreement * 0.35
        )

        # 継続的な異常を評価
        previous = (
            previous * 0.60
            + current * 0.40
        )

        final = (
            current * 0.80
            + previous * 0.20
        )

        daily_scores.append(
            max(0.0, min(100.0, final))
        )

    return DetectionResult(
        peak_score=max(daily_scores, default=0.0),
        final_score=(
            daily_scores[-1]
            if daily_scores else 0.0
        ),
        daily_scores=tuple(daily_scores),
    )
