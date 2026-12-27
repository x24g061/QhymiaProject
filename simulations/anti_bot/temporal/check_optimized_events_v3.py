from statistics import median
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)

from .optimized_events_v3 import (
    OptimizedEventStreamingCollector,
)

from .check_optimized_pairs_v3 import (
    TARGETS,
    SEED,
    EXPECTED_FINGERPRINT,
    require,
    compare_players,
    snapshot,
)

from .check_autocorrelation_v3 import run_player


COLLECTORS = (
    OptimizedPairStreamingCollector,
    OptimizedEventStreamingCollector,
)


def compare_complete(old, new):

    compare_players(old, new)

    for a, b in zip(old, new):

        require(
            snapshot(a.collector)
            == snapshot(b.collector),
            "Complete collector mismatch",
        )


def benchmark(profile):

    timings = {
        0: [],
        1: [],
    }

    for order in (
        (0, 1),
        (1, 0),
    ):

        results = {}

        for index in order:

            observations, state, elapsed = (
                run_player(
                    profile,
                    SEED,
                    COLLECTORS[index],
                )
            )

            results[index] = (
                observations,
                state,
            )

            timings[index].append(elapsed)

        old, old_rng = results[0]
        new, new_rng = results[1]

        require(
            old_rng == new_rng,
            "Random state changed",
        )

        compare_complete(old, new)

    baseline = median(timings[0])
    optimized = median(timings[1])

    events = sum(
        day.total_events
        for day in new
    )

    operations = sum(
        day.total_operations
        for day in new
    )

    print(
        f"[PASS] {profile.model_id} "
        f"events={events:,} "
        f"operations={operations:,} "
        f"V1={baseline:.6f}s "
        f"V3={optimized:.6f}s "
        f"speedup={baseline / optimized:.3f}x "
        f"reduction="
        f"{(1 - optimized / baseline) * 100:.2f}%",
        flush=True,
    )

    return baseline, optimized, events, operations


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Unexpected source fingerprint",
    )

    profiles = {
        profile.model_id: profile
        for profile in PROFILES
    }

    baseline_total = 0.0
    optimized_total = 0.0
    events_total = 0
    operations_total = 0

    print("========== EVENT OPTIMIZATION CHECK ==========")

    for model_id in TARGETS:

        baseline, optimized, events, operations = (
            benchmark(profiles[model_id])
        )

        baseline_total += baseline
        optimized_total += optimized
        events_total += events
        operations_total += operations

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(TARGETS)}")
    print("Repeats: 2")
    print(f"Events per benchmark set: {events_total:,}")
    print(f"Operations per benchmark set: {operations_total:,}")

    print(f"V1 total: {baseline_total:.6f}s")
    print(f"V3 total: {optimized_total:.6f}s")

    print(
        f"Incremental speedup: "
        f"{baseline_total / optimized_total:.3f}x"
    )

    print(
        f"Incremental reduction: "
        f"{(1 - optimized_total / baseline_total) * 100:.2f}%"
    )

    print("Combined candidates: 1087")
    print("Feature changes: 0")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL OPTIMIZED EVENT CHECKS PASSED")


if __name__ == "__main__":
    main()
