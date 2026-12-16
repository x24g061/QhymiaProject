from dataclasses import dataclass

from .fishing_models_v3 import generate_fishing_attempt

from .player_models import ACTIONS
from .simulator import (
    SECONDS_PER_DAY,
    sample_delay,
)
from .cooldown_v3 import (
    SharedCooldownState,
    action_cooldown_seconds,
    is_debug_mode,
)
from .observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
    SessionObservation,
)


BATTLE_ACTIONS = ("exploration", "arena")

# シミュレーション上の仮定
ACTION_DURATION = {
    "exploration": 0.25,
    "arena": 0.25,
    "fishing": 8.0,
    "market": 2.0,
}

MIN_BREAK_SECONDS = 300
MAX_EVENTS_PER_DAY = 4096


@dataclass(frozen=True, slots=True)
class TimelineResult:
    events: tuple[ActionEvent, ...]
    sessions: tuple[SessionObservation, ...]
    hourly_actions: tuple[int, ...]
    events_complete: bool
    cooldown_ready_at_end: float | None = None


def generate_sessions(active_seconds, rng):

    active_seconds = min(
        SECONDS_PER_DAY,
        max(0, int(active_seconds)),
    )

    if active_seconds == 0:
        return ()

    max_sessions = min(
        5,
        active_seconds,
        1 + (
            SECONDS_PER_DAY - active_seconds
        ) // MIN_BREAK_SECONDS,
    )

    count = rng.randint(1, max_sessions)

    cuts = sorted(
        rng.sample(
            range(1, active_seconds),
            count - 1,
        )
    )

    boundaries = [0, *cuts, active_seconds]

    durations = [
        b - a
        for a, b in zip(
            boundaries,
            boundaries[1:],
        )
    ]

    # 最低休憩時間を確保した残りの非活動時間
    free_seconds = (
        SECONDS_PER_DAY
        - active_seconds
        - (count - 1) * MIN_BREAK_SECONDS
    )

    # セッション前・セッション間・セッション後
    # に非活動時間をランダム配分する
    gap_cuts = sorted(
        rng.randint(0, free_seconds)
        for _ in range(count)
    )

    gap_boundaries = [
        0,
        *gap_cuts,
        free_seconds,
    ]

    gaps = [
        b - a
        for a, b in zip(
            gap_boundaries,
            gap_boundaries[1:],
        )
    ]

    current = float(gaps[0])

    sessions = []

    for index, duration in enumerate(durations):

        end = current + duration

        sessions.append(
            SessionObservation(
                started_at=current,
                ended_at=end,
                action_count=0,
            )
        )

        if index < count - 1:
            current = (
                end
                + MIN_BREAK_SECONDS
                + gaps[index + 1]
            )

    return tuple(sessions)


def generate_timeline(
    parameters,
    day,
    active_seconds,
    rng,
    max_events=MAX_EVENTS_PER_DAY,
    *,
    event_sink=None,
    retain_events=True,
    initial_cooldown_ready_at=None,
    fishing_parameters=None,
    fishing_rng=None,
    fishing_plan_on_request=False,
):
    if max_events is not None and max_events < 3:
        raise ValueError(
            "max_events must be >= 3"
        )

    if fishing_parameters is not None and fishing_rng is None:
        raise ValueError("fishing_rng is required")

    cooldown_state = SharedCooldownState(
        mode=parameters.cooldown_mode,
        day=day,
        available_at=(
            initial_cooldown_ready_at
            if initial_cooldown_ready_at is not None
            else 0.0
        ),
    )

    planned_sessions = generate_sessions(
        active_seconds,
        rng,
    )

    events = []
    event_count = 0
    sessions = []
    hourly_actions = [0] * 24

    operation_id = 0
    has_battle_history = (
        initial_cooldown_ready_at is not None
    )
    complete = True

    for session in planned_sessions:

        current = session.started_at
        action_count = 0

        while current < session.ended_at:

            action = rng.choices(
                ACTIONS,
                weights=parameters.action_weights,
                k=1,
            )[0]

            is_battle = action in BATTLE_ACTIONS

            cooldown_ready_at = None

            if (
                is_battle
                and has_battle_history
                and not (
                    action == "exploration"
                    and is_debug_mode(
                        parameters.cooldown_mode
                    )
                )
            ):
                cooldown_ready_at = (
                    cooldown_state.available_at
                )

            available_at = cooldown_state.ready_at(
                action,
                current,
            )

            delay = sample_delay(
                parameters,
                rng,
            )

            started_at = available_at + delay

            fishing_plan = None

            duration = ACTION_DURATION[action]

            if action == "fishing" and fishing_parameters is not None:

                fishing_plan = generate_fishing_attempt(
                    fishing_parameters,
                    fishing_rng,
                )

                duration = fishing_plan.duration

            finished_at = started_at + duration

            if finished_at > session.ended_at:
                break

            if (
                max_events is not None
                and event_count + 3 > max_events
            ):
                complete = False
                break

            operation_id += 1

            action_cooldown = action_cooldown_seconds(
                parameters.cooldown_mode,
                day,
                action,
            )

            batch = (
                ActionEvent(
                    timestamp=started_at,
                    action=action,
                    operation_id=operation_id,
                    event_type=EventType.REQUEST,
                    available_at=available_at,
                    cooldown_ready_at=cooldown_ready_at,
                    decision_at=current,
                    session_started_at=session.started_at,
                    operation_started_at=started_at,
                    cooldown_seconds=action_cooldown,
                    is_retry=False,
                    is_parallel=False,
                    fishing_plan=(
                        fishing_plan if fishing_plan_on_request else None
                    ),
                ),
                ActionEvent(
                    timestamp=started_at,
                    action=action,
                    operation_id=operation_id,
                    event_type=EventType.START,
                    available_at=available_at,
                    cooldown_ready_at=cooldown_ready_at,
                    decision_at=current,
                    session_started_at=session.started_at,
                    operation_started_at=started_at,
                    cooldown_seconds=action_cooldown,
                ),
                ActionEvent(
                    timestamp=finished_at,
                    action=action,
                    operation_id=operation_id,
                    event_type=EventType.FINISH,
                    session_started_at=session.started_at,
                    operation_started_at=started_at,
                    result=ActionResult.UNKNOWN,
                    fishing_plan=fishing_plan,
                ),
            )

            event_count += len(batch)

            if retain_events:
                events.extend(batch)

            if event_sink is not None:
                for event in batch:
                    event_sink(event)

            if is_battle:
                has_battle_history = True
                cooldown_state.complete(
                    action,
                    started_at,
                    finished_at,
                )

            hour = int(started_at // 3600)

            hourly_actions[hour] += 1
            action_count += 1

            current = finished_at

        sessions.append(
            SessionObservation(
                started_at=session.started_at,
                ended_at=(
                    session.ended_at
                    if complete else current
                ),
                action_count=action_count,
            )
        )

        if not complete:
            break

    return TimelineResult(
        events=tuple(events),
        sessions=tuple(sessions),
        hourly_actions=tuple(hourly_actions),
        events_complete=complete,
        cooldown_ready_at_end=(
            cooldown_state.available_at
            if has_battle_history
            else None
        ),
    )
