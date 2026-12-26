from collections import deque
from dataclasses import dataclass, field
from math import isfinite

from .personal_baseline_v3 import (
    context_signature,
    eligible_day,
)

from .change_point_v3 import (
    evaluate_change_points,
)


DEVIATION_THRESHOLD = 3.0
PERSISTENT_DAYS = 3

WINDOW_DAYS = 7
MIN_OBSERVED_DAYS = 5
INTERMITTENT_DAYS = 3

RECOVERY_THRESHOLD = 1.0
RECOVERY_DAYS = 2


@dataclass(frozen=True)
class ChangePatternResult:

    day: int
    feature: str

    positive_streak: int
    negative_streak: int

    persistent_positive: bool
    persistent_negative: bool

    intermittent_positive: bool
    intermittent_negative: bool

    observed_days: int
    positive_days: int
    negative_days: int

    recovery_streak: int
    recovered: bool

    active_change: bool
    mature: bool

    @property
    def persistent(self):

        return (
            self.persistent_positive
            or self.persistent_negative
        )

    @property
    def intermittent(self):

        return (
            self.intermittent_positive
            or self.intermittent_negative
        )


@dataclass
class PatternState:

    history: deque = field(
        default_factory=deque
    )

    positive_streak: int = 0
    negative_streak: int = 0

    recovery_streak: int = 0

    active_change: bool = False
    last_day: int | None = None

    def prune(self, day):

        while (
            self.history
            and self.history[0][0]
            < day - WINDOW_DAYS + 1
        ):

            self.history.popleft()

    def break_streaks(self):

        self.positive_streak = 0
        self.negative_streak = 0
        self.recovery_streak = 0

    def consume(self, day, result):

        distance = result.distance

        if not isfinite(distance):
            raise ValueError(
                "Invalid distance"
            )

        if (
            self.last_day is not None
            and day <= self.last_day
        ):
            raise ValueError(
                "Non-chronological observation"
            )

        if (
            self.last_day is not None
            and day != self.last_day + 1
        ):

            self.break_streaks()

        self.prune(day)

        direction = (
            1 if distance >= DEVIATION_THRESHOLD
            else -1 if distance <= -DEVIATION_THRESHOLD
            else 0
        )

        self.history.append(
            (day, direction)
        )

        self.positive_streak = (
            self.positive_streak + 1
            if direction == 1 else 0
        )

        self.negative_streak = (
            self.negative_streak + 1
            if direction == -1 else 0
        )

        observed = len(self.history)

        positive_days = sum(
            value == 1
            for _, value in self.history
        )

        negative_days = sum(
            value == -1
            for _, value in self.history
        )

        neutral_days = sum(
            value == 0
            for _, value in self.history
        )

        persistent_positive = (
            self.positive_streak
            >= PERSISTENT_DAYS
        )

        persistent_negative = (
            self.negative_streak
            >= PERSISTENT_DAYS
        )

        sufficient = (
            observed >= MIN_OBSERVED_DAYS
        )

        # 連続した変化と断続的な変化を区別。
        # 欠測だけでは正常への復帰とみなさない。
        intermittent_positive = (
            sufficient
            and positive_days >= INTERMITTENT_DAYS
            and neutral_days >= 1
            and direction == 1
            and not persistent_positive
        )

        intermittent_negative = (
            sufficient
            and negative_days >= INTERMITTENT_DAYS
            and neutral_days >= 1
            and direction == -1
            and not persistent_negative
        )

        detected = any((
            result.sudden,
            result.gradual,
            persistent_positive,
            persistent_negative,
            intermittent_positive,
            intermittent_negative,
        ))

        recovered = False

        if detected:

            self.active_change = True
            self.recovery_streak = 0

        elif self.active_change:

            if abs(distance) <= RECOVERY_THRESHOLD:

                self.recovery_streak += 1

                if self.recovery_streak >= RECOVERY_DAYS:

                    recovered = True
                    self.active_change = False

            else:

                self.recovery_streak = 0

        else:

            self.recovery_streak = 0

        self.last_day = day

        return ChangePatternResult(
            day=day,
            feature=result.feature,

            positive_streak=self.positive_streak,
            negative_streak=self.negative_streak,

            persistent_positive=persistent_positive,
            persistent_negative=persistent_negative,

            intermittent_positive=intermittent_positive,
            intermittent_negative=intermittent_negative,

            observed_days=observed,
            positive_days=positive_days,
            negative_days=negative_days,

            recovery_streak=self.recovery_streak,
            recovered=recovered,

            active_change=self.active_change,
            mature=result.mature,
        )


@dataclass
class ChangePatternTracker:

    states: dict = field(
        default_factory=dict
    )

    last_day: int | None = None
    last_signature: tuple | None = None

    def process(self, daily, results):

        if (
            self.last_day is not None
            and daily.day <= self.last_day
        ):

            raise ValueError(
                "Non-chronological observation"
            )

        signature = context_signature(daily)

        if signature != self.last_signature:

            self.states.clear()

        self.last_day = daily.day
        self.last_signature = signature

        available = (
            results if eligible_day(daily)
            else {}
        )

        for name, state in tuple(
            self.states.items()
        ):

            state.prune(daily.day)

            if name not in available:

                state.break_streaks()

            if not state.history:

                del self.states[name]

        output = {}

        for name, result in available.items():

            state = self.states.setdefault(
                name,
                PatternState(),
            )

            output[name] = state.consume(
                daily.day,
                result,
            )

        return output


@dataclass(frozen=True)
class ChangePatternDay:

    day: int
    results: dict
    decision: object


def evaluate_change_patterns(history):

    history = tuple(history)

    changes = evaluate_change_points(
        history
    )

    tracker = ChangePatternTracker()

    output = []

    for daily, change in zip(
        history,
        changes,
    ):

        output.append(
            ChangePatternDay(
                day=daily.day,
                results=tracker.process(
                    daily,
                    change.results,
                ),
                decision=change.decision,
            )
        )

    return tuple(output)
