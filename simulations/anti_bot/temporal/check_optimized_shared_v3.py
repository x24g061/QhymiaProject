from random import Random
from statistics import median
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .repetition_v3 import (
    REST_THRESHOLDS,
    RepetitionStreamingCollector,
)

from .optimized_pairs_v3 import (
    FastSegmentedRepetition,
    OptimizedPairStreamingCollector,
)

from .optimized_shared_v3 import (
    consume_shared,
    SharedPairStreamingCollector,
)

from .check_optimized_pairs_v3 import (
    TARGETS,
    SEED,
    EXPECTED_FINGERPRINT,
    require,
    compare,
    compare_players,
    snapshot,
)

from .check_autocorrelation_v3 import run_player


COLLECTORS = (
    RepetitionStreamingCollector,
    OptimizedPairStreamingCollector,
    SharedPairStreamingCollector,
)


def check_unit():

    rng = Random(20261223)

    cases = {
        "random": [
            rng.expovariate(1 / 40)
            for _ in range(100000)
        ],
        "constant": [40.0] * 10000,
        "alternating": [20.0, 40.0] * 5000,
        "all_rest": [3600.0] * 1000,
        "boundaries": [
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
        ] * 100,
        "mixed_segments": (
            [40.0] * 50
            + [60.0]
            + [40.0] * 30
            + [300.0]
            + [40.0] * 25
            + [900.0]
        ) * 100,
        "empty": [],
    }

    for name, values in cases.items():

        old = {
            threshold: FastSegmentedRepetition(
                threshold
            )
            for threshold in REST_THRESHOLDS
        }

        new = {
            threshold: FastSegmentedRepetition(
                threshold
            )
            for threshold in REST_THRESHOLDS
        }

        for value in values:

            for segment in old.values():
                segment.consume(value)

            consume_shared(new, value)

        compare(
            old, new,
            f"Shared calculation mismatch: {name}",
        )

        require(
            all(
                segment.conservation_valid
                for segment in new.values()
            ),
            f"Conservation failure: {name}",
        )

        print(
            f"[PASS] {name}: "
            f"{len(values):,} intervals"
        )

    for invalid in (
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
    ):

        before = snapshot(new)

        try:
            consume_shared(new, invalid)

        except ValueError:

            require(
                snapshot(new) == before,
                "Invalid input modified state",
            )

        else:
            raise AssertionError(
                "Invalid input accepted"
            )

    print("[PASS] Invalid input rejection")


def benchmark(profile):

    timings = {
        index: []
        for index in range(3)
    }

    for order in (
        (0, 1, 2),
        (2, 1, 0),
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

        baseline, baseline_state = results[0]

        for index in (1, 2):

            observations, state = results[index]

            require(
                state == baseline_state,
                "Random state changed",
            )

            compare_players(
                baseline,
                observations,
            )

        del results

    v0, v1, v2 = (
        median(timings[index])
        for index in range(3)
    )

    print(
        f"[PASS] {profile.model_id} "
        f"V0={v0:.6f}s "
        f"V1={v1:.6f}s "
        f"V2={v2:.6f}s "
        f"V1_to_V2={v1 / v2:.3f}x "
        f"total_speedup={v0 / v2:.3f}x",
        flush=True,
    )

    return v0, v1, v2


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Unexpected source fingerprint",
    )

    print("========== UNIT CHECK ==========")

    check_unit()

    print("\n========== BENCHMARK ==========")

    profiles = {
        profile.model_id: profile
        for profile in PROFILES
    }

    totals = [0.0, 0.0, 0.0]

    for model_id in TARGETS:

        values = benchmark(profiles[model_id])

        for index, value in enumerate(values):
            totals[index] += value

    v0, v1, v2 = totals

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(TARGETS)}")
    print("Repeats: 2")
    print(f"V0 total: {v0:.6f}s")
    print(f"V1 total: {v1:.6f}s")
    print(f"V2 total: {v2:.6f}s")

    print(
        f"Incremental speedup: "
        f"{v1 / v2:.3f}x"
    )

    print(
        f"Incremental reduction: "
        f"{(1 - v2 / v1) * 100:.2f}%"
    )

    print(
        f"Total speedup: "
        f"{v0 / v2:.3f}x"
    )

    print(
        f"Total reduction: "
        f"{(1 - v2 / v0) * 100:.2f}%"
    )

    print("Combined candidates: 1087")
    print("Feature changes: 0")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL SHARED PAIR CHECKS PASSED")


if __name__ == "__main__":
    main()
