from dataclasses import dataclass
from statistics import mean, pstdev

from .player_models import ACTIONS, sample_parameters
from .simulator import (
    DayObservation,
    OBSERVATION_DAYS,
    simulate_day,
    sample_delay,
)


@dataclass(frozen=True)
class ActionObservation:
    action: str
    count: int
    sample_count: int
    delay_mean: float
    delay_stddev: float


@dataclass(frozen=True)
class ExtendedDayObservation:
    base: DayObservation
    actions: tuple[ActionObservation, ...]


def extend_day(base, parameters, rng):
    counts = (
        base.exploration_runs,
        base.arena_runs,
        base.fishing_runs,
        base.market_actions,
    )

    actions = []

    for action, count in zip(ACTIONS, counts):
        sample_size = min(64, count)

        samples = [
            sample_delay(parameters, rng)
            for _ in range(sample_size)
        ]

        actions.append(
            ActionObservation(
                action=action,
                count=count,
                sample_count=sample_size,
                delay_mean=mean(samples) if samples else 0.0,
                delay_stddev=(
                    pstdev(samples)
                    if len(samples) >= 2
                    else 0.0
                ),
            )
        )

    return ExtendedDayObservation(
        base=base,
        actions=tuple(actions),
    )


def simulate_player_v2(
    profile,
    rng,
    days=OBSERVATION_DAYS,
):
    parameters = sample_parameters(profile, rng)

    base_days = tuple(
        simulate_day(parameters, day, rng)
        for day in range(days)
    )

    return tuple(
        extend_day(base, parameters, rng)
        for base in base_days
    )
