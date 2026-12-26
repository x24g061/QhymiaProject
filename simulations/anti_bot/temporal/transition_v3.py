from collections import Counter, deque
from dataclasses import dataclass, field
from math import log2

from .order_v3 import (
    ACTIONS,
    is_normal_request,
    validate_timestamp,
)
from .session_v3 import SessionStreamingCollector


MAX_ORDER = 5
ORDERS = tuple(range(1, MAX_ORDER + 1))
REST_THRESHOLDS = (60, 300, 900)
GROUPS = ("raw", *REST_THRESHOLDS)

ACTION_IDS = {
    action: index
    for index, action in enumerate(ACTIONS)
}


def entropy(counts):
    values = tuple(counts.values())
    total = sum(values)

    if not total:
        return None

    return max(
        0.0,
        -sum(
            (count / total) * log2(count / total)
            for count in values
            if count > 0
        ),
    )


def conditional_entropy(counts):
    if not counts:
        return None

    prefixes = Counter()

    for pattern, count in counts.items():
        prefixes[pattern[:-1]] += count

    joint = entropy(counts)
    prefix = entropy(prefixes)

    return min(
        log2(len(ACTIONS)),
        max(0.0, joint - prefix),
    )


def collision_probability(counts):
    total = sum(counts.values())

    if total < 2:
        return None

    return sum(
        count * (count - 1)
        for count in counts.values()
    ) / (total * (total - 1))


@dataclass
class NgramStatistics:

    counts: dict = field(
        default_factory=lambda: {
            order: Counter()
            for order in ORDERS
        }
    )

    samples: Counter = field(
        default_factory=Counter
    )

    expected_samples: Counter = field(
        default_factory=Counter
    )

    history: deque = field(
        default_factory=lambda: deque(
            maxlen=MAX_ORDER
        )
    )

    operations: int = 0
    segment_count: int = 0
    current_segment_length: int = 0
    longest_segment: int = 0

    def consume(self, action_id, *, reset=False):

        if action_id not in ACTION_IDS.values():
            raise ValueError("Invalid action ID")

        if reset:
            self.history.clear()
            self.current_segment_length = 0

        if self.current_segment_length == 0:
            self.segment_count += 1

        self.operations += 1
        self.current_segment_length += 1

        self.longest_segment = max(
            self.longest_segment,
            self.current_segment_length,
        )

        self.history.append(action_id)

        history = tuple(self.history)

        for order in ORDERS:

            if self.current_segment_length >= order:
                self.expected_samples[order] += 1

            if len(history) < order:
                continue

            pattern = history[-order:]

            self.counts[order][pattern] += 1
            self.samples[order] += 1

    @property
    def conservation_valid(self):

        if self.samples[1] != self.operations:
            return False

        if self.samples[2] != (
            self.operations - self.segment_count
        ):
            return False

        if not (
            0 <= self.segment_count
            <= self.operations
        ):
            return False

        if len(self.history) != min(
            MAX_ORDER,
            self.current_segment_length,
        ):
            return False

        if not (
            0 <= self.current_segment_length
            <= self.longest_segment
            <= self.operations
        ):
            return False

        previous = self.operations

        for order in ORDERS:

            counts = self.counts[order]
            samples = self.samples[order]

            if not (
                0 <= samples <= previous
            ):
                return False

            if samples != self.expected_samples[order]:
                return False

            if sum(counts.values()) != samples:
                return False

            if len(counts) > len(ACTIONS) ** order:
                return False

            for pattern, count in counts.items():

                if len(pattern) != order:
                    return False

                if count <= 0:
                    return False

                if any(
                    action not in ACTION_IDS.values()
                    for action in pattern
                ):
                    return False

            previous = samples

        return True


@dataclass
class TransitionStatistics:

    groups: dict = field(
        default_factory=lambda: {
            group: NgramStatistics()
            for group in GROUPS
        }
    )

    count: int = 0

    first_timestamp: float | None = None
    last_timestamp: float | None = None

    def consume(self, timestamp, action):

        validate_timestamp(timestamp)

        if action not in ACTION_IDS:
            raise ValueError("Unknown action")

        gap = None

        if self.last_timestamp is not None:

            gap = timestamp - self.last_timestamp

            if gap < 0:
                raise ValueError(
                    "Transition order violation"
                )

        if self.first_timestamp is None:
            self.first_timestamp = timestamp

        action_id = ACTION_IDS[action]

        for group, statistics in self.groups.items():

            reset = (
                group != "raw"
                and gap is not None
                and gap >= group
            )

            statistics.consume(
                action_id,
                reset=reset,
            )

        self.last_timestamp = timestamp
        self.count += 1

    @property
    def conservation_valid(self):

        raw = self.groups["raw"]

        if raw.segment_count != int(self.count > 0):
            return False

        for order in ORDERS:

            if raw.samples[order] != max(
                0,
                self.count - order + 1,
            ):
                return False

        for group in self.groups.values():

            if not group.conservation_valid:
                return False

            if group.operations != self.count:
                return False

            if group.counts[1] != raw.counts[1]:
                return False

        for order in ORDERS:

            previous = 0

            for threshold in REST_THRESHOLDS:

                group = self.groups[threshold]
                samples = group.samples[order]

                if not (
                    previous <= samples
                    <= raw.samples[order]
                ):
                    return False

                for pattern, count in (
                    group.counts[order].items()
                ):

                    if count > raw.counts[order][pattern]:
                        return False

                previous = samples

        return True


class TransitionStreamingCollector(
    SessionStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.action_transitions = (
            TransitionStatistics()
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

        if is_normal_request(event, transport_only):

            self.action_transitions.consume(
                event.timestamp,
                event.action,
            )


def summarize_ngram(counts, order):

    total = sum(counts.values())
    possible = len(ACTIONS) ** order

    if not total:
        return {
            "entropy": None,
            "normalized_entropy": None,
            "conditional_entropy": None,
            "dominant_fraction": None,
            "collision_probability": None,
            "pattern_coverage": None,
        }

    h = entropy(counts)

    return {
        "entropy": h,
        "normalized_entropy": min(
            1.0,
            h / log2(possible),
        ),
        "conditional_entropy": (
            conditional_entropy(counts)
            if order >= 2 else None
        ),
        "dominant_fraction":
            max(counts.values()) / total,
        "collision_probability":
            collision_probability(counts),
        "pattern_coverage":
            len(counts) / possible,
    }
