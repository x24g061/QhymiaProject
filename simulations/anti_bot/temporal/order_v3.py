from collections import Counter
from dataclasses import dataclass, field
from math import isfinite

from ..observation_v3 import ActionResult, EventType


SECONDS_PER_DAY = 86400

ACTIONS = (
    "exploration",
    "arena",
    "fishing",
    "market",
)


def validate_timestamp(timestamp):
    if not isfinite(timestamp):
        raise ValueError("Non-finite timestamp")

    if not 0 <= timestamp < SECONDS_PER_DAY:
        raise ValueError("Timestamp outside day")


def is_normal_request(event, transport_only=False):
    return (
        event.event_type == EventType.REQUEST
        and not transport_only
        and not event.is_retry
        and not event.is_parallel
        and event.result != ActionResult.REJECTED
    )


@dataclass
class NormalRequestOrder:

    count: int = 0
    equal_times: int = 0
    inversions: int = 0

    last_timestamp: float | None = None

    action_counts: Counter = field(
        default_factory=Counter
    )

    last_action_times: dict = field(
        default_factory=dict
    )

    def consume(self, event):

        timestamp = event.timestamp

        validate_timestamp(timestamp)

        if event.action not in ACTIONS:
            raise ValueError("Unknown action")

        if self.last_timestamp is not None:

            if timestamp < self.last_timestamp:
                self.inversions += 1
                raise ValueError(
                    "Normal request order violation"
                )

            if timestamp == self.last_timestamp:
                self.equal_times += 1

        self.count += 1
        self.action_counts[event.action] += 1

        self.last_timestamp = timestamp

        self.last_action_times[
            event.action
        ] = timestamp


@dataclass
class TransportBucket:

    requests: int = 0
    rejected: int = 0
    retries: int = 0
    parallel: int = 0

    def consume(self, event):

        self.requests += 1

        self.rejected += int(
            event.result == ActionResult.REJECTED
        )

        self.retries += int(
            bool(event.is_retry)
        )

        self.parallel += int(
            bool(event.is_parallel)
        )


@dataclass
class TransportTimeBuckets:

    buckets: dict = field(default_factory=dict)

    request_count: int = 0
    rejected_count: int = 0
    retry_count: int = 0
    parallel_count: int = 0

    def consume(self, event):

        validate_timestamp(event.timestamp)

        second = int(event.timestamp)

        bucket = self.buckets.get(second)

        if bucket is None:
            bucket = TransportBucket()
            self.buckets[second] = bucket

        bucket.consume(event)

        self.request_count += 1

        self.rejected_count += int(
            event.result == ActionResult.REJECTED
        )

        self.retry_count += int(
            bool(event.is_retry)
        )

        self.parallel_count += int(
            bool(event.is_parallel)
        )

    def ordered_buckets(self):
        return tuple(
            (second, self.buckets[second])
            for second in sorted(self.buckets)
        )

    @property
    def occupied_seconds(self):
        return len(self.buckets)

    @property
    def peak_requests_per_second(self):
        return max(
            (
                bucket.requests
                for bucket in self.buckets.values()
            ),
            default=0,
        )

    @property
    def conservation_valid(self):

        return (
            len(self.buckets) <= SECONDS_PER_DAY
            and sum(
                b.requests
                for b in self.buckets.values()
            ) == self.request_count
            and sum(
                b.rejected
                for b in self.buckets.values()
            ) == self.rejected_count
            and sum(
                b.retries
                for b in self.buckets.values()
            ) == self.retry_count
            and sum(
                b.parallel
                for b in self.buckets.values()
            ) == self.parallel_count
        )


@dataclass
class TemporalOrderCollector:

    normal: NormalRequestOrder = field(
        default_factory=NormalRequestOrder
    )

    transport: TransportTimeBuckets = field(
        default_factory=TransportTimeBuckets
    )

    def consume(self, event, *, transport_only=False):

        if event.event_type != EventType.REQUEST:
            return

        if is_normal_request(event, transport_only):
            self.normal.consume(event)

        self.transport.consume(event)
