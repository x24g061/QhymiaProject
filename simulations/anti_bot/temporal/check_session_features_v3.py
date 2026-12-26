from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .session_v3 import SessionStreamingCollector

from .session_features_v3 import (
    extract_session_features,
)

from .session_cross_day_v3 import merge_session_days

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    combined_features,
    compare_players,
    snapshot,
)

from .check_session_cross_day_v3 import (
    make_observations,
)

from .check_autocorrelation_v3 import run_player


SEEDS = (127, 939)


def unit_checks():

    empty = make_observations([
        [], [], [], [], [], [], [],
    ])

    features, context = (
        extract_session_features(empty)
    )

    require(
        all(v is None for v in features.values()),
        "Idle feature mismatch",
    )

    require(
        all(v == 0 for v in context.values()),
        "Idle context mismatch",
    )

    print("[PASS] Completely idle player")

    single = make_observations([
        [(0, "arena")],
    ])

    features, context = (
        extract_session_features(single)
    )

    require(
        all(v is None for v in features.values()),
        "Insufficient observation mismatch",
    )

    print("[PASS] Insufficient observations")

    continuous = make_observations([
        [
            (timestamp, "exploration")
            for timestamp in range(0, 86400, 20)
        ]
        for _ in range(7)
    ])

    features, context = (
        extract_session_features(continuous)
    )

    for threshold in (
        60, 300, 900, 1800, 3600,
    ):

        prefix = f"session_{threshold}"

        require(
            context[f"{prefix}_sessions"] == 1,
            "Continuous session split",
        )

        require(
            features[
                f"{prefix}_longest_seconds"
            ] == 7 * 86400 - 20,
            "Continuous duration mismatch",
        )

        require(
            features[
                f"{prefix}_boundary_connection_fraction"
            ] == 1.0,
            "Boundary connection mismatch",
        )

        require(
            features[
                f"{prefix}_mean_rest_seconds"
            ] is None,
            "Unexpected rest feature",
        )

    print("[PASS] Seven-day continuous activity")

    regular = make_observations([
        [
            (start + offset, "arena")
            for start in range(0, 60000, 6000)
            for offset in range(0, 600, 20)
        ]
        for _ in range(7)
    ])

    features, context = (
        extract_session_features(regular)
    )

    require(
        features[
            "session_300_daily_duration_stddev"
        ] == 0,
        "Regular duration mismatch",
    )

    require(
        features[
            "session_300_same_resume_fraction"
        ] == 1,
        "Resume transition mismatch",
    )

    require(
        features[
            "session_300_resume_arena_fraction"
        ] == 1,
        "Resume action mismatch",
    )

    print("[PASS] Regular sessions and rests")


def main():

    started = perf_counter()

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    unit_checks()

    total_events = 0
    total_players = 0
    total_operations = 0

    missing = 0

    baseline_time = 0.0
    session_time = 0.0
    extraction_time = 0.0

    results = {}

    print("\n========== MODEL CHECKS ==========")

    for profile in PROFILES:

        for seed in SEEDS:

            if total_players % 2 == 0:

                old, old_rng, old_time = run_player(
                    profile,
                    seed,
                    OptimizedPairStreamingCollector,
                )

                new, new_rng, new_time = run_player(
                    profile,
                    seed,
                    SessionStreamingCollector,
                )

            else:

                new, new_rng, new_time = run_player(
                    profile,
                    seed,
                    SessionStreamingCollector,
                )

                old, old_rng, old_time = run_player(
                    profile,
                    seed,
                    OptimizedPairStreamingCollector,
                )

            require(
                old_rng == new_rng,
                "Random state changed",
            )

            compare_players(old, new)

            existing = combined_features(new)

            require(
                existing == combined_features(old),
                "Existing features changed",
            )

            for a, b in zip(old, new):

                state = {
                    key: value
                    for key, value
                    in vars(b.collector).items()
                    if key != "observed_sessions"
                }

                require(
                    snapshot(vars(a.collector))
                    == snapshot(state),
                    "Existing collector state changed",
                )

                require(
                    b.collector.observed_sessions
                    .conservation_valid,
                    "Session conservation failure",
                )

            before = [
                snapshot(
                    day.collector.observed_sessions
                )
                for day in new
            ]

            extraction_started = perf_counter()

            features, context = (
                extract_session_features(new)
            )

            extraction_time += (
                perf_counter() - extraction_started
            )

            require(
                before == [
                    snapshot(
                        day.collector.observed_sessions
                    )
                    for day in new
                ],
                "Extraction mutated observations",
            )

            require(
                (features, context)
                == extract_session_features(new),
                "Extraction is not deterministic",
            )

            require(
                len(features) == 150,
                "Feature count mismatch",
            )

            require(
                len(context) == 40,
                "Context count mismatch",
            )

            combined = {
                **existing,
                **features,
                **context,
            }

            require(
                len(combined) == 1277,
                "Combined candidate count mismatch",
            )

            results[
                (profile.model_id, seed)
            ] = (features, context)

            summaries = merge_session_days(new)

            operations = summaries[300].operations

            total_operations += operations

            total_events += sum(
                day.total_events
                for day in new
            )

            total_players += 1

            baseline_time += old_time
            session_time += new_time

            player_missing = sum(
                value is None
                for value in features.values()
            )

            missing += player_missing

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"operations={operations:,} "
                f"missing={player_missing}/150 "
                f"V1={old_time:.4f}s "
                f"session={new_time:.4f}s",
                flush=True,
            )

            del old, new

    mimic_checks = 0

    for player, bot in (
        ("P02", "B07"),
        ("P14", "B16"),
    ):

        for seed in SEEDS:

            require(
                results[(player, seed)]
                == results[(bot, seed)],
                "Mimic equivalence failure",
            )

            mimic_checks += 1

            print(
                f"[PASS] Mimic: "
                f"{player}/{bot} seed={seed}"
            )

    require(
        total_players == 72,
        "Player count mismatch",
    )

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Players: {total_players}")
    print(f"Observation days: {total_players * 7}")
    print(f"Events per version: {total_events:,}")
    print(f"Operations: {total_operations:,}")

    print(f"Baseline runtime: {baseline_time:.6f}s")
    print(f"Session runtime: {session_time:.6f}s")
    print(f"Extraction runtime: {extraction_time:.6f}s")

    print(
        f"Runtime overhead: "
        f"{(session_time / baseline_time - 1) * 100:.2f}%"
    )

    print("Session features: 150")
    print("Session context: 40")
    print("Combined candidates: 1277")

    print(
        f"Missing feature values: "
        f"{missing:,}/{total_players * 150:,}"
    )

    print(f"Mimic checks: {mimic_checks}/4")
    print("Existing feature changes: 0")
    print("Random state changes: 0")
    print("Observation mutations: 0")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL SESSION FEATURE CHECKS PASSED")


if __name__ == "__main__":
    main()
