from dataclasses import dataclass, field
from math import isfinite

from .personal_baseline_v3 import (
    context_signature,
    eligible_day,
    evaluate_personal_day,
)

from .personal_update_v3 import (
    PersonalReferenceManager,
)


SUDDEN_THRESHOLD = 6.0

CUSUM_ALLOWANCE = 0.5
CUSUM_THRESHOLD = 8.0

DISTANCE_LIMIT = 10.0


@dataclass(frozen=True)
class ChangePointResult:

    day: int
    feature: str

    distance: float

    sudden_positive: bool
    sudden_negative: bool

    cusum_positive: float
    cusum_negative: float

    gradual_positive: bool
    gradual_negative: bool

    samples: int
    mature: bool

    @property
    def sudden(self):

        return (
            self.sudden_positive
            or self.sudden_negative
        )

    @property
    def gradual(self):

        return (
            self.gradual_positive
            or self.gradual_negative
        )


@dataclass
class CUSUMState:

    positive: float = 0.0
    negative: float = 0.0

    def reset(self):

        self.positive = 0.0
        self.negative = 0.0

    def consume(self, distance):

        if not isfinite(distance):
            raise ValueError(
                "Non-finite distance"
            )

        value = max(
            -DISTANCE_LIMIT,
            min(DISTANCE_LIMIT, distance),
        )

        self.positive = max(
            0.0,
            self.positive
            + value
            - CUSUM_ALLOWANCE,
        )

        self.negative = max(
            0.0,
            self.negative
            - value
            - CUSUM_ALLOWANCE,
        )

        return (
            self.positive,
            self.negative,
        )


@dataclass
class ChangePointTracker:

    states: dict = field(
        default_factory=dict
    )

    last_day: int | None = None
    last_signature: tuple | None = None

    def reset(self):

        self.states.clear()

    def process(self, daily, deviations):

        if (
            self.last_day is not None
            and daily.day <= self.last_day
        ):
            raise ValueError(
                "Non-chronological observation"
            )

        signature = context_signature(daily)

        if (
            self.last_day is not None
            and daily.day != self.last_day + 1
        ):
            self.reset()

        if signature != self.last_signature:
            self.reset()

        self.last_day = daily.day
        self.last_signature = signature

        if not eligible_day(daily):

            self.reset()
            return {}

        # 欠測した特徴量の累積値を引き継がない。
        for name in tuple(self.states):

            if name not in deviations:
                del self.states[name]

        results = {}

        for name, deviation in deviations.items():

            distance = deviation.signed_distance

            if not isfinite(distance):
                raise ValueError(
                    "Invalid deviation"
                )

            state = self.states.setdefault(
                name,
                CUSUMState(),
            )

            positive, negative = (
                state.consume(distance)
            )

            results[name] = ChangePointResult(
                day=daily.day,
                feature=name,

                distance=distance,

                sudden_positive=(
                    distance >= SUDDEN_THRESHOLD
                ),

                sudden_negative=(
                    distance <= -SUDDEN_THRESHOLD
                ),

                cusum_positive=positive,
                cusum_negative=negative,

                gradual_positive=(
                    positive >= CUSUM_THRESHOLD
                ),

                gradual_negative=(
                    negative >= CUSUM_THRESHOLD
                ),

                samples=deviation.samples,
                mature=deviation.mature,
            )

        return results


@dataclass(frozen=True)
class ChangePointDay:

    day: int
    results: dict
    decision: object


def evaluate_change_points(history):

    manager = PersonalReferenceManager()
    tracker = ChangePointTracker()

    output = []

    for daily in history:

        # 当日データを基準値に含める前に評価。
        deviations = evaluate_personal_day(
            manager.references(daily),
            daily,
        )

        results = tracker.process(
            daily,
            deviations,
        )

        # 今回は観測のみ。
        # 新しい検知結果で既存の更新判定を
        # 強制変更しない。
        decision = manager.process(daily)

        output.append(
            ChangePointDay(
                day=daily.day,
                results=results,
                decision=decision,
            )
        )

    return tuple(output)
