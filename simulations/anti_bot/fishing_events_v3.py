from dataclasses import dataclass
from math import isfinite

from .fishing_network_v3 import (
    FishingNetworkRequest,
    FishingRequestType,
)
from .simulator import SECONDS_PER_DAY


@dataclass(frozen=True, slots=True)
class FishingRequestIdentity:

    origin_day: int
    operation_id: int
    request_index: int


@dataclass(frozen=True, slots=True)
class PlannedFishingRequest:

    identity: FishingRequestIdentity
    day: int
    timestamp: float
    request_type: FishingRequestType

    reported_success: bool | None = None

    @property
    def absolute_timestamp(self):

        return (
            self.day * SECONDS_PER_DAY
            + self.timestamp
        )

    def bind(self, session_id=None):

        if self.request_type == FishingRequestType.START:

            if session_id is not None:
                raise ValueError(
                    "START cannot have a session ID"
                )

        elif (
            type(session_id) is not int
            or session_id <= 0
        ):
            raise ValueError(
                "FINISH requires a valid session ID"
            )

        return FishingNetworkRequest(
            day=self.day,
            timestamp=self.timestamp,
            request_type=self.request_type,
            session_id=session_id,
            reported_success=self.reported_success,
        )


def expand_fishing_plan(
    day,
    operation_id,
    started_at,
    plan,
):

    if type(day) is not int or day < 0:
        raise ValueError("Invalid day")

    if (
        type(operation_id) is not int
        or operation_id <= 0
    ):
        raise ValueError("Invalid operation ID")

    if (
        not isfinite(started_at)
        or not 0 <= started_at < SECONDS_PER_DAY
    ):
        raise ValueError("Invalid start time")

    if (
        not isfinite(plan.duration)
        or plan.duration <= 0
    ):
        raise ValueError("Invalid duration")

    def create_request(
        index,
        elapsed,
        request_type,
        success=None,
    ):

        offset = started_at + elapsed

        day_offset, timestamp = divmod(
            offset,
            SECONDS_PER_DAY,
        )

        return PlannedFishingRequest(
            identity=FishingRequestIdentity(
                origin_day=day,
                operation_id=operation_id,
                request_index=index,
            ),
            day=day + int(day_offset),
            timestamp=timestamp,
            request_type=request_type,
            reported_success=success,
        )

    requests = [
        create_request(
            0,
            0,
            FishingRequestType.START,
        )
    ]

    previous = 0.0

    for index, finish in enumerate(
        plan.finish_requests,
        start=1,
    ):

        if (
            not isfinite(finish.elapsed)
            or not previous
            <= finish.elapsed
            <= plan.duration
        ):
            raise ValueError(
                "Invalid finish request time"
            )

        if type(finish.reported_success) is not bool:
            raise ValueError(
                "Invalid reported success"
            )

        requests.append(
            create_request(
                index,
                finish.elapsed,
                FishingRequestType.FINISH,
                finish.reported_success,
            )
        )

        previous = finish.elapsed

    return tuple(requests)
