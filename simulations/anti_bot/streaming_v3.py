from dataclasses import dataclass, field
from collections import Counter
from math import sqrt

from .observation_v3 import EventType


@dataclass
class RunningStatistics:
    count: int = 0
    mean: float = 0.0
    m2: float = 0.0

    def add(self, value):
        self.count += 1

        delta = value - self.mean
        self.mean += delta / self.count

        self.m2 += delta * (
            value - self.mean
        )

    @property
    def variance(self):
        if self.count == 0:
            return 0.0

        return max(
            0.0,
            self.m2 / self.count,
        )

    @property
    def stddev(self):
        return sqrt(self.variance)


@dataclass
class StreamingCollector:
    event_count: int = 0
    request_count: int = 0
    start_count: int = 0
    finish_count: int = 0

    action_counts: Counter = field(
        default_factory=Counter
    )

    hourly_actions: list = field(
        default_factory=lambda: [0] * 24
    )

    reaction_statistics: dict = field(
        default_factory=dict
    )

    interval_statistics: dict = field(
        default_factory=dict
    )

    transition_counts: Counter = field(
        default_factory=Counter
    )

    last_action: str | None = None

    last_action_times: dict = field(
        default_factory=dict
    )

    def consume(self, event):
        self.event_count += 1

        if event.event_type == EventType.START:
            self.start_count += 1
            return

        if event.event_type == EventType.FINISH:
            self.finish_count += 1
            return

        if event.event_type != EventType.REQUEST:
            return

        self.request_count += 1

        action = event.action

        self.action_counts[action] += 1

        hour = int(event.timestamp // 3600)

        if 0 <= hour < 24:
            self.hourly_actions[hour] += 1

        delay = event.reaction_delay

        if delay is not None:
            stats = (
                self.reaction_statistics.setdefault(
                    action,
                    RunningStatistics(),
                )
            )

            stats.add(delay)

        previous_time = (
            self.last_action_times.get(action)
        )

        if previous_time is not None:
            interval = (
                event.timestamp - previous_time
            )

            stats = (
                self.interval_statistics.setdefault(
                    action,
                    RunningStatistics(),
                )
            )

            stats.add(interval)

        self.last_action_times[action] = (
            event.timestamp
        )

        if self.last_action is not None:
            self.transition_counts[
                (self.last_action, action)
            ] += 1

        self.last_action = action
