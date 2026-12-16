from math import isfinite, nextafter

from .observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
)


BATTLE_ACTIONS = ("exploration", "arena")

REQUEST_KINDS = (
    "premature",
    "conflict",
)


class IndependentRequestGenerator:

    def __init__(self, parameters, rng, day=0):

        self.parameters = parameters
        self.rng = rng
        self.day = day

        self.next_operation_id = -1

        self.generated_requests = 0
        self.generated_bursts = 0

    def generate(
        self,
        kind,
        action,
        window_start,
        window_end,
    ):

        if kind not in REQUEST_KINDS:
            raise ValueError("Invalid request kind")

        if action not in BATTLE_ACTIONS:
            raise ValueError("Invalid battle action")

        if not (
            isfinite(window_start)
            and isfinite(window_end)
            and 0 <= window_start <= window_end <= 86400
        ):
            raise ValueError("Invalid time window")

        if window_end <= window_start:
            return ()

        rate = (
            self.parameters.premature_rate
            if kind == "premature"
            else self.parameters.conflict_rate
        )

        if self.rng.random() >= rate:
            return ()

        count = 1

        if (
            self.rng.random()
            < self.parameters.burst_rate
        ):
            count = self.rng.randint(
                *self.parameters.burst_size
            )

        latest = nextafter(
            window_end,
            window_start,
        )

        timestamp = self.rng.uniform(
            window_start,
            latest,
        )

        events = []

        for index in range(count):

            if timestamp >= window_end:
                break

            events.append(
                ActionEvent(
                    timestamp=timestamp,
                    action=action,
                    operation_id=self.next_operation_id,
                    event_type=EventType.REQUEST,
                    result=ActionResult.UNKNOWN,
                    is_retry=False,
                    is_parallel=False,
                    is_independent=True,
                    independent_kind=kind,
                    original_operation_day=self.day,
                )
            )

            self.next_operation_id -= 1

            if index + 1 < count:

                timestamp += self.rng.uniform(
                    *self.parameters.burst_interval
                )

        self.generated_requests += len(events)

        if len(events) >= 2:
            self.generated_bursts += 1

        return tuple(events)
