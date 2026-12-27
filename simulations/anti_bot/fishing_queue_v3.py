from dataclasses import dataclass, replace
from collections import Counter
from math import isfinite

from .network_queue_v3 import NetworkEventQueue
from .network_config_v3 import NetworkTimingConfig
from .fishing_network_v3 import (
    FishingNetworkHandler,
    FishingNetworkRequest,
    FishingNetworkResult,
    FishingRequestType,
)
from .fishing_events_v3 import (
    FishingRequestIdentity,
    expand_fishing_plan,
)
from .simulator import SECONDS_PER_DAY


@dataclass(frozen=True, slots=True)
class QueuedFishingRequest:

    identity: FishingRequestIdentity
    request: object

    retry_cause: str | None = None
    network_delay: float = 0.0
    automatic_binding: bool = False

    @property
    def timestamp(self):
        return self.request.absolute_timestamp


class FishingRequestQueue:

    def __init__(
        self,
        rng,
        *,
        retry_rate=0.0,
        parallel_rate=0.0,
        protect_start=False,
        config=None,
        sink=None,
    ):

        for rate in (retry_rate, parallel_rate):
            if not 0 <= rate <= 1:
                raise ValueError("Invalid request rate")

        self.rng = rng
        self.retry_rate = retry_rate
        self.parallel_rate = parallel_rate
        self.protect_start = protect_start

        self.config = config or NetworkTimingConfig()
        self.sink = sink

        self.queue = NetworkEventQueue()
        self.handler = FishingNetworkHandler()

        self.original_requests = 0
        self.generated_requests = 0
        self.processed_requests = 0

        self.retry_requests = 0
        self.parallel_requests = 0

        self.accepted_requests = 0
        self.rejected_requests = 0

        self.reward_items = 0
        self.duplicate_starts = 0

        self.day = 0
        self.reasons = Counter()

        self._original_ids = {}
        self._bound_sessions = {}
        self._remaining_finishes = {}

    def validate_original(self, identity, request):

        if request.is_retry or request.is_parallel:
            raise ValueError("Expected original request")

        if not isinstance(identity, FishingRequestIdentity):
            raise ValueError("Invalid request identity")

        if (
            type(identity.origin_day) is not int
            or type(identity.operation_id) is not int
            or type(identity.request_index) is not int
            or identity.operation_id <= 0
            or identity.request_index < 0
        ):
            raise ValueError("Invalid request identity")

        if not (
            max(0, self.day - 1)
            <= identity.origin_day
            <= self.day
        ):
            raise ValueError("Invalid origin day")

        if (
            type(request.day) is not int
            or request.day < self.day
            or not identity.origin_day
            <= request.day
            <= identity.origin_day + 1
        ):
            raise ValueError("Invalid request day")

        if (
            not isfinite(request.timestamp)
            or not 0 <= request.timestamp < SECONDS_PER_DAY
        ):
            raise ValueError("Invalid request timestamp")

        if request.absolute_timestamp < self.queue.watermark:
            raise ValueError("Cannot schedule in the past")

        if request.request_type == FishingRequestType.START:

            if (
                identity.request_index != 0
                or request.day != identity.origin_day
            ):
                raise ValueError("Invalid START identity")

        elif request.request_type == FishingRequestType.FINISH:

            if identity.request_index == 0:
                raise ValueError("Invalid FINISH identity")

        else:
            raise ValueError("Invalid request type")

        if identity in self._original_ids.get(
            identity.origin_day, ()
        ):
            raise ValueError("Duplicate original identity")

    def register_original(
        self,
        identity,
        request,
        *,
        automatic_binding=False,
    ):

        self.queue.schedule(
            QueuedFishingRequest(
                identity=identity,
                request=request,
                automatic_binding=automatic_binding,
            )
        )

        self._original_ids.setdefault(
            identity.origin_day, set()
        ).add(identity)

        self.original_requests += 1

    def schedule(self, identity, request):

        self.validate_original(identity, request)
        self.register_original(identity, request)

    def schedule_attempt(
        self,
        day,
        operation_id,
        started_at,
        plan,
    ):

        if day != self.day:
            raise ValueError("Attempt must start today")

        planned = expand_fishing_plan(
            day,
            operation_id,
            started_at,
            plan,
        )

        originals = []

        # 全要求を検証してからキューへ登録
        # 不正な計画による部分登録を防ぐ

        for item in planned:

            request = FishingNetworkRequest(
                day=item.day,
                timestamp=item.timestamp,
                request_type=item.request_type,
                reported_success=item.reported_success,
            )

            self.validate_original(
                item.identity,
                request,
            )

            originals.append((
                item.identity,
                request,
            ))

        key = (day, operation_id)

        finish_count = len(originals) - 1

        if finish_count:
            self._remaining_finishes[key] = finish_count

        for identity, request in originals:

            self.register_original(
                identity,
                request,
                automatic_binding=True,
            )

        return len(originals)

    def schedule_extra(
        self,
        event,
        delay,
        *,
        retry=False,
        parallel=False,
        cause=None,
    ):

        if not isfinite(delay) or delay <= 0:
            raise ValueError("Invalid network delay")

        if retry == parallel:
            raise ValueError("Invalid extra request flags")

        absolute = event.timestamp + delay

        day, timestamp = divmod(
            absolute,
            SECONDS_PER_DAY,
        )

        request = replace(
            event.request,
            day=int(day),
            timestamp=timestamp,
            is_retry=retry,
            is_parallel=parallel,
        )

        self.queue.schedule(
            QueuedFishingRequest(
                identity=event.identity,
                request=request,
                retry_cause=cause,
                network_delay=delay,
            )
        )

        self.generated_requests += 1

    def emit(self, event):

        request = event.request

        automatic_binding = event.automatic_binding

        key = (
            event.identity.origin_day,
            event.identity.operation_id,
        )

        if (
            automatic_binding
            and request.request_type == FishingRequestType.FINISH
        ):

            session_id = self._bound_sessions.get(key)

            if session_id is None:
                raise RuntimeError(
                    "Original fishing session not found"
                )

            request = replace(
                request,
                session_id=session_id,
            )

            event = replace(
                event,
                request=request,
                automatic_binding=False,
            )

        if request.day != self.day:
            raise RuntimeError("Day mismatch")

        extra = request.is_retry or request.is_parallel

        repeated_start = (
            extra
            and request.request_type
            == FishingRequestType.START
        )

        if repeated_start:

            self.duplicate_starts += 1

            if self.protect_start:

                result = FishingNetworkResult(
                    request=request,
                    accepted=False,
                    reason="duplicate_start",
                )

            else:

                # 現行仕様再現型:
                # 再送でも新規セッションを発行する
                result = self.handler.consume(
                    replace(
                        request,
                        is_retry=False,
                        is_parallel=False,
                    )
                )

                result = replace(
                    result,
                    request=request,
                )

        else:

            result = self.handler.consume(request)

        if automatic_binding:

            if request.request_type == FishingRequestType.START:

                if not result.accepted or result.session_id is None:
                    raise RuntimeError(
                        "Original START failed"
                    )

                if key in self._remaining_finishes:
                    self._bound_sessions[key] = result.session_id

            else:

                remaining = self._remaining_finishes[key] - 1

                if remaining == 0:

                    del self._remaining_finishes[key]
                    del self._bound_sessions[key]

                else:

                    self._remaining_finishes[key] = remaining

        self.processed_requests += 1
        self.retry_requests += int(request.is_retry)
        self.parallel_requests += int(request.is_parallel)

        self.accepted_requests += int(result.accepted)
        self.rejected_requests += int(not result.accepted)

        self.reward_items += result.reward_items
        self.reasons[result.reason] += 1

        # 再送から再送を無限生成しない
        if not extra:

            if self.rng.random() < self.retry_rate:

                delay, cause = self.config.sample_retry(
                    self.rng
                )

                self.schedule_extra(
                    event,
                    delay,
                    retry=True,
                    cause=cause,
                )

            if self.rng.random() < self.parallel_rate:

                self.schedule_extra(
                    event,
                    self.config.sample_parallel(self.rng),
                    parallel=True,
                )

        if self.sink is not None:
            self.sink(event, result)

    def drain_until(self, timestamp):

        if not 0 <= timestamp < SECONDS_PER_DAY:
            raise ValueError("Invalid local timestamp")

        self.queue.drain_until(
            self.day * SECONDS_PER_DAY + timestamp,
            self.emit,
        )

    def finish_day(self):

        self.queue.drain_before(
            (self.day + 1) * SECONDS_PER_DAY,
            self.emit,
        )

        if not self.conservation_valid:
            raise RuntimeError("Queue conservation failed")

        previous = self.handler.rollover()

        self.day += 1

        # 新規登録可能な期間を過ぎた識別子を解放

        for origin_day in list(self._original_ids):

            if origin_day < self.day - 1:

                del self._original_ids[origin_day]

        return previous

    @property
    def conservation_valid(self):

        return (
            self.original_requests
            + self.generated_requests
            ==
            self.processed_requests
            + self.queue.pending_count

            and self.processed_requests
            ==
            self.accepted_requests
            + self.rejected_requests

            and self.handler.conservation_valid
        )
