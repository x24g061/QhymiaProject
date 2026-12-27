from collections import Counter
from dataclasses import asdict
from random import Random
from time import perf_counter
from sys import getsizeof
from statistics import median

from .. import simulator_v3
from ..dataset_v3 import PROFILES, source_fingerprint
from ..features_a9 import extract_a9_features
from ..streaming_v3_safe import SafeStreamingCollector

from .streaming_temporal_v3 import (
    TemporalStreamingCollector,
)


SEEDS = (127, 939)

EXPECTED_FINGERPRINT = (
    "076ce4c85f203da2d435f2d1076cc86e"
    "8029e387732eb755d44673165afc8e9e"
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def deep_size(value, seen=None):

    if seen is None:
        seen = set()

    identity = id(value)

    if identity in seen:
        return 0

    seen.add(identity)

    size = getsizeof(value)

    if isinstance(value, dict):

        for key, item in value.items():

            size += deep_size(key, seen)
            size += deep_size(item, seen)

    elif isinstance(
        value,
        (tuple, list, set, frozenset),
    ):

        for item in value:
            size += deep_size(item, seen)

    elif hasattr(value, "__dict__"):

        size += deep_size(
            vars(value),
            seen,
        )

    return size


def run_player(profile, seed, collector_class):

    original = simulator_v3.SafeStreamingCollector

    simulator_v3.SafeStreamingCollector = (
        collector_class
    )

    rng = Random(seed)

    try:

        started = perf_counter()

        observations = (
            simulator_v3.simulate_player_v3(
                profile,
                rng,
                days=7,
                include_independent=True,
                include_fishing=True,
                protect_fishing_start=False,
            )
        )

        elapsed = perf_counter() - started

        return (
            observations,
            rng.getstate(),
            elapsed,
        )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
        )


def compare_day(old, new):

    require(
        old.day == new.day,
        "Day mismatch",
    )

    require(
        old.total_operations == new.total_operations,
        "Operation mismatch",
    )

    require(
        old.total_requests == new.total_requests,
        "Request mismatch",
    )

    require(
        old.total_events == new.total_events,
        "Event mismatch",
    )

    require(
        old.rewards == new.rewards,
        "Reward mismatch",
    )

    require(
        old.network == new.network,
        "Network mismatch",
    )

    require(
        old.fishing == new.fishing,
        "Fishing mismatch",
    )

    require(
        old.sessions == new.sessions,
        "Session mismatch",
    )

    require(
        old.hourly_actions == new.hourly_actions,
        "Hourly action mismatch",
    )

    require(
        old.cooldown_ready_at_end
        == new.cooldown_ready_at_end,
        "Cooldown mismatch",
    )

    require(
        old.pending_network_events
        == new.pending_network_events,
        "Pending event mismatch",
    )

    require(
        old.events_complete
        and new.events_complete,
        "Incomplete events",
    )

    require(
        asdict(old.collector)
        == asdict(new.collector),
        "Original collector mismatch",
    )

    temporal = new.collector.temporal

    require(
        temporal.conservation_valid,
        "Temporal conservation mismatch",
    )

    require(
        temporal.normal_count
        == old.total_operations,
        "Temporal operation mismatch",
    )

    require(
        temporal.order.transport.request_count
        == old.total_requests,
        "Temporal request mismatch",
    )

    require(
        temporal.order.transport.rejected_count
        == old.collector.rejected_requests,
        "Temporal rejection mismatch",
    )

    require(
        temporal.order.transport.retry_count
        == old.collector.retry_requests,
        "Temporal retry mismatch",
    )

    require(
        temporal.order.transport.parallel_count
        == old.collector.parallel_requests,
        "Temporal parallel mismatch",
    )

    require(
        temporal.hourly_actions
        == old.collector.behavior.hourly_actions,
        "Temporal hourly mismatch",
    )

    require(
        temporal.transitions
        == old.collector.behavior.transition_counts,
        "Temporal transition mismatch",
    )

    require(
        temporal.order.normal.action_counts
        == old.collector.behavior.action_counts,
        "Temporal action mismatch",
    )


def compare_features(old, new):

    old_features = extract_a9_features(old)
    new_features = extract_a9_features(new)

    require(
        len(old_features.behavior) == 57,
        "Behavior schema mismatch",
    )

    require(
        len(old_features.context) == 32,
        "Context schema mismatch",
    )

    require(
        len(old_features.asset) == 58,
        "Asset schema mismatch",
    )

    require(
        old_features.behavior
        == new_features.behavior,
        "Behavior feature mismatch",
    )

    require(
        old_features.context
        == new_features.context,
        "Context feature mismatch",
    )

    require(
        old_features.asset
        == new_features.asset,
        "Asset feature mismatch",
    )


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    totals = Counter()

    baseline_times = []
    temporal_times = []
    memory_sizes = []

    mimic_observations = {}

    for profile in PROFILES:

        for seed in SEEDS:

            old, old_rng, old_time = run_player(
                profile,
                seed,
                SafeStreamingCollector,
            )

            new, new_rng, new_time = run_player(
                profile,
                seed,
                TemporalStreamingCollector,
            )

            repeat, repeat_rng, repeat_time = run_player(
                profile,
                seed,
                TemporalStreamingCollector,
            )

            require(
                len(old) == len(new) == len(repeat) == 7,
                "Day count mismatch",
            )

            require(
                old_rng == new_rng == repeat_rng,
                "Random state mismatch",
            )

            compare_features(old, new)
            compare_features(new, repeat)

            for old_day, new_day, repeat_day in zip(
                old, new, repeat
            ):

                compare_day(old_day, new_day)
                compare_day(old_day, repeat_day)

                require(
                    new_day.collector.temporal
                    == repeat_day.collector.temporal,
                    "Temporal reproducibility mismatch",
                )

                totals["days"] += 1

                totals["events"] += (
                    new_day.total_events
                )

                totals["requests"] += (
                    new_day.total_requests
                )

                totals["operations"] += (
                    new_day.total_operations
                )

                memory_sizes.append(
                    deep_size(
                        new_day.collector.temporal
                    )
                )

            if profile.model_id in (
                "P02", "B07", "P14", "B16"
            ):

                mimic_observations[
                    (profile.model_id, seed)
                ] = tuple(
                    day.collector.temporal
                    for day in new
                )

            baseline_times.append(old_time)
            temporal_times.append(new_time)

            totals["players"] += 1

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"baseline={old_time:.3f}s "
                f"temporal={new_time:.3f}s "
                f"repeat={repeat_time:.3f}s",
                flush=True,
            )

    for seed in SEEDS:

        for player, bot in (
            ("P02", "B07"),
            ("P14", "B16"),
        ):

            require(
                mimic_observations[(player, seed)]
                == mimic_observations[(bot, seed)],
                f"Mimic mismatch: {player}/{bot}",
            )

            print(
                f"[PASS] Exact mimic "
                f"{player}/{bot} seed={seed}"
            )

    require(
        totals["players"] == 72,
        "Player count mismatch",
    )

    require(
        totals["days"] == 504,
        "Observation day count mismatch",
    )

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Final fingerprint mismatch",
    )

    baseline_total = sum(baseline_times)
    temporal_total = sum(temporal_times)

    print("\n========== EQUIVALENCE SUMMARY ==========")

    print("Existing behavior features: 57/57")
    print("Existing context features: 32/32")
    print("Existing asset features: 58/58")
    print("Existing collector: EXACT MATCH")
    print("Random state: EXACT MATCH")
    print("Temporal reproducibility: EXACT MATCH")
    print("Exact mimic checks: 4/4")

    for key, value in totals.items():
        print(f"{key}: {value:,}")

    print(
        f"Total simulation runs: "
        f"{totals['players'] * 3:,}"
    )

    print(
        f"Total simulated days: "
        f"{totals['days'] * 3:,}"
    )

    print(
        f"Total processed events: "
        f"{totals['events'] * 3:,}"
    )

    print("\n========== PERFORMANCE ==========")

    print(
        f"Baseline total: "
        f"{baseline_total:.3f}s"
    )

    print(
        f"Temporal total: "
        f"{temporal_total:.3f}s"
    )

    print(
        f"Runtime multiplier: "
        f"{temporal_total / baseline_total:.4f}x"
    )

    print(
        f"Runtime overhead: "
        f"{(temporal_total / baseline_total - 1) * 100:.2f}%"
    )

    print(
        f"Median temporal memory/day: "
        f"{median(memory_sizes) / 1024:.2f} KiB"
    )

    print(
        f"Maximum temporal memory/day: "
        f"{max(memory_sizes) / 1024:.2f} KiB"
    )

    print(
        f"Mean temporal memory/day: "
        f"{sum(memory_sizes) / len(memory_sizes) / 1024:.2f} KiB"
    )

    print(
        f"Total elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print(
        "\nALL TEMPORAL EQUIVALENCE CHECKS PASSED"
    )


if __name__ == "__main__":
    main()
