from math import isfinite

from .autocorrelation_v3 import LAGS

from .repetition_v3 import (
    GROUPS,
    REST_THRESHOLDS,
)

from .optimized_pairs_v3 import (
    FastRepetitionStatistics,
    OptimizedPairStreamingCollector,
)


def consume_shared(segments, interval):

    if not isfinite(interval) or interval < 0:
        raise ValueError("Invalid interval")

    active = []

    for threshold in REST_THRESHOLDS:

        segment = segments[threshold]
        segment.total_intervals += 1

        if interval >= threshold:

            segment.excluded_intervals += 1
            segment.history.clear()
            segment.current_segment_length = 0

            continue

        segment.accepted_intervals += 1

        if segment.current_segment_length == 0:
            segment.segment_count += 1

        active.append(segment)

    if not active:
        return

    # 最大休止基準の履歴は、短い基準の履歴を包含する。
    longest_history = active[-1].history
    history_length = len(longest_history)

    for lag in LAGS:

        if history_length < lag:
            break

        previous = longest_history[-lag]
        difference = abs(previous - interval)

        if difference <= 0.01:
            first_match = 0
        elif difference <= 0.1:
            first_match = 1
        elif difference <= 0.5:
            first_match = 2
        elif difference <= 1.0:
            first_match = 3
        else:
            first_match = 4

        for segment in active:

            if segment.current_segment_length < lag:
                continue

            segment.expected_pairs[lag] += 1

            pair = segment.pairs[lag]

            pair.statistics.consume_validated(
                previous,
                interval,
            )

            matches = pair.matches

            if first_match <= 3:
                matches[3] += 1

            if first_match <= 2:
                matches[2] += 1

            if first_match <= 1:
                matches[1] += 1

            if first_match == 0:
                matches[0] += 1

    for segment in active:

        segment.history.append(interval)
        segment.current_segment_length += 1

        if (
            segment.current_segment_length
            > segment.longest_segment
        ):
            segment.longest_segment = (
                segment.current_segment_length
            )


class SharedRepetitionStatistics(
    FastRepetitionStatistics
):

    def consume(self, timestamp, action):

        if (
            not isfinite(timestamp)
            or not 0 <= timestamp < 86400
            or action not in GROUPS[1:]
        ):
            raise ValueError("Invalid observation")

        if self.last_timestamp is not None:

            if timestamp < self.last_timestamp:
                raise ValueError("Backward timestamp")

            consume_shared(
                self.groups["all"],
                timestamp - self.last_timestamp,
            )

        previous = self.last_action_times.get(action)

        if previous is not None:

            consume_shared(
                self.groups[action],
                timestamp - previous,
            )

        self.last_timestamp = timestamp
        self.last_action_times[action] = timestamp


class SharedPairStreamingCollector(
    OptimizedPairStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.repetition = SharedRepetitionStatistics()
