from dataclasses import dataclass
from enum import Enum
from math import isfinite

from .fishing_statistics_v3 import (
    FishingStatisticsCollector,
)
from .simulator import SECONDS_PER_DAY


class FishingRequestType(str, Enum):

    START = "start"
    FINISH = "finish"


@dataclass(frozen=True, slots=True)
class FishingNetworkRequest:

    day: int
    timestamp: float
    request_type: FishingRequestType

    session_id: int | None = None
    reported_success: bool | None = None

    is_retry: bool = False
    is_parallel: bool = False

    @property
    def absolute_timestamp(self):

        return (
            self.day * SECONDS_PER_DAY
            + self.timestamp
        )


@dataclass(frozen=True, slots=True)
class FishingNetworkResult:

    request: FishingNetworkRequest

    accepted: bool
    reason: str

    session_id: int | None = None
    reward_items: int = 0
    elapsed: float | None = None
    superseded_session_id: int | None = None


class FishingNetworkHandler:

    def __init__(self, collector=None):

        self.collector = (
            collector
            if collector is not None
            else FishingStatisticsCollector()
        )

        self.total_requests = 0
        self.accepted_requests = 0
        self.rejected_requests = 0

        self.retry_requests = 0
        self.parallel_requests = 0

        self.reward_items = 0

    def consume(self, request):

        if type(request.day) is not int or request.day < 0:
            raise ValueError("Invalid day")

        if (
            not isfinite(request.timestamp)
            or not 0 <= request.timestamp < SECONDS_PER_DAY
        ):
            raise ValueError("Invalid timestamp")

        if request.is_retry and request.is_parallel:
            raise ValueError("Conflicting network flags")

        timestamp = request.absolute_timestamp

        if request.request_type == FishingRequestType.START:

            if request.session_id is not None:
                raise ValueError("Unexpected session ID")

            if request.reported_success is not None:
                raise ValueError("Unexpected fishing result")

            # 開始要求の再送判定は次の統合段階で扱う
            if request.is_retry or request.is_parallel:
                raise ValueError(
                    "Repeated START requires request identity"
                )

            judgment = self.collector.start(timestamp)

        elif request.request_type == FishingRequestType.FINISH:

            if type(request.reported_success) is not bool:
                raise ValueError("Invalid fishing result")

            judgment = self.collector.finish(
                timestamp,
                request.session_id,
                request.reported_success,
            )

        else:
            raise ValueError("Unknown fishing request type")

        self.total_requests += 1

        self.retry_requests += int(request.is_retry)
        self.parallel_requests += int(request.is_parallel)

        if judgment.accepted:
            self.accepted_requests += 1
        else:
            self.rejected_requests += 1

        self.reward_items += judgment.reward_items

        return FishingNetworkResult(
            request=request,
            accepted=judgment.accepted,
            reason=judgment.reason,
            session_id=judgment.session_id,
            reward_items=judgment.reward_items,
            elapsed=judgment.elapsed,
            superseded_session_id=(
                judgment.superseded_session_id
            ),
        )

    @property
    def conservation_valid(self):

        stats = self.collector.statistics

        return (
            self.total_requests
            == self.accepted_requests
            + self.rejected_requests

            and self.total_requests
            == stats.start_requests
            + stats.finish_requests

            and self.reward_items
            == stats.reward_items

            and stats.conservation_valid
        )

    def rollover(self):

        if not self.conservation_valid:
            raise RuntimeError(
                "Fishing network conservation failed"
            )

        previous = self.collector.rollover()

        self.total_requests = 0
        self.accepted_requests = 0
        self.rejected_requests = 0

        self.retry_requests = 0
        self.parallel_requests = 0
        self.reward_items = 0

        return previous
