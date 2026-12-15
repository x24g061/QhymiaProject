from dataclasses import dataclass

from .player_models import ACTIONS
from .simulator import (
    SECONDS_PER_DAY,
    effective_cooldown,
    sample_delay,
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

    required = (
        active_seconds
        + (count - 1) * MIN_BREAK_SECONDS
    )

    current = float(
        rng.randint(
            0,
            SECONDS_PER_DAY - required,
        )
    )

    sessions = []

    for duration in durations:
        end = current + duration

        sessions.append(
            SessionObservation(
                started_at=current,
                ended_at=end,
                action_count=0,
            )
        )

        current = end + MIN_BREAK_SECONDS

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
):
    if max_events is not None and max_events < 3:
        raise ValueError(
            "max_events must be >= 3"
        )

    cooldown = effective_cooldown(
        parameters.cooldown_mode,
        day,
    )

    planned_sessions = generate_sessions(
        active_seconds,
        rng,
    )

    events = []
    event_count = 0
    sessions = []
    hourly_actions = [0] * 24

    battle_available_at = 0.0
    operation_id = 0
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

            available_at = current

            if is_battle:
                available_at = max(
                    current,
                    battle_available_at,
                )

            delay = sample_delay(
                parameters,
                rng,
            )

            started_at = available_at + delay

            finished_at = (
                started_at
                + ACTION_DURATION[action]
            )

            if finished_at > session.ended_at:
                break

            if (
                max_events is not None
                and event_count + 3 > max_events
            ):
                complete = False
                break

            operation_id += 1

            action_cooldown = (
                cooldown if is_battle else None
            )

            batch = (
                ActionEvent(
                    timestamp=started_at,
                    action=action,
                    operation_id=operation_id,
                    event_type=EventType.REQUEST,
                    available_at=available_at,
                    cooldown_seconds=action_cooldown,
                    is_retry=False,
                    is_parallel=False,
                ),
                ActionEvent(
                    timestamp=started_at,
                    action=action,
                    operation_id=operation_id,
                    event_type=EventType.START,
                    available_at=available_at,
                    cooldown_seconds=action_cooldown,
                ),
                ActionEvent(
                    timestamp=finished_at,
                    action=action,
                    operation_id=operation_id,
                    event_type=EventType.FINISH,
                    result=ActionResult.UNKNOWN,
                ),
            )

            event_count += len(batch)

            if retain_events:
                events.extend(batch)

            if event_sink is not None:
                for event in batch:
                    event_sink(event)

            if is_battle:
                # 探索と闘技場でCTを共有する
                anchor = (
                    started_at
                    if action == "exploration"
                    else finished_at
                )

                battle_available_at = (
                    anchor + cooldown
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
    )
