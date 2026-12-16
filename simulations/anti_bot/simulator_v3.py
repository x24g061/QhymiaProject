from dataclasses import dataclass, replace
from random import Random
from hashlib import sha256

from .independent_models_v3 import sample_independent_parameters
from .independent_requests_v3 import IndependentRequestGenerator, BATTLE_ACTIONS
from .independent_statistics_v3 import IndependentStatistics

from .player_models import sample_parameters
from .simulator import (
    OBSERVATION_DAYS,
    SECONDS_PER_DAY,
)
from .cooldown_v3 import (
    action_cooldown_seconds,
    is_beginner_active,
)
from .event_engine_v3 import generate_timeline
from .network_v3 import (
    NetworkEventGenerator,
    NetworkSummary,
)
from .outcome_v3 import OutcomeGenerator
from .asset_integration_v3 import (
    AssetAuditSession, AssetDayStatistics, AssetFaultEvaluation,
)
from .fishing_models_v3 import sample_fishing_parameters
from .fishing_statistics_v3 import FishingStatistics
from .fishing_queue_v3 import FishingRequestQueue
from .fishing_integration_v3 import FishingDayTransport
from .streaming_v3_safe import SafeStreamingCollector
from .observation_v3 import (
    ActionEvent,
    EventType,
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
    cooldown_ready_at_end: float | None = None
    pending_network_events: tuple[ActionEvent, ...] = ()
    independent_statistics: IndependentStatistics | None = None
    fishing_statistics: FishingStatistics | None = None
    asset_statistics: AssetDayStatistics | None = None
    asset_fault_evaluation: AssetFaultEvaluation | None = None

    @property
    def exploration_cooldown_seconds(self):
        return action_cooldown_seconds(
            self.cooldown_mode,
            self.day,
            "exploration",
        )

    @property
    def arena_cooldown_seconds(self):
        return action_cooldown_seconds(
            self.cooldown_mode,
            self.day,
            "arena",
        )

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


def independent_rng(rng, purpose):
    data = repr((purpose, rng.getstate())).encode("utf-8")
    return Random(int.from_bytes(sha256(data).digest(), "big"))


def simulate_day_v3(
    parameters,
    day,
    active_seconds,
    rng,
    *,
    initial_cooldown_ready_at=None,
    pending_network_events=(),
    independent_parameters=None,
    fishing_parameters=None,
    fishing_queue=None,
    protect_fishing_start=False,
    asset_audit=None,
):

    beginner = is_beginner_active(
        parameters.cooldown_mode,
        day,
    )

    collector = SafeStreamingCollector()

    statistics = (
        IndependentStatistics()
        if independent_parameters is not None
        else None
    )

    def collect(event):
        if statistics is not None:
            statistics.consume(event)

        collector.consume(event)

    if asset_audit is not None:
        asset_audit.begin_day(day, beginner)

    outcome = OutcomeGenerator(
        Random(rng.getrandbits(64)),
        collect,
        beginner=beginner,
        reward_sink=asset_audit.consume_outcome if asset_audit is not None else None,
    )

    fishing_transport = None

    if fishing_parameters is not None:

        if fishing_queue is None:

            fishing_queue = FishingRequestQueue(
                independent_rng(rng, "fishing-network"),
                retry_rate=parameters.retry_rate,
                parallel_rate=parameters.parallel_rate,
                protect_start=protect_fishing_start,
            )

            fishing_queue.day = day

        fishing_transport = FishingDayTransport(
            fishing_queue,
            collector,
            day,
            reward_sink=asset_audit.consume_fishing if asset_audit is not None else None,
        )

    elif fishing_queue is not None:
        raise ValueError("Fishing parameters required")

    def consume_outcome(event):

        if (
            fishing_transport is not None
            and event.action == "fishing"
        ):

            # 実際の釣り報酬は専用通信処理から付与する。
            # 従来のランダム報酬処理は使用しない。
            if event.event_type == EventType.FINISH:
                outcome.finished_operations += 1
                event = replace(
                    event,
                    operation_started_at=None,
                )

            collect(event)
            return

        outcome.consume(event)

    network = NetworkEventGenerator(
        parameters,
        Random(rng.getrandbits(64)),
        consume_outcome,
        day=day,
        initial_cooldown_ready_at=initial_cooldown_ready_at,
        pending_events=pending_network_events,
    )

    generator = (
        IndependentRequestGenerator(
            independent_parameters,
            independent_rng(rng, "day"),
            day=day,
        )
        if independent_parameters is not None
        else None
    )

    def consume_timeline(event):

        if generator is not None and event.action in BATTLE_ACTIONS:

            if (
                event.event_type == EventType.REQUEST
                and event.decision_at is not None
                and event.cooldown_ready_at is not None
            ):
                start = event.decision_at
                end = min(event.timestamp, event.cooldown_ready_at)
                kind = "premature"

            elif (
                event.event_type == EventType.FINISH
                and event.operation_started_at is not None
            ):
                start = event.operation_started_at
                end = event.timestamp
                kind = "conflict"

            else:
                start = end = 0
                kind = None

            if end > start:
                for request in generator.generate(
                    kind, event.action, start, end
                ):
                    network.schedule_independent(request)

        if fishing_transport is not None:

            is_fishing = event.action == "fishing"

            if is_fishing and event.event_type == EventType.REQUEST:
                fishing_transport.schedule(event)

            fishing_transport.advance(event.timestamp)

            if is_fishing:

                # シミュレーション内部の計画情報を渡さない。
                network.consume(
                    replace(event, fishing_plan=None),
                    generate_extras=False,
                )
                return

        network.consume(event)

    timeline = generate_timeline(
        parameters,
        day,
        active_seconds,
        Random(rng.getrandbits(64)),
        max_events=None,
        event_sink=consume_timeline,
        fishing_parameters=fishing_parameters,
        fishing_rng=independent_rng(rng, "fishing-attempt"),
        fishing_plan_on_request=True,
        retain_events=False,
        initial_cooldown_ready_at=initial_cooldown_ready_at,
    )

    next_pending = network.finish_day()
    network_summary = network.summary()
    fishing_statistics = None

    if fishing_transport is not None:

        network_summary, fishing, fishing_statistics = (
            fishing_transport.finish_day(network_summary)
        )

        outcome.items_earned += fishing_statistics.reward_items

    else:
        fishing = outcome.fishing_summary()

    if network_summary.total_requests != collector.request_count:
        raise RuntimeError("Combined request count mismatch")

    if network_summary.original_requests != collector.original_requests:
        raise RuntimeError("Combined operation count mismatch")

    if collector.rejected_requests != (
        network_summary.cooldown_rejections
        + network_summary.duplicate_rejections
        + network_summary.conflict_rejections
        + network_summary.fishing_rejections
    ):
        raise RuntimeError("Combined rejection count mismatch")

    if not network_summary.conservation_valid:
        raise RuntimeError(
            "Network event conservation failed"
        )

    if (
        network.judgment.cooldown_ready_at
        != timeline.cooldown_ready_at_end
    ):
        raise RuntimeError(
            "Network and timeline cooldown mismatch"
        )

    if statistics is not None:

        if not (
            statistics.conservation_valid
            and generator.generated_requests
            == network_summary.independent_generated_requests
            == network_summary.independent_requests
            == statistics.independent_requests
            and statistics.allowed_requests == 0
        ):
            raise RuntimeError(
                "Independent request conservation failed"
            )

    asset_statistics = None
    asset_fault_evaluation = None
    rewards = outcome.reward_summary()

    if asset_audit is not None:
        asset_statistics, asset_fault_evaluation = asset_audit.finish_day()
        rewards = replace(
            rewards,
            verified_operations=asset_statistics.verified_operations,
            integrity_violations=asset_statistics.integrity_violations,
        )

    return IntegratedDayObservation(
        day=day,
        planned_active_seconds=active_seconds,
        cooldown_seconds=action_cooldown_seconds(
            parameters.cooldown_mode,
            day,
            "exploration",
        ),
        cooldown_mode=parameters.cooldown_mode,
        beginner_active=beginner,
        sessions=timeline.sessions,
        hourly_actions=timeline.hourly_actions,
        collector=collector,
        network=network_summary,
        fishing=fishing,
        rewards=rewards,
        events_complete=timeline.events_complete,
        cooldown_ready_at_end=timeline.cooldown_ready_at_end,
        pending_network_events=next_pending,
        independent_statistics=statistics,
        fishing_statistics=fishing_statistics,
        asset_statistics=asset_statistics,
        asset_fault_evaluation=asset_fault_evaluation,
    )


def simulate_player_v3(
    profile,
    rng,
    days=OBSERVATION_DAYS,
    *,
    include_independent=False,
    include_fishing=False,
    protect_fishing_start=False,
    asset_fault_model=None,
    asset_player_id="sim-player",
):

    parameters = sample_parameters(
        profile, rng
    )

    independent_parameters = (
        sample_independent_parameters(
            profile.model_id,
            independent_rng(rng, "profile"),
        )
        if include_independent
        else None
    )

    fishing_parameters = (
        sample_fishing_parameters(
            profile.model_id,
            independent_rng(rng, "fishing-profile"),
        )
        if include_fishing else None
    )

    fishing_queue = (
        FishingRequestQueue(
            independent_rng(rng, "fishing-player-network"),
            retry_rate=parameters.retry_rate,
            parallel_rate=parameters.parallel_rate,
            protect_start=protect_fishing_start,
        )
        if include_fishing else None
    )

    asset_audit = (
        AssetAuditSession(
            independent_rng(rng, "asset-fault"),
            asset_fault_model,
            asset_player_id,
        )
        if asset_fault_model is not None else None
    )

    observations = []
    initial_cooldown_ready_at = None
    pending_network_events = ()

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
            initial_cooldown_ready_at=initial_cooldown_ready_at,
            pending_network_events=pending_network_events,
            independent_parameters=independent_parameters,
            fishing_parameters=fishing_parameters,
            fishing_queue=fishing_queue,
            protect_fishing_start=protect_fishing_start,
            asset_audit=asset_audit,
        )

        observations.append(observation)

        pending_network_events = (
            observation.pending_network_events
        )

        # 翌日のローカル時刻に変換
        previous_ready_at = (
            observation.cooldown_ready_at_end
        )

        initial_cooldown_ready_at = (
            previous_ready_at - SECONDS_PER_DAY
            if previous_ready_at is not None
            else None
        )

    return tuple(observations)
