from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from math import isfinite, sqrt

from ..streaming_v3_safe import SafeStreamingCollector

from .order_v3 import (
    ACTIONS,
    TemporalOrderCollector,
    is_normal_request,
)


INTERVAL_EDGES = (
    0.01,
    0.05,
    0.1,
    0.25,
    0.5,
    1,
    2,
    5,
    8,
    10,
    15,
    20,
    30,
    40,
    60,
    120,
    180,
    300,
    600,
    900,
    1800,
    3600,
    7200,
)

REST_THRESHOLDS = (
    60,
    300,
    900,
    1800,
    3600,
)


@dataclass
class IntervalStatistics:

    count: int = 0
    mean: float = 0.0
    m2: float = 0.0

    minimum: float | None = None
    maximum: float | None = None

    histogram: list = field(
        default_factory=lambda: [
            0
        ] * (len(INTERVAL_EDGES) + 1)
    )

    def consume(self, value):

        if not isfinite(value) or value < 0:
            raise ValueError("Invalid interval")

        self.count += 1

        delta = value - self.mean

        self.mean += delta / self.count

        self.m2 += delta * (
            value - self.mean
        )

        self.minimum = (
            value
            if self.minimum is None
            else min(self.minimum, value)
        )

        self.maximum = (
            value
            if self.maximum is None
            else max(self.maximum, value)
        )

        index = bisect_right(
            INTERVAL_EDGES,
            value,
        )

        self.histogram[index] += 1

    @property
    def variance(self):

        if not self.count:
            return None

        return max(
            0.0,
            self.m2 / self.count,
        )

    @property
    def stddev(self):

        variance = self.variance

        if variance is None:
            return None

        return sqrt(variance)

    @property
    def cv(self):

        if not self.count or self.mean <= 0:
            return None

        return self.stddev / self.mean

    @property
    def conservation_valid(self):

        return (
            sum(self.histogram) == self.count
        )


@dataclass
class TemporalStatistics:

    order: TemporalOrderCollector = field(
        default_factory=TemporalOrderCollector
    )

    intervals: IntervalStatistics = field(
        default_factory=IntervalStatistics
    )

    action_intervals: dict = field(
        default_factory=lambda: {
            action: IntervalStatistics()
            for action in ACTIONS
        }
    )

    hourly_actions: list = field(
        default_factory=lambda: [0] * 24
    )

    transitions: Counter = field(
        default_factory=Counter
    )

    max_action_streaks: Counter = field(
        default_factory=Counter
    )

    rest_counts: Counter = field(
        default_factory=Counter
    )

    rest_seconds: Counter = field(
        default_factory=Counter
    )

    first_timestamp: float | None = None
    last_timestamp: float | None = None

    last_action: str | None = None

    current_streak: int = 0

    last_action_times: dict = field(
        default_factory=dict
    )

    def consume(
        self,
        event,
        *,
        transport_only=False,
    ):

        normal = is_normal_request(
            event,
            transport_only,
        )

        self.order.consume(
            event,
            transport_only=transport_only,
        )

        if not normal:
            return

        timestamp = event.timestamp
        action = event.action

        if self.first_timestamp is None:
            self.first_timestamp = timestamp

        if self.last_timestamp is not None:

            interval = (
                timestamp - self.last_timestamp
            )

            self.intervals.consume(interval)

            for threshold in REST_THRESHOLDS:

                if interval >= threshold:

                    self.rest_counts[
                        threshold
                    ] += 1

                    self.rest_seconds[
                        threshold
                    ] += interval

        previous = self.last_action_times.get(
            action
        )

        if previous is not None:

            self.action_intervals[
                action
            ].consume(
                timestamp - previous
            )

        self.last_action_times[
            action
        ] = timestamp

        if self.last_action is not None:

            self.transitions[
                (self.last_action, action)
            ] += 1

        if self.last_action == action:

            self.current_streak += 1

        else:

            self.current_streak = 1

        self.max_action_streaks[action] = max(
            self.max_action_streaks[action],
            self.current_streak,
        )

        hour = int(timestamp // 3600)

        self.hourly_actions[hour] += 1

        self.last_timestamp = timestamp
        self.last_action = action

    @property
    def normal_count(self):

        return self.order.normal.count

    @property
    def observed_span(self):

        if self.first_timestamp is None:
            return None

        return (
            self.last_timestamp
            - self.first_timestamp
        )

    @property
    def action_switches(self):

        return sum(
            count
            for (previous, current), count
            in self.transitions.items()
            if previous != current
        )

    @property
    def conservation_valid(self):

        expected_intervals = max(
            0,
            self.normal_count - 1,
        )

        if (
            self.intervals.count
            != expected_intervals
        ):
            return False

        if (
            sum(self.hourly_actions)
            != self.normal_count
        ):
            return False

        if (
            sum(self.transitions.values())
            != expected_intervals
        ):
            return False

        if not self.intervals.conservation_valid:
            return False

        for action in ACTIONS:

            expected = max(
                0,
                self.order.normal.action_counts[
                    action
                ] - 1,
            )

            stats = self.action_intervals[action]

            if stats.count != expected:
                return False

            if not stats.conservation_valid:
                return False

        return (
            self.order.transport.conservation_valid
        )


class TemporalStreamingCollector(
    SafeStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.temporal = TemporalStatistics()

    def consume(
        self,
        event,
        *,
        transport_only=False,
    ):

        self.temporal.consume(
            event,
            transport_only=transport_only,
        )

        super().consume(
            event,
            transport_only=transport_only,
        )
