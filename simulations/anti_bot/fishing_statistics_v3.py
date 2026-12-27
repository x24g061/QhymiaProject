from dataclasses import dataclass, field
from copy import deepcopy

from .streaming_v3 import RunningStatistics
from .fishing_judgment_v3 import (
    FishingJudgmentState,
    MIN_FISHING_SECONDS,
)


NEAR_MINIMUM_SECONDS = 0.5


@dataclass
class FishingStatistics:

    opened_at_start: int = 0
    pending_sessions: int = 0

    start_requests: int = 0
    finish_requests: int = 0

    succeeded: int = 0
    failed: int = 0

    early_requests: int = 0
    expired_sessions: int = 0
    superseded_sessions: int = 0
    closed_session_requests: int = 0
    unknown_session_requests: int = 0

    near_minimum_finishes: int = 0
    reward_items: int = 0

    last_start_at: float | None = None

    durations: RunningStatistics = field(
        default_factory=RunningStatistics
    )

    start_intervals: RunningStatistics = field(
        default_factory=RunningStatistics
    )

    @staticmethod
    def ratio(numerator, denominator):

        if denominator == 0:
            return None

        return numerator / denominator

    @property
    def completed_sessions(self):

        return self.succeeded + self.failed

    @property
    def rejected_finishes(self):

        return (
            self.early_requests
            + self.expired_sessions
            + self.closed_session_requests
            + self.unknown_session_requests
        )

    @property
    def success_rate(self):

        return self.ratio(
            self.succeeded,
            self.completed_sessions,
        )

    @property
    def early_request_rate(self):

        return self.ratio(
            self.early_requests,
            self.finish_requests,
        )

    @property
    def near_minimum_rate(self):

        return self.ratio(
            self.near_minimum_finishes,
            self.completed_sessions,
        )

    @property
    def restart_rate(self):

        return self.ratio(
            self.superseded_sessions,
            self.start_requests,
        )

    @property
    def expiration_rate(self):

        return self.ratio(
            self.expired_sessions,
            self.finish_requests,
        )

    @property
    def conservation_valid(self):

        return (
            self.opened_at_start + self.start_requests
            ==
            self.completed_sessions
            + self.expired_sessions
            + self.superseded_sessions
            + self.pending_sessions

            and self.finish_requests
            ==
            self.completed_sessions
            + self.rejected_finishes

            and self.reward_items == self.succeeded

            and self.durations.count
            == self.completed_sessions
        )


class FishingStatisticsCollector:

    def __init__(self, state=None):

        self.state = (
            state if state is not None
            else FishingJudgmentState()
        )

        self.statistics = FishingStatistics(
            opened_at_start=int(
                self.state.active_session is not None
            ),
            pending_sessions=int(
                self.state.active_session is not None
            ),
        )

    def start(self, timestamp):

        result = self.state.start(timestamp)

        stats = self.statistics
        stats.start_requests += 1

        if stats.last_start_at is not None:

            stats.start_intervals.add(
                timestamp - stats.last_start_at
            )

        stats.last_start_at = timestamp

        if result.superseded_session_id is not None:

            stats.superseded_sessions += 1

        stats.pending_sessions = 1

        return result

    def finish(
        self,
        timestamp,
        session_id,
        reported_success,
    ):

        result = self.state.finish(
            timestamp,
            session_id,
            reported_success,
        )

        stats = self.statistics

        stats.finish_requests += 1

        if result.accepted:

            if result.reason == "success":
                stats.succeeded += 1
            else:
                stats.failed += 1

            stats.reward_items += result.reward_items

            stats.durations.add(result.elapsed)

            if (
                result.elapsed
                <= MIN_FISHING_SECONDS + NEAR_MINIMUM_SECONDS
            ):
                stats.near_minimum_finishes += 1

        elif result.reason == "too_early":

            stats.early_requests += 1

        elif result.reason == "expired":

            stats.expired_sessions += 1

        elif result.reason == "closed_session":

            stats.closed_session_requests += 1

        elif result.reason == "unknown_session":

            stats.unknown_session_requests += 1

        else:

            raise RuntimeError(
                f"Unknown fishing result: {result.reason}"
            )

        stats.pending_sessions = int(
            self.state.active_session is not None
        )

        return result

    def snapshot(self):

        return deepcopy(self.statistics)

    def rollover(self):

        previous = self.snapshot()

        pending = int(
            self.state.active_session is not None
        )

        self.statistics = FishingStatistics(
            opened_at_start=pending,
            pending_sessions=pending,
        )

        return previous
