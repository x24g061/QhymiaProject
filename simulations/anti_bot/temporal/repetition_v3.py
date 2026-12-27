from collections import deque
from dataclasses import dataclass, field
from math import isfinite

from .order_v3 import ACTIONS, is_normal_request

from .autocorrelation_v3 import (
    LAGS,
    PairStatistics,
    AutocorrelationStreamingCollector,
)


REST_THRESHOLDS = (60, 300, 900)
TOLERANCES = (0.01, 0.1, 0.5, 1.0)
MIN_PAIRS = 30
GROUPS = ("all", *ACTIONS)


@dataclass
class RepetitionPair:

    statistics: PairStatistics = field(
        default_factory=PairStatistics
    )

    matches: list = field(
        default_factory=lambda: [
            0 for _ in TOLERANCES
        ]
    )

    def consume(self, x, y):

        self.statistics.consume(x, y)

        difference = abs(x - y)

        for index, tolerance in enumerate(
            TOLERANCES
        ):

            if difference <= tolerance:
                self.matches[index] += 1

    def merge(self, other):

        self.statistics.merge(
            other.statistics
        )

        for index, count in enumerate(
            other.matches
        ):
            self.matches[index] += count

    def rates(self, min_pairs=MIN_PAIRS):

        if min_pairs < 1:
            raise ValueError(
                "Invalid minimum pairs"
            )

        count = self.statistics.count

        if count < min_pairs:
            return tuple(
                None for _ in TOLERANCES
            )

        return tuple(
            matches / count
            for matches in self.matches
        )

    @property
    def conservation_valid(self):

        return (
            self.matches == sorted(self.matches)
            and all(
                0 <= count <= self.statistics.count
                for count in self.matches
            )
        )


@dataclass
class SegmentedRepetition:

    threshold: float

    history: deque = field(
        default_factory=lambda: deque(
            maxlen=max(LAGS)
        )
    )

    pairs: dict = field(
        default_factory=lambda: {
            lag: RepetitionPair()
            for lag in LAGS
        }
    )

    expected_pairs: dict = field(
        default_factory=lambda: {
            lag: 0 for lag in LAGS
        }
    )

    total_intervals: int = 0
    accepted_intervals: int = 0
    excluded_intervals: int = 0

    segment_count: int = 0
    current_segment_length: int = 0
    longest_segment: int = 0

    def __post_init__(self):

        if (
            not isfinite(self.threshold)
            or self.threshold <= 0
        ):
            raise ValueError(
                "Invalid rest threshold"
            )

    def consume(self, interval):

        if (
            not isfinite(interval)
            or interval < 0
        ):
            raise ValueError(
                "Invalid interval"
            )

        self.total_intervals += 1

        if interval >= self.threshold:

            self.excluded_intervals += 1

            self.history.clear()

            self.current_segment_length = 0

            return

        self.accepted_intervals += 1

        if self.current_segment_length == 0:
            self.segment_count += 1

        for lag in LAGS:

            if self.current_segment_length >= lag:
                self.expected_pairs[lag] += 1

            if len(self.history) >= lag:

                self.pairs[lag].consume(
                    self.history[-lag],
                    interval,
                )

        self.history.append(interval)

        self.current_segment_length += 1

        self.longest_segment = max(
            self.longest_segment,
            self.current_segment_length,
        )

    @property
    def conservation_valid(self):

        return (
            self.total_intervals
            == self.accepted_intervals
            + self.excluded_intervals

            and len(self.history)
            == min(
                self.current_segment_length,
                max(LAGS),
            )

            and all(
                self.pairs[lag].statistics.count
                == self.expected_pairs[lag]

                and self.pairs[lag].conservation_valid

                for lag in LAGS
            )
        )


@dataclass
class RepetitionStatistics:

    groups: dict = field(
        default_factory=lambda: {
            group: {
                threshold: SegmentedRepetition(
                    threshold
                )
                for threshold in REST_THRESHOLDS
            }
            for group in GROUPS
        }
    )

    last_timestamp: float | None = None

    last_action_times: dict = field(
        default_factory=dict
    )

    def consume(self, timestamp, action):

        if (
            not isfinite(timestamp)
            or not 0 <= timestamp < 86400
            or action not in ACTIONS
        ):
            raise ValueError(
                "Invalid observation"
            )

        if self.last_timestamp is not None:

            if timestamp < self.last_timestamp:
                raise ValueError(
                    "Backward timestamp"
                )

            interval = (
                timestamp - self.last_timestamp
            )

            for stats in self.groups["all"].values():
                stats.consume(interval)

        previous = self.last_action_times.get(
            action
        )

        if previous is not None:

            interval = timestamp - previous

            for stats in self.groups[action].values():
                stats.consume(interval)

        self.last_timestamp = timestamp

        self.last_action_times[action] = timestamp

    @property
    def conservation_valid(self):

        return all(
            stats.conservation_valid

            for group in self.groups.values()
            for stats in group.values()
        )


class RepetitionStreamingCollector(
    AutocorrelationStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.repetition = RepetitionStatistics()

    def consume(
        self,
        event,
        *,
        transport_only=False,
    ):

        super().consume(
            event,
            transport_only=transport_only,
        )

        if is_normal_request(
            event,
            transport_only,
        ):

            self.repetition.consume(
                event.timestamp,
                event.action,
            )


def merge_repetition_pairs(
    observations,
    group,
    threshold,
    lag,
):

    if (
        group not in GROUPS
        or threshold not in REST_THRESHOLDS
        or lag not in LAGS
    ):
        raise ValueError(
            "Invalid observation group"
        )

    merged = RepetitionPair()

    for day in observations:

        if not day.events_complete:
            raise ValueError(
                "Incomplete observation"
            )

        stats = (
            day.collector.repetition
            .groups[group][threshold]
        )

        if not stats.conservation_valid:
            raise ValueError(
                "Invalid repetition statistics"
            )

        merged.merge(stats.pairs[lag])

    if not merged.conservation_valid:
        raise ValueError(
            "Merged pair mismatch"
        )

    return merged
