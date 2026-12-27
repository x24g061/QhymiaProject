from dataclasses import dataclass, field
from collections import Counter

from .observation_v3 import (
    ActionResult,
    EventType,
)

from .streaming_v3 import StreamingCollector
from .timing_v3 import TimingCollector


@dataclass
class SafeStreamingCollector:

    behavior: StreamingCollector = field(
        default_factory=StreamingCollector
    )

    timing: TimingCollector = field(
        default_factory=TimingCollector
    )

    event_count: int = 0
    request_count: int = 0
    original_requests: int = 0
    rejected_requests: int = 0

    retry_requests: int = 0
    parallel_requests: int = 0

    rejection_reasons: Counter = field(
        default_factory=Counter
    )

    rejected_action_counts: Counter = field(
        default_factory=Counter
    )

    hourly_requests: list = field(
        default_factory=lambda: [0] * 24
    )

    hourly_rejections: list = field(
        default_factory=lambda: [0] * 24
    )

    def consume(self, event, *, transport_only=False):

        self.event_count += 1
        if not transport_only:
            self.timing.consume(event)

        if event.event_type != EventType.REQUEST:
            self.behavior.consume(event)
            return

        self.request_count += 1

        hour = int(event.timestamp // 3600)

        if 0 <= hour < 24:
            self.hourly_requests[hour] += 1

        if event.is_retry:
            self.retry_requests += 1

        if event.is_parallel:
            self.parallel_requests += 1

        if event.result == ActionResult.REJECTED:

            self.rejected_requests += 1

            reason = (
                event.rejection_reason
                or "unknown"
            )

            self.rejection_reasons[reason] += 1

            self.rejected_action_counts[
                event.action
            ] += 1

            if 0 <= hour < 24:
                self.hourly_rejections[hour] += 1

            return

        if transport_only:
            return

        self.original_requests += 1

        self.behavior.consume(event)

    @property
    def rejection_rate(self):

        if self.request_count == 0:
            return None

        return (
            self.rejected_requests
            / self.request_count
        )

    @property
    def retry_rate(self):

        if self.original_requests == 0:
            return None

        return (
            self.retry_requests
            / self.original_requests
        )

    @property
    def parallel_rate(self):

        if self.original_requests == 0:
            return None

        return (
            self.parallel_requests
            / self.original_requests
        )
