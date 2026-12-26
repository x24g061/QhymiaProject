from math import isclose
from types import SimpleNamespace
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .order_v3 import ACTIONS

from .transition_v3 import (
    TransitionStatistics,
    TransitionStreamingCollector,
)

from .transition_features_v3 import (
    extract_transition_features,
)

from .session_features_v3 import (
    extract_session_features,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    combined_features,
    snapshot,
)

from .check_transition_v3 import check_day

from .check_autocorrelation_v3 import run_player


SEEDS = (127, 939)


def make_observations(days):

    observations = []

    for index, events in enumerate(days):

        stats = TransitionStatistics()

        for timestamp, action in events:
            stats.consume(timestamp, action)

        observations.append(
            SimpleNamespace(
                day=index,
                events_complete=True,
                collector=SimpleNamespace(
                    action_transitions=stats
                ),
            )
        )

    return observations


def unit_checks():

    empty = make_observations([[] for _ in range(7)])

    features, context = extract_transition_features(empty)

    require(
        all(v is None for v in features.values()),
        "Idle feature mismatch",
    )

    require(
        all(v == 0 for v in context.values()),
        "Idle context mismatch",
    )

    print("[PASS] Completely idle player")

    single = make_observations([[(0, "arena")]])

    features, context = extract_transition_features(single)

    require(
        all(v is None for v in features.values()),
        "Insufficient sample mismatch",
    )

    print("[PASS] Insufficient observations")

    constant = make_observations([
        [
            (i * 20, "exploration")
            for i in range(100)
        ]
        for _ in range(7)
    ])

    features, context = extract_transition_features(constant)

    for order in range(1, 6):

        prefix = f"transition_raw_n{order}"

        require(
            features[f"{prefix}_entropy"] == 0,
            "Constant entropy mismatch",
        )

        require(
            features[f"{prefix}_dominant_fraction"] == 1,
            "Constant dominance mismatch",
        )

        require(
            features[f"{prefix}_collision_probability"] == 1,
            "Constant collision mismatch",
        )

        require(
            features[f"{prefix}_daily_entropy_stddev"] == 0,
            "Constant daily variation mismatch",
        )

    require(
        context["transition_raw_n5_samples"] == 7 * 96,
        "Daily sample count mismatch",
    )

    print("[PASS] Constant action sequence")

    cycle = make_observations([
        [
            (i * 20, ACTIONS[i % 4])
            for i in range(400)
        ]
        for _ in range(7)
    ])

    features, context = extract_transition_features(cycle)

    require(
        isclose(
            features["transition_raw_n1_entropy"],
            2.0,
        ),
        "Uniform action entropy mismatch",
    )

    for order in range(2, 6):

        require(
            isclose(
                features[
                    f"transition_raw_n{order}_conditional_entropy"
                ],
                0.0,
                abs_tol=1e-12,
            ),
            "Conditional entropy mismatch",
        )

    print("[PASS] Deterministic four-action cycle")

    rests = make_observations([
        [
            (i * 1000 + j * 10, ACTIONS[j % 4])
            for i in range(50)
            for j in range(5)
        ]
        for _ in range(7)
    ])

    features, context = extract_transition_features(rests)

    require(
        context["transition_rest_300_segments"] == 350,
        "Rest segment count mismatch",
    )

    require(
        context["transition_rest_300_n5_samples"] == 350,
        "Rest-filtered sample mismatch",
    )

    require(
        context["transition_raw_n5_samples"] == 7 * 246,
        "Raw sample mismatch",
    )

    require(
        features[
            "transition_rest_300_n5_dominant_fraction"
        ] == 1,
        "Filtered dominance mismatch",
    )

    print("[PASS] Rest-filtered sequences")

    variation = make_observations([
        [
            (
                i * 20,
                "arena" if day % 2 == 0
                else ACTIONS[i % 4],
            )
            for i in range(100)
        ]
        for day in range(7)
    ])

    features, context = extract_transition_features(variation)

    require(
        features[
            "transition_raw_n1_daily_entropy_stddev"
        ] > 0,
        "Daily variation not detected",
    )

    print("[PASS] Daily behavioral variation")

    for mode in ("missing", "duplicate", "incomplete"):

        observations = make_observations([
            [(0, "arena")],
            [(0, "market")],
        ])

        if mode == "missing":
            observations[1].day = 2

        elif mode == "duplicate":
            observations[1].day = 0

        else:
            observations[1].events_complete = False

        try:
            extract_transition_features(observations)

        except ValueError:
            print(f"[PASS] Invalid input: {mode}")

        else:
            raise AssertionError(
                f"Invalid input accepted: {mode}"
            )


def existing_features(observations):

    existing = combined_features(observations)

    session_features, session_context = (
        extract_session_features(observations)
    )

    result = {
        **existing,
        **session_features,
        **session_context,
    }

    require(
        len(result) == 1277,
        "Existing feature count mismatch",
    )

    return result


def main():

    started = perf_counter()

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("========== UNIT CHECKS ==========")

    unit_checks()

    print("\n========== MODEL CHECKS ==========")

    results = {}

    players = 0
    events = 0
    operations = 0
    missing = 0

    simulation_time = 0.0
    extraction_time = 0.0

    for profile in PROFILES:

        for seed in SEEDS:

            observations, state, elapsed = run_player(
                profile,
                seed,
                TransitionStreamingCollector,
            )

            simulation_time += elapsed

            for day in observations:
                check_day(day)

            before = existing_features(observations)

            collector_before = [
                snapshot(vars(day.collector))
                for day in observations
            ]

            extraction_started = perf_counter()

            features, context = (
                extract_transition_features(observations)
            )

            extraction_time += (
                perf_counter() - extraction_started
            )

            require(
                len(features) == 183,
                "Feature count mismatch",
            )

            require(
                len(context) == 44,
                "Context count mismatch",
            )

            require(
                before == existing_features(observations),
                "Existing features changed",
            )

            require(
                collector_before == [
                    snapshot(vars(day.collector))
                    for day in observations
                ],
                "Observation mutation",
            )

            require(
                (features, context)
                == extract_transition_features(observations),
                "Non-deterministic extraction",
            )

            combined = {
                **before,
                **features,
                **context,
            }

            require(
                len(combined) == 1504,
                "Combined candidate count mismatch",
            )

            player_operations = sum(
                day.collector.action_transitions.count
                for day in observations
            )

            require(
                context["transition_raw_n1_samples"]
                == player_operations,
                "Operation conservation failure",
            )

            results[(profile.model_id, seed)] = (
                features,
                context,
            )

            player_missing = sum(
                value is None
                for value in features.values()
            )

            missing += player_missing
            operations += player_operations

            events += sum(
                day.total_events
                for day in observations
            )

            players += 1

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"operations={player_operations:,} "
                f"missing={player_missing}/183 "
                f"runtime={elapsed:.4f}s",
                flush=True,
            )

            del observations, collector_before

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
                f"[PASS] Mimic {player}/{bot} "
                f"seed={seed}"
            )

    require(players == 72, "Player count mismatch")

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Players: {players}")
    print(f"Observation days: {players * 7}")
    print(f"Events: {events:,}")
    print(f"Normal operations: {operations:,}")

    print("Transition features: 183")
    print("Transition context: 44")
    print("Existing candidates: 1277")
    print("Combined candidates: 1504")

    print(
        f"Missing feature values: "
        f"{missing:,}/{players * 183:,}"
    )

    print(
        f"Feature availability: "
        f"{(1 - missing / (players * 183)) * 100:.2f}%"
    )

    print(f"Simulation runtime: {simulation_time:.6f}s")
    print(f"Extraction runtime: {extraction_time:.6f}s")
    print(f"Mimic checks: {mimic_checks}/4")

    print("Existing feature changes: 0")
    print("Observation mutations: 0")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL TRANSITION FEATURE CHECKS PASSED")


if __name__ == "__main__":
    main()
