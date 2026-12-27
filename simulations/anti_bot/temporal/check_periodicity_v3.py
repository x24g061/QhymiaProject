from collections import Counter
from math import isclose
from types import SimpleNamespace
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from ..features_a9 import extract_a9_features

from .distribution_v3 import (
    extract_distribution_features,
)

from .autocorrelation_v3 import (
    AutocorrelationStatistics,
)

from .repetition_v3 import (
    RepetitionStatistics,
    RepetitionStreamingCollector,
)

from .check_autocorrelation_v3 import (
    run_player,
)

from .periodicity_v3 import (
    FEATURE_COUNT,
    CONTEXT_COUNT,
    summarize_correlations,
    summarize_rates,
    extract_periodicity_features,
)


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def make_day(intervals):

    auto = AutocorrelationStatistics()
    repeat = RepetitionStatistics()

    timestamp = 0.0

    auto.consume(timestamp, "exploration")
    repeat.consume(timestamp, "exploration")

    for interval in intervals:

        timestamp += interval

        auto.consume(
            timestamp,
            "exploration",
        )

        repeat.consume(
            timestamp,
            "exploration",
        )

    return SimpleNamespace(
        events_complete=True,
        collector=SimpleNamespace(
            autocorrelation=auto,
            repetition=repeat,
        ),
    )


def check_unit():

    passed = 0

    def check(name, condition):

        nonlocal passed

        require(condition, name)

        passed += 1

        print(f"[PASS] {name}")

    check(
        "Empty correlation summary",
        summarize_correlations(
            {1: None, 2: None}
        ) == (None, None),
    )

    check(
        "Negative correlation peak",
        summarize_correlations(
            {1: -0.9, 2: 0.5}
        ) == (0.9, 1),
    )

    check(
        "Deterministic lag tie",
        summarize_correlations(
            {2: 1.0, 1: -1.0}
        ) == (1.0, 1),
    )

    check(
        "Empty rate summary",
        summarize_rates(
            [None, None]
        ) == (None, None),
    )

    maximum, average = summarize_rates(
        [None, 0.2, 0.8]
    )

    check(
        "Rate summary",
        maximum == 0.8
        and isclose(average, 0.5),
    )

    constant = make_day(
        [40] * 100
    )

    features, context = (
        extract_periodicity_features(
            [constant]
        )
    )

    check(
        "Feature schema",
        len(features) == FEATURE_COUNT,
    )

    check(
        "Context schema",
        len(context) == CONTEXT_COUNT,
    )

    check(
        "Constant correlation undefined",
        features[
            "periodicity_all_raw_corr_lag_1"
        ] is None,
    )

    check(
        "Constant repetition",
        features[
            "periodicity_all_rest_300_repeat_0p1_lag_1"
        ] == 1.0,
    )

    check(
        "Constant repetition maximum",
        features[
            "periodicity_all_rest_300_repeat_0p1_max"
        ] == 1.0,
    )

    check(
        "Constant repetition mean",
        features[
            "periodicity_all_rest_300_repeat_0p1_mean"
        ] == 1.0,
    )

    check(
        "Raw pair count",
        context[
            "periodicity_all_raw_pairs_lag_1"
        ] == 99,
    )

    check(
        "Unused action missing",
        features[
            "periodicity_fishing_raw_corr_lag_1"
        ] is None,
    )

    check(
        "Unused action context",
        context[
            "periodicity_fishing_raw_pairs_lag_1"
        ] == 0,
    )

    alternating = make_day(
        [20, 40] * 100
    )

    features, context = (
        extract_periodicity_features(
            [alternating]
        )
    )

    check(
        "Alternating negative correlation",
        isclose(
            features[
                "periodicity_all_raw_corr_lag_1"
            ],
            -1.0,
            abs_tol=1e-12,
        ),
    )

    check(
        "Alternating positive correlation",
        isclose(
            features[
                "periodicity_all_raw_corr_lag_2"
            ],
            1.0,
            abs_tol=1e-12,
        ),
    )

    check(
        "Alternating repetition",
        features[
            "periodicity_all_rest_300_repeat_0p1_lag_1"
        ] == 0.0

        and features[
            "periodicity_all_rest_300_repeat_0p1_lag_2"
        ] == 1.0,
    )

    segmented = make_day(
        [40] * 50
        + [3600]
        + [40] * 50
    )

    features, context = (
        extract_periodicity_features(
            [segmented]
        )
    )

    check(
        "Excluded interval fraction",
        isclose(
            features[
                "periodicity_all_rest_300_excluded_fraction"
            ],
            1 / 101,
        ),
    )

    check(
        "Longest segment",
        features[
            "periodicity_all_rest_300_longest_segment"
        ] == 50,
    )

    check(
        "Segment count",
        context[
            "periodicity_all_rest_300_segment_count"
        ] == 2,
    )

    check(
        "Segment pair conservation",
        context[
            "periodicity_all_rest_300_pairs_lag_1"
        ] == 98,
    )

    small = make_day(
        [40] * 10
    )

    features, context = (
        extract_periodicity_features(
            [small]
        )
    )

    check(
        "Insufficient samples",
        all(
            value is None
            for value in features.values()
        ),
    )

    features, context = (
        extract_periodicity_features(
            [constant, constant]
        )
    )

    check(
        "Daily merge pair count",
        context[
            "periodicity_all_raw_pairs_lag_1"
        ] == 198,
    )

    check(
        "Daily merge segment count",
        context[
            "periodicity_all_rest_300_segment_count"
        ] == 2,
    )

    print(f"Unit checks passed: {passed}")

    return passed


def check_integration():

    totals = Counter()
    mimics = {}

    feature_schema = None
    context_schema = None

    simulation_time = 0.0
    extraction_time = 0.0

    for profile in PROFILES:

        for seed in (127, 939):

            observations, _, elapsed = run_player(
                profile,
                seed,
                RepetitionStreamingCollector,
            )

            simulation_time += elapsed

            started = perf_counter()

            periodic, periodic_context = (
                extract_periodicity_features(
                    observations
                )
            )

            extraction_time += (
                perf_counter() - started
            )

            old = extract_a9_features(
                observations
            )

            distribution, distribution_context = (
                extract_distribution_features(
                    observations
                )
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
                    not combined.keys()
                    & values.keys(),
                    "Duplicate feature names",
                )

                combined.update(values)

            require(
                len(combined) == 1087,
                "Combined schema mismatch",
            )

            if feature_schema is None:

                feature_schema = tuple(periodic)

                context_schema = tuple(
                    periodic_context
                )

            require(
                tuple(periodic) == feature_schema,
                "Feature schema changed",
            )

            require(
                tuple(periodic_context)
                == context_schema,
                "Context schema changed",
            )

            if profile.model_id in (
                "P02", "B07",
                "P14", "B16",
            ):

                mimics[
                    (profile.model_id, seed)
                ] = (
                    periodic,
                    periodic_context,
                )

            available = sum(
                value is not None
                for value in periodic.values()
            )

            totals["players"] += 1
            totals["days"] += len(observations)

            totals["events"] += sum(
                day.total_events
                for day in observations
            )

            totals["feature_values"] += len(periodic)

            totals["context_values"] += len(
                periodic_context
            )

            totals["missing_values"] += (
                len(periodic) - available
            )

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"available={available}/670 "
                f"repeat_max="
                f"{periodic['periodicity_all_rest_300_repeat_0p1_max']}",
                flush=True,
            )

    for seed in (127, 939):

        for player, bot in (
            ("P02", "B07"),
            ("P14", "B16"),
        ):

            require(
                mimics[(player, seed)]
                == mimics[(bot, seed)],
                "Exact mimic mismatch",
            )

            print(
                f"[PASS] Exact mimic "
                f"{player}/{bot} seed={seed}"
            )

    require(
        totals["players"] == 72
        and totals["days"] == 504,
        "Integration count mismatch",
    )

    print("\n========== PERFORMANCE ==========")

    print(
        f"Simulation: {simulation_time:.3f}s"
    )

    print(
        f"Feature extraction: {extraction_time:.3f}s"
    )

    return totals


def main():

    started = perf_counter()

    fingerprint = source_fingerprint()

    print("========== UNIT CHECK ==========")

    checks = check_unit()

    print("\n========== INTEGRATION CHECK ==========")

    totals = check_integration()

    require(
        source_fingerprint() == fingerprint,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Unit checks: {checks}")

    for key, value in totals.items():
        print(f"{key}: {value:,}")

    print("Existing features and contexts: 252")
    print("Periodicity features: 670")
    print("Periodicity contexts: 165")
    print("Combined candidates: 1087")
    print("Exact mimic checks: 4/4")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print(
        "ALL PERIODICITY CHECKS PASSED"
    )


if __name__ == "__main__":
    main()
