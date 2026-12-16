from collections import Counter
from dataclasses import replace

from .observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
    FishingObservation,
)
from .fishing_network_v3 import (
    FishingNetworkResult,
    FishingRequestType,
)
from .streaming_v3 import RunningStatistics
from .simulator import SECONDS_PER_DAY


class FishingDayTransport:

    def __init__(self, queue, collector, day, reward_sink=None):

        if queue.day != day:
            raise ValueError("Fishing queue day mismatch")

        if queue.sink is not None:
            raise ValueError("Fishing queue already has a sink")

        self.queue = queue
        self.collector = collector
        self.day = day
        self.reward_sink = reward_sink

        self.carried_in = queue.queue.pending_count

        self.original_before = queue.original_requests
        self.generated_before = queue.generated_requests
        self.processed_before = queue.processed_requests
        self.rewards_before = queue.reward_items

        self.scheduled_starts = 0
        self.scheduled_finishes = 0

        self.original_starts = 0
        self.original_finishes = 0

        self.retries = 0
        self.parallel = 0
        self.accepted = 0
        self.rejected = 0
        self.rewards = 0

        self.retry_causes = Counter()
        self.retry_delays = RunningStatistics()
        self.parallel_delays = RunningStatistics()

        queue.sink = self.receive

    def schedule(self, event):

        plan = event.fishing_plan

        if plan is None:
            raise ValueError("Missing fishing attempt plan")

        self.queue.schedule_attempt(
            self.day,
            event.operation_id,
            event.timestamp,
            plan,
        )

        self.scheduled_starts += 1
        self.scheduled_finishes += len(plan.finish_requests)

    def receive(self, queued, result):

        if isinstance(queued, FishingNetworkResult):
            queued, result = result, queued

        request = result.request

        if request.day != self.day:
            raise RuntimeError("Fishing arrival day mismatch")

        self.accepted += int(result.accepted)
        self.rejected += int(not result.accepted)
        self.rewards += result.reward_items

        if request.is_retry:
            self.retries += 1
            self.retry_causes[queued.retry_cause] += 1
            self.retry_delays.add(queued.network_delay)

        elif request.is_parallel:
            self.parallel += 1
            self.parallel_delays.add(queued.network_delay)

        elif request.request_type == FishingRequestType.START:

            self.original_starts += 1

            if not result.accepted:
                raise RuntimeError("Original fishing START rejected")

            # 元の開始要求は既存V3側で数える。
            # ここで再度加算しない。
            return

        else:
            self.original_finishes += 1

        if (
            request.request_type == FishingRequestType.FINISH
            and result.accepted
        ):
            if self.reward_sink is not None:
                self.reward_sink(queued, result)
            self.collector.timing.add(
                "T08",
                "fishing",
                result.elapsed,
            )

        event = ActionEvent(
            timestamp=request.timestamp,
            action="fishing",
            operation_id=queued.identity.operation_id,
            event_type=EventType.REQUEST,
            result=(
                ActionResult.UNKNOWN
                if result.accepted
                else ActionResult.REJECTED
            ),
            is_retry=request.is_retry,
            is_parallel=request.is_parallel,
            rejection_reason=(
                None if result.accepted else result.reason
            ),
            original_operation_day=queued.identity.origin_day,
            network_delay=queued.network_delay,
            retry_cause=queued.retry_cause,
            item_reward_count=result.reward_items,
        )

        # 通信として集計するが、新規操作とは数えない。
        self.collector.consume(
            event,
            transport_only=True,
        )

    def advance(self, timestamp):

        if timestamp < SECONDS_PER_DAY:
            self.queue.drain_until(timestamp)

    @staticmethod
    def merge_mean(old_mean, old_count, extra):

        total = old_count + extra.count

        if total == 0:
            return None

        return (
            (old_mean or 0.0) * old_count
            + extra.mean * extra.count
        ) / total

    def finish_day(self, network):

        try:
            stats = self.queue.finish_day()
        finally:
            self.queue.sink = None

        pending = self.queue.queue.pending_count

        generated = (
            self.queue.generated_requests
            - self.generated_before
        )

        original = (
            self.queue.original_requests
            - self.original_before
        )

        processed = (
            self.queue.processed_requests
            - self.processed_before
        )

        extra_processed = (
            self.original_finishes
            + self.retries
            + self.parallel
        )

        if not (
            self.queue.conservation_valid
            and stats.conservation_valid

            and self.original_starts
            == self.scheduled_starts

            and original
            == self.scheduled_starts + self.scheduled_finishes

            and processed
            == self.original_starts + extra_processed

            and processed
            == self.accepted + self.rejected

            and self.carried_in
            + self.scheduled_finishes
            + generated
            == extra_processed + pending

            and self.rewards
            == stats.reward_items
            == self.queue.reward_items - self.rewards_before
        ):
            raise RuntimeError("Fishing integration conservation failed")

        combined = replace(
            network,

            retry_requests=(
                network.retry_requests + self.retries
            ),
            parallel_requests=(
                network.parallel_requests + self.parallel
            ),

            timeout_retries=(
                network.timeout_retries
                + self.retry_causes["timeout"]
            ),
            response_loss_retries=(
                network.response_loss_retries
                + self.retry_causes["response_loss"]
            ),
            other_retries=(
                network.other_retries
                + self.retry_causes["other"]
            ),

            fishing_finish_requests=self.original_finishes,
            fishing_rejections=self.rejected,

            generated_requests=(
                network.generated_requests
                + self.scheduled_finishes
                + generated
            ),

            carried_in_requests=(
                network.carried_in_requests
                + self.carried_in
            ),

            pending_requests=(
                network.pending_requests
                + pending
            ),

            fishing_pending_requests=pending,
            fishing_peak_pending=self.queue.queue.peak_pending,

            mean_retry_delay=self.merge_mean(
                network.mean_retry_delay,
                network.retry_requests,
                self.retry_delays,
            ),

            mean_parallel_delay=self.merge_mean(
                network.mean_parallel_delay,
                network.parallel_requests,
                self.parallel_delays,
            ),
        )

        fishing = FishingObservation(
            started=stats.start_requests,
            completed=stats.completed_sessions,
            succeeded=stats.succeeded,
            failed=stats.failed,
            cancelled=stats.superseded_sessions,
            timed_out=stats.expired_sessions,
            pending=stats.pending_sessions,
            rejected_requests=self.rejected,
            opened_at_start=stats.opened_at_start,
        )

        return combined, fishing, stats
