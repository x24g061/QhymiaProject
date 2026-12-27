from dataclasses import replace
from random import Random

from .. import simulator_v3

from ..dataset_v3 import PROFILES

from ..player_models import sample_parameters

from ..simulator import SECONDS_PER_DAY

from ..independent_models_v3 import (
    sample_independent_parameters,
)

from ..fishing_models_v3 import (
    sample_fishing_parameters,
)

from ..fishing_queue_v3 import (
    FishingRequestQueue,
)

from .transition_v3 import (
    TransitionStreamingCollector,
)


SCENARIOS = (
    "S01", "S02", "S03", "S04",
    "S05", "S06", "S07", "S08",
)

SWITCH_DAY = 14
OBSERVATION_DAYS = 30

PROFILE_MAP = {
    profile.model_id: profile
    for profile in PROFILES
}


def automation_fraction(scenario, day):

    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")

    if day < 0:
        raise ValueError("Invalid day")

    if day < SWITCH_DAY:
        return 0.0

    if scenario == "S02":
        return 1.0

    if scenario == "S03":
        return min(
            1.0,
            (day - SWITCH_DAY + 1) / 8,
        )

    if scenario == "S04":
        return float(
            (day - SWITCH_DAY) % 2 == 0
        )

    if scenario == "S05":
        return float(day < 21)

    return 0.0


def interpolate(start, end, fraction):

    return start + (
        end - start
    ) * fraction


def blend_parameters(base, target, fraction):

    if not 0 <= fraction <= 1:
        raise ValueError("Invalid fraction")

    if fraction == 0:
        return base

    return replace(
        base,

        active_hours=interpolate(
            base.active_hours,
            target.active_hours,
            fraction,
        ),

        reaction_delay=interpolate(
            base.reaction_delay,
            target.reaction_delay,
            fraction,
        ),

        timing_jitter=interpolate(
            base.timing_jitter,
            target.timing_jitter,
            fraction,
        ),

        retry_rate=interpolate(
            base.retry_rate,
            target.retry_rate,
            fraction,
        ),

        parallel_rate=interpolate(
            base.parallel_rate,
            target.parallel_rate,
            fraction,
        ),

        action_weights=tuple(
            round(interpolate(a, b, fraction))
            for a, b in zip(
                base.action_weights,
                target.action_weights,
            )
        ),

        # CT条件は変更しない。
        cooldown_mode=base.cooldown_mode,
    )


def parameters_for_day(
    scenario,
    day,
    base,
    bot,
):

    fraction = automation_fraction(
        scenario,
        day,
    )

    if fraction > 0:

        return blend_parameters(
            base,
            bot,
            fraction,
        )

    if day < SWITCH_DAY:
        return base

    if scenario == "S06":

        return replace(
            base,
            active_hours=min(
                24.0,
                base.active_hours * 3,
            ),
        )

    if scenario == "S07":

        return replace(
            base,
            reaction_delay=max(
                0.1,
                base.reaction_delay * 0.3,
            ),
            timing_jitter=max(
                0.05,
                base.timing_jitter * 0.5,
            ),
        )

    if scenario == "S08":

        return replace(
            base,
            retry_rate=0.30,
            parallel_rate=0.20,
        )

    return base


def simulate_switch(
    scenario,
    seed,
    days=OBSERVATION_DAYS,
):

    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")

    if days <= 0:
        raise ValueError("Invalid days")

    rng = Random(seed)

    profile = PROFILE_MAP["P02"]

    base = sample_parameters(
        profile,
        rng,
    )

    # 切り替え先の乱数は独立させる。
    bot = sample_parameters(
        PROFILE_MAP["B01"],
        simulator_v3.independent_rng(
            rng,
            "switch-target",
        ),
    )

    independent_parameters = (
        sample_independent_parameters(
            profile.model_id,
            simulator_v3.independent_rng(
                rng,
                "profile",
            ),
        )
    )

    fishing_parameters = (
        sample_fishing_parameters(
            profile.model_id,
            simulator_v3.independent_rng(
                rng,
                "fishing-profile",
            ),
        )
    )

    fishing_queue = FishingRequestQueue(
        simulator_v3.independent_rng(
            rng,
            "fishing-player-network",
        ),
        retry_rate=base.retry_rate,
        parallel_rate=base.parallel_rate,
        protect_start=False,
    )

    observations = []
    labels = []

    ready_at = None
    pending = ()

    original = (
        simulator_v3.SafeStreamingCollector
    )

    try:

        simulator_v3.SafeStreamingCollector = (
            TransitionStreamingCollector
        )

        for day in range(days):

            parameters = parameters_for_day(
                scenario,
                day,
                base,
                bot,
            )

            active_seconds = min(
                SECONDS_PER_DAY,
                int(
                    parameters.active_hours
                    * 3600
                    * rng.uniform(0.65, 1.35)
                ),
            )

            if rng.random() < 0.04:
                active_seconds = 0

            observation = (
                simulator_v3.simulate_day_v3(
                    parameters,
                    day,
                    active_seconds,
                    Random(
                        rng.getrandbits(64)
                    ),
                    initial_cooldown_ready_at=ready_at,
                    pending_network_events=pending,
                    independent_parameters=independent_parameters,
                    fishing_parameters=fishing_parameters,
                    fishing_queue=fishing_queue,
                    protect_fishing_start=False,
                )
            )

            observations.append(observation)

            # 正解ラベルは観測データと分離する。
            labels.append(
                automation_fraction(
                    scenario,
                    day,
                )
            )

            pending = (
                observation.pending_network_events
            )

            previous = (
                observation.cooldown_ready_at_end
            )

            ready_at = (
                previous - SECONDS_PER_DAY
                if previous is not None
                else None
            )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
        )

    return (
        tuple(observations),
        tuple(labels),
    )
