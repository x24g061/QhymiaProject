from dataclasses import dataclass, field
from math import isfinite

from .observation_v3 import (
    ActionResult,
    EventType,
)
from .streaming_v3 import RunningStatistics


TIMING_IDS = (
    "T01", "T02", "T03", "T04",
    "T05", "T06", "T07", "T08",
)


@dataclass
class TimingCollector:

    statistics: dict = field(default_factory=dict)

    last_request_at: float | None = None

    last_action_times: dict = field(
        default_factory=dict
    )

    def add(self, metric, action, value):

        if value is None:
            return

        if not isfinite(value) or value < 0:
            return

        key = (metric, action)

        if key not in self.statistics:
            self.statistics[key] = RunningStatistics()

        self.statistics[key].add(value)

    def get(self, metric, action):

        return self.statistics.get(
            (metric, action)
        )

    def consume(self, event):

        action = event.action
        timestamp = event.timestamp

        if event.event_type == EventType.FINISH:

            if (
                event.result != ActionResult.REJECTED
                and event.operation_started_at is not None
            ):
                self.add(
                    "T08",
                    action,
                    timestamp - event.operation_started_at,
                )

            return

        if event.event_type != EventType.REQUEST:
            return

        if event.result == ActionResult.REJECTED:

            # T06: 実際にCT終了前だった場合のみ
            if (
                event.rejection_reason == "cooldown"
                and event.cooldown_ready_at is not None
                and timestamp < event.cooldown_ready_at
            ):
                self.add(
                    "T06",
                    action,
                    event.cooldown_ready_at - timestamp,
                )

            return

        if event.is_retry or event.is_parallel:
            return

        # T01: CT終了後経過時間
        if event.cooldown_ready_at is not None:
            self.add(
                "T01",
                action,
                timestamp - event.cooldown_ready_at,
            )

        # T02: 操作可能後反応時間
        self.add(
            "T02",
            action,
            event.reaction_delay,
        )

        # T03: 同一操作間隔
        previous = self.last_action_times.get(action)

        if previous is not None:
            self.add(
                "T03",
                action,
                timestamp - previous,
            )

        # T04: 連続操作間隔
        if self.last_request_at is not None:
            self.add(
                "T04",
                action,
                timestamp - self.last_request_at,
            )

        # T05: CT待機時間
        if (
            event.cooldown_ready_at is not None
            and event.decision_at is not None
        ):
            self.add(
                "T05",
                action,
                max(
                    0.0,
                    event.cooldown_ready_at
                    - event.decision_at,
                ),
            )

        # T07: セッション開始後経過時間
        if event.session_started_at is not None:
            self.add(
                "T07",
                action,
                timestamp - event.session_started_at,
            )

        self.last_request_at = timestamp
        self.last_action_times[action] = timestamp
