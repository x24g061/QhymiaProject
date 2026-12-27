from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .repetition_v3 import (
    RepetitionStreamingCollector,
)

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    compare_players,
    combined_features,
    snapshot,
)

from .check_autocorrelation_v3 import run_player


SEEDS = (127, 939)


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Unexpected source fingerprint",
    )

    require(
        len(PROFILES) == 36,
        "Unexpected model count",
    )

    baseline_total = 0.0
    optimized_total = 0.0

    total_players = 0
    total_days = 0
    total_events = 0
    total_requests = 0
    total_operations = 0

    feature_results = {}

    print("========== FULL EQUIVALENCE CHECK ==========")

    for profile in PROFILES:

        for seed in SEEDS:

            if total_players % 2 == 0:

                old, old_rng, old_time = run_player(
                    profile,
                    seed,
                    RepetitionStreamingCollector,
                )

                new, new_rng, new_time = run_player(
                    profile,
                    seed,
                    OptimizedPairStreamingCollector,
                )

            else:

                new, new_rng, new_time = run_player(
                    profile,
                    seed,
                    OptimizedPairStreamingCollector,
                )

                old, old_rng, old_time = run_player(
                    profile,
                    seed,
                    RepetitionStreamingCollector,
                )

            require(
                old_rng == new_rng,
                "Random state changed",
            )

            compare_players(old, new)

            for a, b in zip(old, new):

                require(
                    snapshot(vars(a.collector))
                    == snapshot(vars(b.collector)),
                    "Collector state changed",
                )

            features = combined_features(new)

            require(
                len(features) == 1087,
                "Feature count changed",
            )

            feature_results[
                (profile.model_id, seed)
            ] = features

            events = sum(
                day.total_events for day in new
            )

            requests = sum(
                day.total_requests for day in new
            )

            operations = sum(
                day.total_operations for day in new
            )

            total_players += 1
            total_days += len(new)
            total_events += events
            total_requests += requests
            total_operations += operations

            baseline_total += old_time
            optimized_total += new_time

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"events={events:,} "
                f"operations={operations:,} "
                f"V0={old_time:.6f}s "
                f"V1={new_time:.6f}s "
                f"speedup={old_time / new_time:.3f}x",
                flush=True,
            )

            del old, new

    print("\n========== MIMIC CHECK ==========")

    mimic_checks = 0

    for player, bot in (
        ("P02", "B07"),
        ("P14", "B16"),
    ):

        for seed in SEEDS:

            require(
                feature_results[(player, seed)]
                == feature_results[(bot, seed)],
                f"Mimic mismatch: {player}/{bot}",
            )

            mimic_checks += 1

            print(
                f"[PASS] {player}/{bot} seed={seed}"
            )

    require(
        total_players == 72,
        "Player count mismatch",
    )

    require(
        total_days == 504,
        "Observation day mismatch",
    )

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Paired players: {total_players}")
    print(f"Observation days: {total_days}")
    print(f"Total simulation runs: {total_players * 2}")

    print(f"Events per version: {total_events:,}")
    print(f"Requests per version: {total_requests:,}")
    print(f"Operations per version: {total_operations:,}")

    print(f"Total processed events: {total_events * 2:,}")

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

    print(f"Mimic checks: {mimic_checks}/4")
    print("Combined candidates: 1087")
    print("Feature changes: 0")
    print("Random state changes: 0")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL FULL OPTIMIZATION CHECKS PASSED")


if __name__ == "__main__":
    main()
