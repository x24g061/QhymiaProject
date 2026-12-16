from dataclasses import dataclass
from enum import Enum

from .simulator_v2 import ExtendedDayObservation
from .fishing_models_v3 import FishingAttemptPlan


class ActionResult(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"
    UNKNOWN = "unknown"


class EventType(str, Enum):
    REQUEST = "request"
    START = "start"
    FINISH = "finish"


@dataclass(frozen=True, slots=True)
class ActionEvent:
    timestamp: float
    action: str
    operation_id: int
    event_type: EventType

    result: ActionResult = ActionResult.UNKNOWN

    available_at: float | None = None
    cooldown_seconds: float | None = None

    is_retry: bool | None = None
    is_parallel: bool | None = None

    rejection_reason: str | None = None

    exp_reward: int | None = None
    gold_reward: int | None = None
    item_reward_count: int | None = None

    integrity_valid: bool | None = None

    cooldown_ready_at: float | None = None
    decision_at: float | None = None
    session_started_at: float | None = None
    operation_started_at: float | None = None

    original_request_at: float | None = None
    network_delay: float | None = None
    retry_cause: str | None = None
    original_operation_day: int | None = None

    is_independent: bool = False
    independent_kind: str | None = None

    fishing_plan: FishingAttemptPlan | None = None


    @property
    def reaction_delay(self):
        if self.available_at is None:
            return None

        return self.timestamp - self.available_at


@dataclass(frozen=True, slots=True)
class SessionObservation:
    started_at: float
    ended_at: float
    action_count: int

    @property
    def duration(self):
        return self.ended_at - self.started_at


@dataclass(frozen=True, slots=True)
class FishingObservation:
    started: int
    completed: int
    succeeded: int
    failed: int
    cancelled: int
    timed_out: int
    pending: int
    rejected_requests: int
    opened_at_start: int = 0

    @property
    def success_rate(self):
        resolved = self.succeeded + self.failed

        if resolved == 0:
            return None

        return self.succeeded / resolved

    @property
    def interruption_rate(self):
        resolved = self.opened_at_start + self.started - self.pending

        if resolved <= 0:
            return None

        return (
            self.cancelled + self.timed_out
        ) / resolved


@dataclass(frozen=True, slots=True)
class RewardObservation:
    exp_earned: int
    gold_earned: int
    gold_spent: int
    items_earned: int

    verified_operations: int
    integrity_violations: int


@dataclass(frozen=True, slots=True)
class DayObservationV3:
    extended: ExtendedDayObservation

    events: tuple[ActionEvent, ...]
    sessions: tuple[SessionObservation, ...]

    hourly_actions: tuple[int, ...]

    fishing: FishingObservation | None
    rewards: RewardObservation | None

    events_complete: bool

    @property
    def base(self):
        return self.extended.base

    @property
    def actions(self):
        return self.extended.actions

    @property
    def day(self):
        return self.base.day

    @property
    def total_hourly_actions(self):
        return sum(self.hourly_actions)

    @property
    def observed_event_count(self):
        return len(self.events)
