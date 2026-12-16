from dataclasses import dataclass, replace

from .observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
)

from .network_judgment_v3 import (
    RequestJudgment,
)


@dataclass(frozen=True, slots=True)
class IndependentJudgmentResult:

    event: ActionEvent
    judgment: RequestJudgment

    @property
    def allowed(self):
        return self.judgment.allowed

    @property
    def rejected(self):
        return self.judgment.rejected


def judge_independent_request(event, state):

    if event.event_type != EventType.REQUEST:
        raise ValueError("Expected REQUEST")

    if not event.is_independent:
        raise ValueError("Expected independent request")

    if event.is_retry or event.is_parallel:
        raise ValueError("Invalid communication flags")

    if event.operation_id >= 0:
        raise ValueError("Invalid independent operation ID")

    if event.action not in ("exploration", "arena"):
        raise ValueError("Invalid independent action")

    if event.result != ActionResult.UNKNOWN:
        raise ValueError("Request already processed")

    judgment = state.judge(
        event,
        same_operation=False,
    )

    judged_event = replace(
        event,
        result=(
            ActionResult.UNKNOWN
            if judgment.allowed
            else ActionResult.REJECTED
        ),
        rejection_reason=judgment.reason,
        cooldown_ready_at=judgment.cooldown_ready_at,
    )

    return IndependentJudgmentResult(
        event=judged_event,
        judgment=judgment,
    )


class IndependentRequestDispatcher:

    def __init__(
        self,
        state,
        rejected_sink,
        allowed_sink,
    ):

        self.state = state
        self.rejected_sink = rejected_sink
        self.allowed_sink = allowed_sink

    def consume(self, event):

        result = judge_independent_request(
            event,
            self.state,
        )

        if result.rejected:
            self.rejected_sink(result.event)
        else:
            self.allowed_sink(result)

        return result
