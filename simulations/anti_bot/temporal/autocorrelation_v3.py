from collections import deque
from dataclasses import dataclass, field
from math import isfinite, sqrt

from .order_v3 import ACTIONS, is_normal_request

from .streaming_temporal_v3 import (
    TemporalStreamingCollector,
)


LAGS = (1, 2, 3, 5, 10, 20)

MIN_PAIRS = 30


@dataclass
class PairStatistics:

    count: int = 0
    mean_x: float = 0.0
    mean_y: float = 0.0

    m2_x: float = 0.0
    m2_y: float = 0.0
    covariance_sum: float = 0.0

    def consume(self, x, y):

        if not (
            isfinite(x)
            and isfinite(y)
            and x >= 0
            and y >= 0
        ):
            raise ValueError("Invalid pair")

        self.count += 1

        dx = x - self.mean_x
        dy = y - self.mean_y

        self.mean_x += dx / self.count
        self.mean_y += dy / self.count

        self.m2_x += dx * (
            x - self.mean_x
        )

        self.m2_y += dy * (
            y - self.mean_y
        )

        self.covariance_sum += dx * (
            y - self.mean_y
        )

    def correlation(
        self,
        min_pairs=MIN_PAIRS,
    ):

        if min_pairs < 2:
            raise ValueError(
                "Minimum pairs must be >= 2"
            )

        if self.count < min_pairs:
            return None

        if (
            self.m2_x <= 0
            or self.m2_y <= 0
        ):
            return None

        value = (
            self.covariance_sum
            / sqrt(
                self.m2_x * self.m2_y
            )
        )

        return max(
            -1.0,
            min(1.0, value),
        )

    def merge(self, other):

        if not other.count:
            return

        if not self.count:

            self.count = other.count

            self.mean_x = other.mean_x
            self.mean_y = other.mean_y

            self.m2_x = other.m2_x
            self.m2_y = other.m2_y

            self.covariance_sum = (
                other.covariance_sum
            )

            return

        total = self.count + other.count

        weight = (
            self.count
            * other.count
            / total
        )

        dx = other.mean_x - self.mean_x
        dy = other.mean_y - self.mean_y

        self.m2_x += (
            other.m2_x
            + dx * dx * weight
        )

        self.m2_y += (
            other.m2_y
            + dy * dy * weight
        )

        self.covariance_sum += (
            other.covariance_sum
            + dx * dy * weight
        )

        self.mean_x += (
            dx * other.count / total
        )

        self.mean_y += (
            dy * other.count / total
        )

        self.count = total


@dataclass
class LagStatistics:

    count: int = 0

    history: deque = field(
        default_factory=lambda: deque(
            maxlen=max(LAGS)
        )
    )

    pairs: dict = field(
        default_factory=lambda: {
            lag: PairStatistics()
            for lag in LAGS
        }
    )

    def consume(self, interval):

        if (
            not isfinite(interval)
            or interval < 0
        ):
            raise ValueError(
                "Invalid interval"
            )

        for lag in LAGS:

            if len(self.history) >= lag:

                self.pairs[lag].consume(
                    self.history[-lag],
                    interval,
                )

        self.history.append(interval)

        self.count += 1

    @property
    def conservation_valid(self):

        return (
            len(self.history)
            == min(self.count, max(LAGS))
            and all(
                self.pairs[lag].count
                == max(0, self.count - lag)
                for lag in LAGS
            )
        )


@dataclass
class AutocorrelationStatistics:

    groups: dict = field(
        default_factory=lambda: {
            group: LagStatistics()
            for group in ("all", *ACTIONS)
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
                    "Backward normal timestamp"
                )

            self.groups["all"].consume(
                timestamp - self.last_timestamp
            )

        previous = self.last_action_times.get(
            action
        )

        if previous is not None:

            self.groups[action].consume(
                timestamp - previous
            )

        self.last_timestamp = timestamp

        self.last_action_times[action] = (
            timestamp
        )

    @property
    def conservation_valid(self):

        return all(
            group.conservation_valid
            for group in self.groups.values()
        )


class AutocorrelationStreamingCollector(
    TemporalStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.autocorrelation = (
            AutocorrelationStatistics()
        )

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

            self.autocorrelation.consume(
                event.timestamp,
                event.action,
            )


def merge_daily_pairs(
    observations,
    group,
    lag,
):

    if group not in ("all", *ACTIONS):
        raise ValueError("Unknown group")

    if lag not in LAGS:
        raise ValueError("Unknown lag")

    merged = PairStatistics()

    for day in observations:

        if not day.events_complete:
            raise ValueError(
                "Incomplete observation"
            )

        stats = day.collector.autocorrelation

        if not stats.conservation_valid:
            raise ValueError(
                "Invalid autocorrelation data"
            )

        merged.merge(
            stats.groups[group].pairs[lag]
        )

    return merged
