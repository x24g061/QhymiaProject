from dataclasses import dataclass
from random import Random

from .player_models import sample_parameters
from .simulator import (
    OBSERVATION_DAYS,
    SECONDS_PER_DAY,
    effective_cooldown,
)
from .event_engine_v3 import generate_timeline
from .network_v3 import (
    NetworkEventGenerator,
    NetworkSummary,
)
from .outcome_v3 import OutcomeGenerator
from .streaming_v3_safe import SafeStreamingCollector
from .observation_v3 import (
    SessionObservation,
    FishingObservation,
    RewardObservation,
)


@dataclass(frozen=True, slots=True)
class IntegratedDayObservation:
    day: int
    planned_active_seconds: int
    cooldown_seconds: float
    cooldown_mode: str
    beginner_active: bool

    sessions: tuple[SessionObservation, ...]
    hourly_actions: tuple[int, ...]

    collector: SafeStreamingCollector
    network: NetworkSummary

    fishing: FishingObservation
    rewards: RewardObservation

    events_complete: bool

    @property
    def active_seconds(self):
        return sum(
            session.duration
            for session in self.sessions
        )

    @property
    def longest_session_seconds(self):
        return max(
            (
                session.duration
                for session in self.sessions
            ),
            default=0,
        )

    @property
    def session_count(self):
        return len(self.sessions)

    @property
    def total_operations(self):
        return self.collector.original_requests

    @property
    def total_requests(self):
        return self.network.total_requests

    @property
    def total_events(self):
        return self.collector.event_count


def simulate_day_v3(
    parameters,
    day,
    active_seconds,
    rng,
):

    beginner = (
        day < 3
        and parameters.cooldown_mode
        in ("beginner", "both")
    )

    collector = SafeStreamingCollector()

    outcome = OutcomeGenerator(
        Random(rng.getrandbits(64)),
        collector.consume,
        beginner=beginner,
    )

    network = NetworkEventGenerator(
        parameters,
        Random(rng.getrandbits(64)),
        outcome.consume,
    )

    timeline = generate_timeline(
        parameters,
        day,
        active_seconds,
        Random(rng.getrandbits(64)),
        max_events=None,
        event_sink=network.consume,
        retain_events=False,
    )

    return IntegratedDayObservation(
        day=day,
        planned_active_seconds=active_seconds,
        cooldown_seconds=effective_cooldown(
            parameters.cooldown_mode,
            day,
        ),
        cooldown_mode=parameters.cooldown_mode,
        beginner_active=beginner,
        sessions=timeline.sessions,
        hourly_actions=timeline.hourly_actions,
        collector=collector,
        network=network.summary(),
        fishing=outcome.fishing_summary(),
        rewards=outcome.reward_summary(),
        events_complete=timeline.events_complete,
    )


def simulate_player_v3(
    profile,
    rng,
    days=OBSERVATION_DAYS,
):

    parameters = sample_parameters(
        profile, rng
    )

    observations = []

    for day in range(days):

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

        observation = simulate_day_v3(
            parameters,
            day,
            active_seconds,
            Random(rng.getrandbits(64)),
        )

        observations.append(observation)

    return tuple(observations)
