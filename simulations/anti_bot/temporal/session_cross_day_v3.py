from collections import Counter
from dataclasses import dataclass, field
from math import isclose

from .order_v3 import SECONDS_PER_DAY

from .streaming_temporal_v3 import (
    REST_THRESHOLDS,
    IntervalStatistics,
)


@dataclass
class CrossDaySessionSummary:

    threshold: int

    session_count: int = 0
    operations: int = 0
    active_seconds: float = 0.0
    longest_session_seconds: float = 0.0

    rest_count: int = 0
    rest_seconds: float = 0.0

    cross_day_connections: int = 0
    cross_day_rests: int = 0

    boundary_gaps: IntervalStatistics = field(
        default_factory=IntervalStatistics
    )

    resume_actions: Counter = field(
        default_factory=Counter
    )

    resume_transitions: Counter = field(
        default_factory=Counter
    )

    first_timestamp: float | None = None
    last_timestamp: float | None = None

    @property
    def observed_span(self):

        if self.first_timestamp is None:
            return None

        return (
            self.last_timestamp
            - self.first_timestamp
        )

    @property
    def conservation_valid(self):

        if self.operations == 0:

            return (
                self.session_count == 0
                and self.rest_count == 0
                and self.first_timestamp is None
                and self.last_timestamp is None
            )

        return (
            1 <= self.session_count <= self.operations
            and self.rest_count == self.session_count - 1
            and self.active_seconds >= 0
            and self.rest_seconds >= 0
            and self.longest_session_seconds
                <= self.active_seconds + 1e-7
            and sum(self.resume_actions.values())
                == self.rest_count
            and sum(self.resume_transitions.values())
                == self.rest_count
            and self.boundary_gaps.count
                == self.cross_day_connections
                + self.cross_day_rests
            and self.boundary_gaps.conservation_valid
            and isclose(
                self.active_seconds + self.rest_seconds,
                self.observed_span,
                rel_tol=1e-10,
                abs_tol=1e-7,
            )
        )


def merge_session_days(observations):

    observations = tuple(observations)

    if not observations:
        raise ValueError("No observations")

    for previous, current in zip(
        observations,
        observations[1:],
    ):

        if current.day != previous.day + 1:
            raise ValueError("Non-consecutive days")

    summaries = {
        threshold: CrossDaySessionSummary(threshold)
        for threshold in REST_THRESHOLDS
    }

    tails = {}

    for day in observations:

        if not day.events_complete:
            raise ValueError("Incomplete observation")

        observed = day.collector.observed_sessions

        if not observed.conservation_valid:
            raise ValueError("Invalid session observation")

        if observed.count == 0:
            continue

        offset = day.day * SECONDS_PER_DAY

        for threshold, summary in summaries.items():

            group = observed.groups[threshold]

            first = (
                group.first_session
                or group.current_session
            )

            last = group.current_session

            first_at = offset + first.started_at
            last_at = offset + last.ended_at

            summary.session_count += group.session_count
            summary.operations += group.total_operations

            summary.active_seconds += group.active_seconds

            summary.longest_session_seconds = max(
                summary.longest_session_seconds,
                group.longest_session_seconds,
            )

            summary.rest_count += group.rests.count

            summary.rest_seconds += (
                group.rests.mean * group.rests.count
            )

            summary.resume_actions.update(
                group.resume_actions
            )

            summary.resume_transitions.update(
                group.resume_transitions
            )

            tail_start = offset + last.started_at

            if summary.first_timestamp is None:
                summary.first_timestamp = first_at

            if threshold in tails:

                previous_start, previous_end, previous_action = (
                    tails[threshold]
                )

                gap = first_at - previous_end

                if gap < 0:
                    raise ValueError("Cross-day order violation")

                summary.boundary_gaps.consume(gap)

                if gap < threshold:

                    summary.cross_day_connections += 1
                    summary.session_count -= 1
                    summary.active_seconds += gap

                    merged_duration = (
                        offset + first.ended_at
                        - previous_start
                    )

                    summary.longest_session_seconds = max(
                        summary.longest_session_seconds,
                        merged_duration,
                    )

                    if group.session_count == 1:
                        tail_start = previous_start

                else:

                    summary.cross_day_rests += 1
                    summary.rest_count += 1
                    summary.rest_seconds += gap

                    summary.resume_actions[
                        first.first_action
                    ] += 1

                    summary.resume_transitions[
                        (
                            previous_action,
                            first.first_action,
                        )
                    ] += 1

            tails[threshold] = (
                tail_start,
                last_at,
                last.last_action,
            )

            summary.last_timestamp = last_at

    expected_operations = sum(
        day.collector.observed_sessions.count
        for day in observations
    )

    for summary in summaries.values():

        if summary.operations != expected_operations:
            raise ValueError("Operation conservation failure")

        if not summary.conservation_valid:
            raise ValueError("Cross-day conservation failure")

    return summaries
