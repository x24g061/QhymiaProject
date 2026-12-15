from dataclasses import dataclass, replace

from .observation_v3 import (
    ActionResult,
    EventType,
)


@dataclass(frozen=True, slots=True)
class NetworkSummary:
    original_requests: int
    retry_requests: int
    parallel_requests: int
    cooldown_rejections: int
    duplicate_rejections: int

    @property
    def total_requests(self):
        return (
            self.original_requests
            + self.retry_requests
            + self.parallel_requests
        )


class NetworkEventGenerator:

    def __init__(self, parameters, rng, sink):
        self.parameters = parameters
        self.rng = rng
        self.sink = sink

        self.original_requests = 0
        self.retry_requests = 0
        self.parallel_requests = 0
        self.cooldown_rejections = 0
        self.duplicate_rejections = 0

    def consume(self, event):

        self.sink(event)

        if event.event_type != EventType.REQUEST:
            return

        self.original_requests += 1

        if self.rng.random() < self.parameters.retry_rate:

            retry = replace(
                event,
                result=ActionResult.REJECTED,
                is_retry=True,
                is_parallel=False,
                rejection_reason="duplicate_request",
            )

            self.sink(retry)

            self.retry_requests += 1
            self.duplicate_rejections += 1

        if self.rng.random() < self.parameters.parallel_rate:

            cooldown_active = (
                event.action in ("exploration", "arena")
                and event.cooldown_seconds is not None
                and event.cooldown_seconds > 0
            )

            reason = (
                "cooldown"
                if cooldown_active
                else "duplicate_request"
            )

            parallel = replace(
                event,
                result=ActionResult.REJECTED,
                is_retry=False,
                is_parallel=True,
                rejection_reason=reason,
            )

            self.sink(parallel)

            self.parallel_requests += 1

            if cooldown_active:
                self.cooldown_rejections += 1
            else:
                self.duplicate_rejections += 1

    def summary(self):
        return NetworkSummary(
            original_requests=self.original_requests,
            retry_requests=self.retry_requests,
            parallel_requests=self.parallel_requests,
            cooldown_rejections=self.cooldown_rejections,
            duplicate_rejections=self.duplicate_rejections,
        )
