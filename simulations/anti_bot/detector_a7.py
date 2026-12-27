from dataclasses import dataclass

from .detectors import DetectionResult, ramp


@dataclass(frozen=True)
class ActionRisk:
    action: str
    regularity: float
    speed: float
    combined: float
    score: float


def score_action(action, persistence=0.0):
    # サンプル不足の場合は判定しない
    if action.sample_count < 16:
        return ActionRisk(
            action.action, 0.0, 0.0, 0.0, 0.0
        )

    confidence = min(
        1.0, action.sample_count / 64
    )

    # 操作間隔の規則性
    regularity = 1 - ramp(
        action.delay_stddev, 0.05, 0.8
    )

    # 操作可能になってからの反応速度
    speed = 1 - ramp(
        action.delay_mean, 0.1, 3.0
    )

    # 高速かつ規則的な操作
    combined = regularity * speed

    score = confidence * (
        regularity * 40
        + speed * 25
        + persistence * 20
        + combined * 15
    )

    return ActionRisk(
        action=action.action,
        regularity=regularity,
        speed=speed,
        combined=combined,
        score=min(100.0, score),
    )


def score_a7(observations):
    daily_scores = []
    histories = {}

    for day in observations:
        risks = []

        for action in day.actions:
            history = histories.setdefault(
                action.action, []
            )

            # 過去3日間の異常の継続性
            persistence = (
                sum(history[-3:]) / 3
            )

            risk = score_action(
                action, persistence
            )

            risks.append(risk.score)

            history.append(
                risk.combined
                if action.sample_count >= 16
                else 0.0
            )

        daily_scores.append(
            max(risks, default=0.0)
        )

    return DetectionResult(
        peak_score=max(
            daily_scores, default=0.0
        ),
        final_score=(
            daily_scores[-1]
            if daily_scores else 0.0
        ),
        daily_scores=tuple(daily_scores),
    )
