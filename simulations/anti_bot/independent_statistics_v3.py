from collections import Counter, deque
from dataclasses import dataclass, field

from .observation_v3 import (
    ActionResult,
    EventType,
)

from .streaming_v3 import RunningStatistics


BURST_WINDOW_SECONDS = 1.0
BURST_GAP_SECONDS = 2.0
NEAR_COOLDOWN_SECONDS = 1.0


@dataclass
class IndependentStatistics:

    battle_requests: int = 0
    independent_requests: int = 0

    cooldown_rejections: int = 0
    conflict_rejections: int = 0
    other_rejections: int = 0
    allowed_requests: int = 0

    near_cooldown_requests: int = 0

    current_cooldown_streak: int = 0
    max_cooldown_streak: int = 0

    max_requests_per_second: int = 0

    burst_count: int = 0
    max_burst_size: int = 0

    current_burst_size: int = 0

    last_independent_at: float | None = None
    last_cooldown_at: float | None = None
    last_request_at: float | None = None

    cooldown_remaining: RunningStatistics = field(
        default_factory=RunningStatistics
    )

    cooldown_intervals: RunningStatistics = field(
        default_factory=RunningStatistics
    )

    independent_intervals: RunningStatistics = field(
        default_factory=RunningStatistics
    )

    action_requests: Counter = field(
        default_factory=Counter
    )

    action_cooldown_rejections: Counter = field(
        default_factory=Counter
    )

    action_conflict_rejections: Counter = field(
        default_factory=Counter
    )

    recent_requests: deque = field(
        default_factory=deque
    )

    pending_cooldown_at: float | None = None

    post_cooldown_to_next_battle: RunningStatistics = field(
        default_factory=RunningStatistics
    )

    def consume(self, event):

        if event.event_type != EventType.REQUEST:
            return

        if event.action not in (
            "exploration", "arena"
        ):
            return

        # 通信再送・同一操作の並列要求は除外
        if event.is_retry or event.is_parallel:
            return

        timestamp = event.timestamp

        if (
            self.last_request_at is not None
            and timestamp < self.last_request_at
        ):
            raise ValueError(
                "Requests must be chronological"
            )

        self.last_request_at = timestamp

        self.battle_requests += 1
        self.action_requests[event.action] += 1

        if not event.is_independent:

            if (
                event.result != ActionResult.REJECTED
                and self.pending_cooldown_at is not None
            ):
                self.post_cooldown_to_next_battle.add(
                    timestamp - self.pending_cooldown_at
                )

                self.pending_cooldown_at = None

            self.current_cooldown_streak = 0
            return

        self.independent_requests += 1

        previous = self.last_independent_at

        if previous is not None:

            interval = timestamp - previous

            self.independent_intervals.add(
                interval
            )

            if interval <= BURST_GAP_SECONDS:

                self.current_burst_size += 1

                if self.current_burst_size == 2:
                    self.burst_count += 1

            else:
                self.current_burst_size = 1

        else:
            self.current_burst_size = 1

        self.max_burst_size = max(
            self.max_burst_size,
            self.current_burst_size,
        )

        self.last_independent_at = timestamp

        # 直近1秒の独立要求数
        while (
            self.recent_requests
            and timestamp - self.recent_requests[0]
            >= BURST_WINDOW_SECONDS
        ):
            self.recent_requests.popleft()

        self.recent_requests.append(timestamp)

        self.max_requests_per_second = max(
            self.max_requests_per_second,
            len(self.recent_requests),
        )

        if event.result != ActionResult.REJECTED:

            self.allowed_requests += 1
            self.current_cooldown_streak = 0
            return

        reason = event.rejection_reason

        if reason == "cooldown":

            self.cooldown_rejections += 1

            self.action_cooldown_rejections[
                event.action
            ] += 1

            self.current_cooldown_streak += 1

            self.max_cooldown_streak = max(
                self.max_cooldown_streak,
                self.current_cooldown_streak,
            )

            if self.last_cooldown_at is not None:

                self.cooldown_intervals.add(
                    timestamp - self.last_cooldown_at
                )

            self.last_cooldown_at = timestamp
            self.pending_cooldown_at = timestamp

            if event.cooldown_ready_at is not None:

                remaining = (
                    event.cooldown_ready_at
                    - timestamp
                )

                if remaining > 0:

                    self.cooldown_remaining.add(
                        remaining
                    )

                    if (
                        remaining
                        <= NEAR_COOLDOWN_SECONDS
                    ):
                        self.near_cooldown_requests += 1

        elif reason == "operation_conflict":

            self.conflict_rejections += 1

            self.action_conflict_rejections[
                event.action
            ] += 1

            self.current_cooldown_streak = 0

        else:

            self.other_rejections += 1
            self.current_cooldown_streak = 0

    @staticmethod
    def ratio(numerator, denominator):

        if denominator == 0:
            return None

        return numerator / denominator

    @property
    def independent_rate(self):

        return self.ratio(
            self.independent_requests,
            self.battle_requests,
        )

    @property
    def cooldown_rejection_rate(self):

        return self.ratio(
            self.cooldown_rejections,
            self.battle_requests,
        )

    @property
    def independent_cooldown_rate(self):

        return self.ratio(
            self.cooldown_rejections,
            self.independent_requests,
        )

    @property
    def conflict_rate(self):

        return self.ratio(
            self.conflict_rejections,
            self.battle_requests,
        )

    @property
    def near_cooldown_rate(self):

        return self.ratio(
            self.near_cooldown_requests,
            self.cooldown_remaining.count,
        )

    @property
    def mean_cooldown_remaining(self):

        if self.cooldown_remaining.count == 0:
            return None

        return self.cooldown_remaining.mean

    @property
    def conservation_valid(self):

        return self.independent_requests == (
            self.cooldown_rejections
            + self.conflict_rejections
            + self.other_rejections
            + self.allowed_requests
        )

    def action_cooldown_rate(self, action):

        return self.ratio(
            self.action_cooldown_rejections[action],
            self.action_requests[action],
        )

    def action_conflict_rate(self, action):

        return self.ratio(
            self.action_conflict_rejections[action],
            self.action_requests[action],
        )
