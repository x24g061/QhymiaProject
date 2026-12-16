from dataclasses import dataclass
from math import isfinite


MIN_FISHING_SECONDS = 8.0
MAX_FISHING_SECONDS = 120.0


@dataclass(frozen=True, slots=True)
class FishingSessionState:

    session_id: int
    started_at: float


@dataclass(frozen=True, slots=True)
class FishingJudgment:

    accepted: bool
    reason: str
    session_id: int | None = None

    elapsed: float | None = None
    reward_items: int = 0

    superseded_session_id: int | None = None


class FishingJudgmentState:

    def __init__(self):

        self.active_session = None
        self.next_session_id = 1
        self.last_timestamp = None

    def validate_timestamp(self, timestamp):

        if not isfinite(timestamp) or timestamp < 0:
            raise ValueError("Invalid timestamp")

        if (
            self.last_timestamp is not None
            and timestamp < self.last_timestamp
        ):
            raise ValueError("Timestamp moved backwards")

        self.last_timestamp = timestamp

    def start(self, timestamp):

        self.validate_timestamp(timestamp)

        superseded_id = (
            self.active_session.session_id
            if self.active_session is not None
            else None
        )

        session_id = self.next_session_id
        self.next_session_id += 1

        self.active_session = FishingSessionState(
            session_id=session_id,
            started_at=timestamp,
        )

        return FishingJudgment(
            accepted=True,
            reason="started",
            session_id=session_id,
            superseded_session_id=superseded_id,
        )

    def finish(
        self,
        timestamp,
        session_id,
        reported_success,
    ):

        self.validate_timestamp(timestamp)

        if (
            type(session_id) is not int
            or session_id < 1
            or session_id >= self.next_session_id
        ):
            return FishingJudgment(
                accepted=False,
                reason="unknown_session",
            )

        session = self.active_session

        if (
            session is None
            or session.session_id != session_id
        ):
            return FishingJudgment(
                accepted=False,
                reason="closed_session",
                session_id=session_id,
            )

        elapsed = timestamp - session.started_at

        if elapsed < MIN_FISHING_SECONDS:

            return FishingJudgment(
                accepted=False,
                reason="too_early",
                session_id=session_id,
                elapsed=elapsed,
            )

        if elapsed > MAX_FISHING_SECONDS:

            self.active_session = None

            return FishingJudgment(
                accepted=False,
                reason="expired",
                session_id=session_id,
                elapsed=elapsed,
            )

        self.active_session = None

        return FishingJudgment(
            accepted=True,
            reason=(
                "success"
                if reported_success
                else "failure"
            ),
            session_id=session_id,
            elapsed=elapsed,
            reward_items=(
                1 if reported_success else 0
            ),
        )
