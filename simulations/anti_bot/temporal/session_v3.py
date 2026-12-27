from collections import Counter
from dataclasses import dataclass, field
from math import isclose

from .order_v3 import (
    ACTIONS,
    is_normal_request,
    validate_timestamp,
)

from .streaming_temporal_v3 import (
    IntervalStatistics,
    REST_THRESHOLDS,
)

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)


LONG_SESSION_THRESHOLDS = (
    3600,
    10800,
    21600,
    43200,
)


@dataclass
class ObservedSession:

    started_at: float
    ended_at: float

    first_action: str
    last_action: str

    action_count: int = 1

    @property
    def duration(self):
        return self.ended_at - self.started_at

    @property
    def operations_per_hour(self):

        if self.duration <= 0:
            return None

        return (
            (self.action_count - 1)
            * 3600
            / self.duration
        )

    def consume(self, timestamp, action):

        if timestamp < self.ended_at:
            raise ValueError("Session order violation")

        self.ended_at = timestamp
        self.last_action = action
        self.action_count += 1


@dataclass
class SessionStatistics:

    threshold: float

    completed_count: int = 0
    completed_operations: int = 0
    completed_seconds: float = 0.0

    durations: IntervalStatistics = field(
        default_factory=IntervalStatistics
    )

    operations: IntervalStatistics = field(
        default_factory=IntervalStatistics
    )

    densities: IntervalStatistics = field(
        default_factory=IntervalStatistics
    )

    rests: IntervalStatistics = field(
        default_factory=IntervalStatistics
    )

    single_action_sessions: int = 0

    long_sessions: Counter = field(
        default_factory=Counter
    )

    resume_actions: Counter = field(
        default_factory=Counter
    )

    resume_transitions: Counter = field(
        default_factory=Counter
    )

    first_session: ObservedSession | None = None
    current_session: ObservedSession | None = None

    def close_session(self, session):

        self.completed_count += 1
        self.completed_operations += session.action_count
        self.completed_seconds += session.duration

        self.durations.consume(session.duration)
        self.operations.consume(session.action_count)

        density = session.operations_per_hour

        if density is not None:
            self.densities.consume(density)

        if session.action_count == 1:
            self.single_action_sessions += 1

        for threshold in LONG_SESSION_THRESHOLDS:

            if session.duration >= threshold:
                self.long_sessions[threshold] += 1

        if self.first_session is None:
            self.first_session = session

    def consume(self, timestamp, action):

        current = self.current_session

        if current is None:

            self.current_session = ObservedSession(
                timestamp,
                timestamp,
                action,
                action,
            )

            return

        gap = timestamp - current.ended_at

        if gap < 0:
            raise ValueError("Session order violation")

        if gap >= self.threshold:

            self.close_session(current)

            self.rests.consume(gap)

            self.resume_actions[action] += 1

            self.resume_transitions[
                (current.last_action, action)
            ] += 1

            self.current_session = ObservedSession(
                timestamp,
                timestamp,
                action,
                action,
            )

        else:

            current.consume(timestamp, action)

    @property
    def session_count(self):

        return (
            self.completed_count
            + int(self.current_session is not None)
        )

    @property
    def total_operations(self):

        return (
            self.completed_operations
            + (
                self.current_session.action_count
                if self.current_session is not None
                else 0
            )
        )

    @property
    def active_seconds(self):

        return (
            self.completed_seconds
            + (
                self.current_session.duration
                if self.current_session is not None
                else 0.0
            )
        )

    @property
    def longest_session_seconds(self):

        return max(
            self.durations.maximum or 0.0,
            (
                self.current_session.duration
                if self.current_session is not None
                else 0.0
            ),
        )

    @property
    def conservation_valid(self):

        if self.completed_count != self.durations.count:
            return False

        if self.completed_count != self.operations.count:
            return False

        if self.rests.count != max(
            0,
            self.session_count - 1,
        ):
            return False

        if sum(self.resume_actions.values()) != self.rests.count:
            return False

        if sum(self.resume_transitions.values()) != self.rests.count:
            return False

        if not (
            0 <= self.single_action_sessions
            <= self.completed_count
        ):
            return False

        if self.densities.count > self.completed_count:
            return False

        if any(
            count > self.completed_count
            for count in self.long_sessions.values()
        ):
            return False

        if not all(
            stats.conservation_valid
            for stats in (
                self.durations,
                self.operations,
                self.densities,
                self.rests,
            )
        ):
            return False

        if self.current_session is None:

            return (
                self.completed_count == 0
                and self.first_session is None
                and self.total_operations == 0
            )

        first = (
            self.first_session
            or self.current_session
        )

        span = (
            self.current_session.ended_at
            - first.started_at
        )

        return isclose(
            self.active_seconds
            + self.rests.mean * self.rests.count,
            span,
            rel_tol=1e-10,
            abs_tol=1e-7,
        )


@dataclass
class ObservedSessionStatistics:

    groups: dict = field(
        default_factory=lambda: {
            threshold: SessionStatistics(threshold)
            for threshold in REST_THRESHOLDS
        }
    )

    count: int = 0

    first_timestamp: float | None = None
    last_timestamp: float | None = None

    def consume(self, timestamp, action):

        validate_timestamp(timestamp)

        if action not in ACTIONS:
            raise ValueError("Unknown action")

        if self.last_timestamp is not None:

            if timestamp < self.last_timestamp:
                raise ValueError("Session order violation")

        if self.first_timestamp is None:
            self.first_timestamp = timestamp

        for group in self.groups.values():
            group.consume(timestamp, action)

        self.last_timestamp = timestamp
        self.count += 1

    @property
    def conservation_valid(self):

        previous_count = None
        previous_active = None

        for threshold in REST_THRESHOLDS:

            group = self.groups[threshold]

            if not group.conservation_valid:
                return False

            if group.total_operations != self.count:
                return False

            if previous_count is not None:

                if group.session_count > previous_count:
                    return False

            if previous_active is not None:

                if group.active_seconds + 1e-7 < previous_active:
                    return False

            previous_count = group.session_count
            previous_active = group.active_seconds

        return True


class SessionStreamingCollector(
    OptimizedPairStreamingCollector
):

    def __init__(self):

        super().__init__()

        self.observed_sessions = (
            ObservedSessionStatistics()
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

            self.observed_sessions.consume(
                event.timestamp,
                event.action,
            )
