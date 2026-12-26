from dataclasses import fields, is_dataclass
from random import Random
from time import perf_counter
from statistics import median
from collections import deque

from ..dataset_v3 import PROFILES, source_fingerprint
from ..features_a9 import extract_a9_features

from .autocorrelation_v3 import (
    PairStatistics,
    LagStatistics,
)

from .repetition_v3 import (
    REST_THRESHOLDS,
    TOLERANCES,
    RepetitionPair,
    SegmentedRepetition,
    RepetitionStreamingCollector,
)

from .optimized_pairs_v3 import (
    FastPairStatistics,
    FastLagStatistics,
    FastRepetitionPair,
    FastSegmentedRepetition,
    OptimizedPairStreamingCollector,
)

from .distribution_v3 import (
    extract_distribution_features,
)

from .periodicity_v3 import (
    extract_periodicity_features,
)

from .check_autocorrelation_v3 import run_player


TARGETS = (
    "P02", "P13", "P14", "P20",
    "B01", "B02", "B03", "B09",
)

SEED = 939
REPEATS = 2

EXPECTED_FINGERPRINT = (
    "076ce4c85f203da2d435f2d1076cc86e"
    "8029e387732eb755d44673165afc8e9e"
)


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def snapshot(value):

    if is_dataclass(value):

        return {
            field.name: snapshot(
                getattr(value, field.name)
            )
            for field in fields(value)
        }

    if isinstance(value, dict):

        return {
            key: snapshot(item)
            for key, item in value.items()
        }

    if isinstance(value, deque):

        return (
            value.maxlen,
            tuple(snapshot(x) for x in value),
        )

    if isinstance(value, (tuple, list)):

        return tuple(
            snapshot(item)
            for item in value
        )

    return value


def compare(old, new, message):

    require(
        snapshot(old) == snapshot(new),
        message,
    )


def check_unit():

    rng = Random(20261223)

    values = [
        rng.expovariate(1 / 40)
        for _ in range(100000)
    ]

    boundaries = [
        0.0,
        0.01,
        0.1,
        0.5,
        1.0,
        59.999999,
        60.0,
        60.000001,
        299.999999,
        300.0,
        300.000001,
        899.999999,
        900.0,
        900.000001,
        3600.0,
    ]

    values.extend(boundaries * 10)

    old = LagStatistics()
    new = FastLagStatistics()

    for value in values:

        old.consume(value)
        new.consume(value)

    compare(
        old, new,
        "Raw autocorrelation mismatch",
    )

    require(
        new.conservation_valid,
        "Raw conservation failure",
    )

    print("[PASS] Raw autocorrelation exact match")

    for threshold in REST_THRESHOLDS:

        old = SegmentedRepetition(threshold)
        new = FastSegmentedRepetition(threshold)

        for value in values:

            old.consume(value)
            new.consume(value)

        compare(
            old, new,
            f"Threshold {threshold} mismatch",
        )

        require(
            new.conservation_valid,
            "Segment conservation failure",
        )

        print(
            f"[PASS] Threshold {threshold} exact match"
        )

    old = RepetitionPair()
    new = FastRepetitionPair()

    for tolerance in TOLERANCES:

        for delta in (-1e-12, 0, 1e-12):

            difference = tolerance + delta

            old.consume(0.0, difference)
            new.consume(0.0, difference)

            old.consume(difference, 0.0)
            new.consume(difference, 0.0)

    compare(old, new, "Tolerance mismatch")

    print("[PASS] Exact tolerance boundaries")

    for invalid in (
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
    ):

        for stats, args in (
            (FastPairStatistics(), (invalid, 1)),
            (FastPairStatistics(), (1, invalid)),
            (FastRepetitionPair(), (invalid, 1)),
            (FastRepetitionPair(), (1, invalid)),
            (FastLagStatistics(), (invalid,)),
            (FastSegmentedRepetition(300), (invalid,)),
        ):

            before = snapshot(stats)

            try:
                stats.consume(*args)

            except ValueError:

                require(
                    snapshot(stats) == before,
                    "Invalid input modified state",
                )

            else:
                raise AssertionError(
                    "Invalid input accepted"
                )

    print("[PASS] Invalid input rejection")
    print(f"Input intervals: {len(values):,}")


def combined_features(observations):

    old = extract_a9_features(observations)

    distribution, distribution_context = (
        extract_distribution_features(observations)
    )

    periodic, periodic_context = (
        extract_periodicity_features(observations)
    )

    combined = {}

    for values in (
        old.behavior,
        old.context,
        old.asset,
        distribution,
        distribution_context,
        periodic,
        periodic_context,
    ):

        require(
            not combined.keys() & values.keys(),
            "Duplicate feature name",
        )

        combined.update(values)

    require(
        len(combined) == 1087,
        "Feature count mismatch",
    )

    return combined


def compare_players(old, new):

    require(
        len(old) == len(new) == 7,
        "Day count mismatch",
    )

    require(
        combined_features(old)
        == combined_features(new),
        "Combined features changed",
    )

    for a, b in zip(old, new):

        for name in (
            "total_events",
            "total_requests",
            "total_operations",
            "rewards",
            "network",
            "fishing",
            "sessions",
            "hourly_actions",
            "cooldown_ready_at_end",
            "pending_network_events",
            "events_complete",
        ):

            require(
                getattr(a, name) == getattr(b, name),
                f"Simulation mismatch: {name}",
            )

        for name in (
            "temporal",
            "autocorrelation",
            "repetition",
        ):

            compare(
                getattr(a.collector, name),
                getattr(b.collector, name),
                f"Collector mismatch: {name}",
            )

            require(
                getattr(b.collector, name)
                .conservation_valid,
                f"Conservation failure: {name}",
            )


def benchmark(profile):

    old_times = []
    new_times = []

    for index in range(REPEATS):

        if index % 2 == 0:

            old, old_rng, old_time = run_player(
                profile,
                SEED,
                RepetitionStreamingCollector,
            )

            new, new_rng, new_time = run_player(
                profile,
                SEED,
                OptimizedPairStreamingCollector,
            )

        else:

            new, new_rng, new_time = run_player(
                profile,
                SEED,
                OptimizedPairStreamingCollector,
            )

            old, old_rng, old_time = run_player(
                profile,
                SEED,
                RepetitionStreamingCollector,
            )

        require(
            old_rng == new_rng,
            "Random state changed",
        )

        compare_players(old, new)

        old_times.append(old_time)
        new_times.append(new_time)

    baseline = median(old_times)
    optimized = median(new_times)

    events = sum(
        day.total_events for day in new
    )

    operations = sum(
        day.total_operations for day in new
    )

    print(
        f"[PASS] {profile.model_id} "
        f"events={events:,} "
        f"operations={operations:,} "
        f"baseline={baseline:.6f}s "
        f"optimized={optimized:.6f}s "
        f"speedup={baseline / optimized:.3f}x "
        f"reduction="
        f"{(1 - optimized / baseline) * 100:.2f}%",
        flush=True,
    )

    return baseline, optimized, events, operations


def main():

    started = perf_counter()

    fingerprint = source_fingerprint()

    require(
        fingerprint == EXPECTED_FINGERPRINT,
        "Unexpected source fingerprint",
    )

    print("========== UNIT CHECK ==========")

    check_unit()

    print("\n========== BENCHMARK ==========")

    profiles = {
        profile.model_id: profile
        for profile in PROFILES
    }

    baseline_total = 0.0
    optimized_total = 0.0
    events_total = 0
    operations_total = 0

    for model_id in TARGETS:

        baseline, optimized, events, operations = (
            benchmark(profiles[model_id])
        )

        baseline_total += baseline
        optimized_total += optimized
        events_total += events
        operations_total += operations

    require(
        source_fingerprint() == fingerprint,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(TARGETS)}")
    print(f"Repeats: {REPEATS}")
    print(f"Events per benchmark set: {events_total:,}")
    print(f"Operations per benchmark set: {operations_total:,}")

    print(f"Baseline total: {baseline_total:.6f}s")
    print(f"Optimized total: {optimized_total:.6f}s")

    print(
        f"Speedup: "
        f"{baseline_total / optimized_total:.3f}x"
    )

    print(
        f"Runtime reduction: "
        f"{(1 - optimized_total / baseline_total) * 100:.2f}%"
    )

    print("Combined candidates: 1087")
    print("Feature changes: 0")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL OPTIMIZED PAIR CHECKS PASSED")


if __name__ == "__main__":
    main()
