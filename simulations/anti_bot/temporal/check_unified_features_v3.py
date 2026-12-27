from time import perf_counter

from ..dataset_v3 import PROFILES, source_fingerprint

from .unified_features_v3 import (
    BEHAVIOR_COUNT,
    CONTEXT_COUNT,
    ASSET_COUNT,
    TOTAL_COUNT,
    merge_unique,
    validate_values,
    extract_unified_features,
)

from .transition_v3 import TransitionStreamingCollector

from .personal_daily_v3 import extract_daily_history
from .personal_features_v3 import extract_personal_features
from .change_features_v3 import extract_change_features

from .check_personal_features_v3 import full_existing
from .check_autocorrelation_v3 import run_player

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    snapshot,
)


def unit_checks():

    checks = (
        (
            "Empty observation rejected",
            lambda: extract_unified_features(()),
        ),
        (
            "Duplicate field rejected",
            lambda: merge_unique(
                {"x": 1}, {"x": 2}, 1, "test"
            ),
        ),
        (
            "Incorrect field count rejected",
            lambda: merge_unique(
                {}, {"x": 1}, 2, "test"
            ),
        ),
        (
            "NaN rejected",
            lambda: validate_values(
                {"x": float("nan")}, "test"
            ),
        ),
        (
            "Infinity rejected",
            lambda: validate_values(
                {"x": float("inf")}, "test"
            ),
        ),
        (
            "String rejected",
            lambda: validate_values(
                {"x": "1"}, "test"
            ),
        ),
        (
            "Boolean rejected",
            lambda: validate_values(
                {"x": True}, "test"
            ),
        ),
    )

    for name, check in checks:

        try:
            check()

        except ValueError:
            print(f"[PASS] {name}")

        else:
            raise AssertionError(name)

    validate_values(
        {
            "missing": None,
            "zero": 0,
            "positive": 1.5,
            "negative_correlation": -0.5,
        },
        "test",
    )

    print("[PASS] Valid numeric and missing values")
    print("Unit checks passed: 8")


def legacy_features(observations):

    existing = full_existing(observations)

    history = extract_daily_history(observations)

    personal, personal_context = (
        extract_personal_features(history)
    )

    changes, change_context = (
        extract_change_features(history)
    )

    result = {}

    for values in (
        existing,
        personal,
        personal_context,
        changes,
        change_context,
    ):

        require(
            not (result.keys() & values.keys()),
            "Legacy field overlap",
        )

        result.update(values)

    require(
        len(result) == TOTAL_COUNT,
        "Legacy field count mismatch",
    )

    return result


def main():

    started = perf_counter()

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Original fingerprint changed",
    )

    unit_checks()

    schema = None
    results = {}

    total_days = 0
    total_events = 0
    total_operations = 0

    extraction_seconds = 0.0
    legacy_seconds = 0.0

    missing = {
        "behavior": 0,
        "context": 0,
        "asset": 0,
    }

    for profile in PROFILES:

        observations, rng_state, simulation_seconds = (
            run_player(
                profile,
                20261226,
                TransitionStreamingCollector,
            )
        )

        before = [
            snapshot(vars(day.collector))
            for day in observations
        ]

        t0 = perf_counter()

        legacy = legacy_features(observations)

        legacy_seconds += perf_counter() - t0

        t0 = perf_counter()

        unified = extract_unified_features(observations)

        extraction_seconds += perf_counter() - t0

        require(
            len(unified.behavior) == BEHAVIOR_COUNT,
            "Behavior count mismatch",
        )

        require(
            len(unified.context) == CONTEXT_COUNT,
            "Context count mismatch",
        )

        require(
            len(unified.asset) == ASSET_COUNT,
            "Asset count mismatch",
        )

        require(
            unified.total_count == TOTAL_COUNT,
            "Total count mismatch",
        )

        require(
            unified.flatten() == legacy,
            "Legacy feature values changed",
        )

        current_schema = (
            frozenset(unified.behavior),
            frozenset(unified.context),
            frozenset(unified.asset),
        )

        if schema is None:
            schema = current_schema

        else:
            require(
                schema == current_schema,
                "Schema differs between models",
            )

        require(
            unified == extract_unified_features(observations),
            "Non-deterministic extraction",
        )

        require(
            before == [
                snapshot(vars(day.collector))
                for day in observations
            ],
            "Observation mutation",
        )

        for category in missing:

            values = getattr(unified, category)

            missing[category] += sum(
                value is None
                for value in values.values()
            )

        results[profile.model_id] = unified

        total_days += len(observations)

        total_events += sum(
            day.total_events for day in observations
        )

        total_operations += sum(
            day.total_operations for day in observations
        )

        print(
            f"[PASS] {profile.model_id} "
            f"fields={unified.total_count} "
            f"behavior_available="
            f"{sum(v is not None for v in unified.behavior.values())}"
            f"/{BEHAVIOR_COUNT}",
            flush=True,
        )

        del observations, before

    require(len(results) == 36, "Model count mismatch")

    for normal, bot in (
        ("P02", "B07"),
        ("P14", "B16"),
    ):

        require(
            results[normal] == results[bot],
            f"Exact mimic mismatch: {normal}/{bot}",
        )

        print(f"[PASS] Exact mimic: {normal}/{bot}")

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Final fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(results)}")
    print(f"Observation days: {total_days}")
    print(f"Operations: {total_operations:,}")
    print(f"Events: {total_events:,}")

    print(f"Behavior fields: {BEHAVIOR_COUNT}")
    print(f"Context fields: {CONTEXT_COUNT}")
    print(f"Asset fields: {ASSET_COUNT}")
    print(f"Total fields: {TOTAL_COUNT}")

    for category, count in (
        ("behavior", BEHAVIOR_COUNT),
        ("context", CONTEXT_COUNT),
        ("asset", ASSET_COUNT),
    ):

        total = count * len(results)
        available = total - missing[category]

        print(
            f"{category} availability: "
            f"{available}/{total} "
            f"({available / total * 100:.2f}%)"
        )

    print(f"Legacy extraction: {legacy_seconds:.6f}s")
    print(f"Unified extraction: {extraction_seconds:.6f}s")

    print("Legacy feature differences: 0")
    print("Duplicate fields: 0")
    print("Observation mutations: 0")
    print("Exact mimic checks: 2/2 PASS")
    print("Original source fingerprint: PASS")
    print("Existing dataset changes: 0")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL UNIFIED FEATURE CHECKS PASSED")


if __name__ == "__main__":
    main()
