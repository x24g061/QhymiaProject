from dataclasses import dataclass, replace
from collections import Counter

from .observation_v3 import (
    ActionResult,
    EventType,
)
from .independent_judgment_v3 import judge_independent_request
from .network_queue_v3 import NetworkEventQueue
from .network_judgment_v3 import NetworkJudgmentState
from .network_config_v3 import NetworkTimingConfig
from .streaming_v3 import RunningStatistics
from .simulator import SECONDS_PER_DAY


@dataclass(frozen=True, slots=True)
class NetworkSummary:

    original_requests: int
    retry_requests: int
    parallel_requests: int
    cooldown_rejections: int
    duplicate_rejections: int

    timeout_retries: int = 0
    response_loss_retries: int = 0
    other_retries: int = 0
    conflict_rejections: int = 0

    pending_requests: int = 0
    peak_pending: int = 0

    carried_in_requests: int = 0
    generated_requests: int = 0

    mean_retry_delay: float | None = None
    mean_parallel_delay: float | None = None
    independent_requests: int = 0
    independent_generated_requests: int = 0
    fishing_finish_requests: int = 0
    fishing_rejections: int = 0
    fishing_pending_requests: int = 0
    fishing_peak_pending: int = 0

    @property
    def processed_extra_requests(self):

        return (
            self.retry_requests
            + self.parallel_requests
            + self.independent_requests
            + self.fishing_finish_requests
        )

    @property
    def conservation_valid(self):

        return (
            self.carried_in_requests
            + self.generated_requests
            ==
            self.processed_extra_requests
            + self.pending_requests
        )

    @property
    def total_requests(self):

        return (
            self.original_requests
            + self.processed_extra_requests
        )


class NetworkEventGenerator:

    def __init__(
        self,
        parameters,
        rng,
        sink,
        config=None,
        *,
        day=0,
        initial_cooldown_ready_at=None,
        pending_events=(),
    ):

        self.parameters = parameters
        self.rng = rng
        self.sink = sink

        self.config = (
            config or NetworkTimingConfig()
        )

        self.queue = NetworkEventQueue()
        self.day = day
        self.generated_requests = 0
        self.carried_in_requests = 0

        for event in pending_events:

            if (
                event.event_type != EventType.REQUEST
                or not (event.is_retry or event.is_parallel)
                or event.timestamp < 0
            ):
                raise ValueError(
                    "Invalid carried network event"
                )

            self.queue.schedule(event)
            self.carried_in_requests += 1

        self.judgment = NetworkJudgmentState(
            mode=parameters.cooldown_mode,
            day=day,
            cooldown_ready_at=initial_cooldown_ready_at,
        )

        self.independent_requests = 0
        self.independent_generated_requests = 0
        self.original_requests = 0
        self.retry_requests = 0
        self.parallel_requests = 0
        self.cooldown_rejections = 0
        self.duplicate_rejections = 0
        self.conflict_rejections = 0

        self.retry_causes = Counter()

        self.retry_statistics = RunningStatistics()
        self.parallel_statistics = RunningStatistics()

    def schedule_independent(self, event):
        if (
            event.event_type != EventType.REQUEST
            or not event.is_independent
            or event.is_retry or event.is_parallel
            or event.operation_id >= 0
            or event.result != ActionResult.UNKNOWN
            or event.original_operation_day != self.day
            or not 0 <= event.timestamp < SECONDS_PER_DAY
        ):
            raise ValueError("Invalid independent request")

        self.queue.schedule(event)
        self.generated_requests += 1
        self.independent_generated_requests += 1

    def emit(self, event):

        if event.is_independent:
            result = judge_independent_request(
                event, self.judgment
            )

            if result.allowed:
                raise RuntimeError(
                    "Independent request outside blocked window"
                )

            event = result.event

        elif (
            event.event_type == EventType.REQUEST
            and (event.is_retry or event.is_parallel)
        ):

            # 現在の追加要求は元の操作IDを共有する
            judgment = self.judgment.judge(
                event,
                same_operation=True,
            )

            event = replace(
                event,
                result=ActionResult.REJECTED,
                rejection_reason=judgment.reason,
                cooldown_ready_at=judgment.cooldown_ready_at,
            )

        self.judgment.observe(event)

        if event.event_type == EventType.REQUEST:

            if event.is_independent:
                self.independent_requests += 1

            elif event.is_retry:

                self.retry_requests += 1

                self.retry_causes[
                    event.retry_cause
                ] += 1

                self.retry_statistics.add(
                    event.network_delay
                )

            elif event.is_parallel:

                self.parallel_requests += 1

                self.parallel_statistics.add(
                    event.network_delay
                )

            else:

                self.original_requests += 1

            if event.result == ActionResult.REJECTED:

                if event.rejection_reason == "cooldown":
                    self.cooldown_rejections += 1

                elif event.rejection_reason == "duplicate_request":
                    self.duplicate_rejections += 1

                elif event.rejection_reason == "operation_conflict":
                    self.conflict_rejections += 1

        self.sink(event)

    def schedule_extra(
        self,
        event,
        delay,
        *,
        retry=False,
        parallel=False,
        cause=None,
    ):

        extra = replace(
            event,
            timestamp=event.timestamp + delay,
            result=ActionResult.REJECTED,
            is_retry=retry,
            is_parallel=parallel,
            rejection_reason=None,
            original_request_at=event.timestamp,
            original_operation_day=self.day,
            network_delay=delay,
            retry_cause=cause,
            cooldown_ready_at=None,
            operation_started_at=None,
        )

        self.queue.schedule(extra)
        self.generated_requests += 1

    def consume(self, event, *, generate_extras=True):

        if event.is_independent:
            raise ValueError('Use schedule_independent')

        if (
            event.timestamp == SECONDS_PER_DAY
            and event.event_type == EventType.FINISH
        ):

            # 当日開始した操作の終了は当日扱い。
            # 翌日到着の追加通信は処理しない。
            self.queue.drain_before(
                SECONDS_PER_DAY,
                self.emit,
            )

        else:

            self.queue.drain_until(
                event.timestamp,
                self.emit,
            )

        self.emit(event)

        if not generate_extras:
            return

        if event.event_type != EventType.REQUEST:
            return

        if event.result == ActionResult.REJECTED:
            return

        if event.is_retry or event.is_parallel:
            return

        if (
            self.rng.random()
            < self.parameters.retry_rate
        ):

            delay, cause = (
                self.config.sample_retry(self.rng)
            )

            self.schedule_extra(
                event,
                delay,
                retry=True,
                cause=cause,
            )

        if (
            self.rng.random()
            < self.parameters.parallel_rate
        ):

            delay = self.config.sample_parallel(
                self.rng
            )

            self.schedule_extra(
                event,
                delay,
                parallel=True,
            )

    def drain_until(self, timestamp):

        self.queue.drain_until(
            timestamp,
            self.emit,
        )

    def flush(self):

        self.queue.flush(self.emit)

    def finish_day(self):

        if self.judgment.active_operations:
            raise RuntimeError(
                "Unfinished operations at day boundary"
            )

        self.queue.drain_before(
            SECONDS_PER_DAY,
            self.emit,
        )

        return self.pending_for_next_day()

    def pending_for_next_day(self):

        def shift(value):

            if value is None:
                return None

            return value - SECONDS_PER_DAY

        pending = []

        for event in self.queue.pending_events():

            if event.timestamp < SECONDS_PER_DAY:
                raise RuntimeError(
                    "Unprocessed same-day event"
                )

            pending.append(
                replace(
                    event,
                    timestamp=shift(event.timestamp),
                    original_request_at=shift(
                        event.original_request_at
                    ),
                    available_at=shift(event.available_at),
                    decision_at=shift(event.decision_at),
                    session_started_at=shift(
                        event.session_started_at
                    ),
                    operation_started_at=shift(
                        event.operation_started_at
                    ),
                    cooldown_ready_at=shift(
                        event.cooldown_ready_at
                    ),
                )
            )

        return tuple(pending)

    def summary(self):

        return NetworkSummary(
            original_requests=self.original_requests,
            independent_requests=self.independent_requests,
            independent_generated_requests=self.independent_generated_requests,
            retry_requests=self.retry_requests,
            parallel_requests=self.parallel_requests,
            cooldown_rejections=self.cooldown_rejections,
            duplicate_rejections=self.duplicate_rejections,
            conflict_rejections=self.conflict_rejections,
            timeout_retries=self.retry_causes["timeout"],
            response_loss_retries=self.retry_causes["response_loss"],
            other_retries=self.retry_causes["other"],
            pending_requests=self.queue.pending_count,
            peak_pending=self.queue.peak_pending,
            carried_in_requests=self.carried_in_requests,
            generated_requests=self.generated_requests,
            mean_retry_delay=(
                self.retry_statistics.mean
                if self.retry_statistics.count
                else None
            ),
            mean_parallel_delay=(
                self.parallel_statistics.mean
                if self.parallel_statistics.count
                else None
            ),
        )
