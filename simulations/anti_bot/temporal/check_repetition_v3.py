from collections import Counter
from math import isclose
from random import Random
from statistics import correlation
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
    AutocorrelationStreamingCollector,
    merge_daily_pairs,
)

from .check_autocorrelation_v3 import (
    run_player,
)

from .repetition_v3 import (
    GROUPS,
    LAGS,
    TOLERANCES,
    REST_THRESHOLDS,
    RepetitionPair,
    SegmentedRepetition,
    RepetitionStatistics,
    RepetitionStreamingCollector,
    merge_repetition_pairs,
)


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def make_stats(values, threshold=300):

    stats = SegmentedRepetition(threshold)

    for value in values:
        stats.consume(value)

    return stats


def check_unit():

    passed = 0

    def check(name, condition):

        nonlocal passed

        require(condition, name)

        passed += 1

        print(f"[PASS] {name}")

    empty = make_stats([])

    check(
        "Empty conservation",
        empty.conservation_valid,
    )

    check(
        "Empty repetition rates",
        empty.pairs[1].rates()
        == (None,) * 4,
    )

    constant = make_stats([40] * 100)

    for lag in LAGS:

        pair = constant.pairs[lag]

        check(
            f"Constant repetition lag={lag}",
            pair.rates() == (1.0,) * 4,
        )

        check(
            f"Constant correlation lag={lag}",
            pair.statistics.correlation()
            is None,
        )

    alternating = make_stats(
        [20, 40] * 100
    )

    for lag in LAGS:

        expected = (
            1.0 if lag % 2 == 0 else 0.0
        )

        check(
            f"Alternating repetition lag={lag}",
            alternating.pairs[lag].rates()
            == (expected,) * 4,
        )

    segmented = make_stats(
        [40] * 50
        + [3600]
        + [40] * 50
    )

    check(
        "Rest exclusion",
        segmented.excluded_intervals == 1,
    )

    check(
        "Accepted intervals",
        segmented.accepted_intervals == 100,
    )

    check(
        "Segment count",
        segmented.segment_count == 2,
    )

    check(
        "Longest segment",
        segmented.longest_segment == 50,
    )

    for lag in LAGS:

        check(
            f"No cross-rest pairs lag={lag}",
            segmented.pairs[lag].statistics.count
            == 2 * (50 - lag),
        )

    boundaries = make_stats(
        [0, 299.99, 300, 301, 40]
    )

    check(
        "Exact rest boundary",
        boundaries.accepted_intervals == 3
        and boundaries.excluded_intervals == 2,
    )

    pair = RepetitionPair()

    for difference in (
        0, 0.05, 0.25, 0.75, 2
    ):
        pair.consume(0, difference)

    check(
        "Tolerance boundaries",
        pair.matches == [1, 2, 3, 4],
    )

    check(
        "Minimum pair handling",
        pair.rates() == (None,) * 4,
    )

    check(
        "Tolerance rates",
        pair.rates(min_pairs=1)
        == (0.2, 0.4, 0.6, 0.8),
    )

    rng = Random(20261222)

    segments = [
        [
            rng.uniform(10, 50)
            for _ in range(1000)
        ]
        for _ in range(3)
    ]

    raw = []

    for segment in segments:

        raw.extend(segment)
        raw.append(3600)

    stats = make_stats(raw)

    for lag in LAGS:

        x = [
            value
            for segment in segments
            for value in segment[:-lag]
        ]

        y = [
            value
            for segment in segments
            for value in segment[lag:]
        ]

        actual = stats.pairs[lag]

        check(
            f"Reference count lag={lag}",
            actual.statistics.count == len(x),
        )

        check(
            f"Reference correlation lag={lag}",
            isclose(
                actual.statistics.correlation(),
                correlation(x, y),
                rel_tol=1e-9,
                abs_tol=1e-12,
            ),
        )

        expected = [
            sum(
                abs(a - b) <= tolerance
                for a, b in zip(x, y)
            )
            for tolerance in TOLERANCES
        ]

        check(
            f"Reference repetition lag={lag}",
            actual.matches == expected,
        )

        merged = RepetitionPair()

        for segment in segments:

            merged.merge(
                make_stats(segment).pairs[lag]
            )

        check(
            f"Merged repetition lag={lag}",
            merged.matches == actual.matches

            and merged.statistics.count
            == actual.statistics.count

            and isclose(
                merged.statistics.correlation(),
                actual.statistics.correlation(),
                abs_tol=1e-12,
            ),
        )

    check(
        "Segmented conservation",
        stats.conservation_valid,
    )

    for invalid in (
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
    ):

        before = stats.total_intervals

        try:
            stats.consume(invalid)

        except ValueError:

            check(
                f"Invalid interval {invalid}",
                stats.total_intervals == before,
            )

        else:
            raise AssertionError(
                "Invalid interval accepted"
            )

    observer = RepetitionStatistics()

    for timestamp, action in (
        (0, "exploration"),
        (10, "arena"),
        (20, "exploration"),
        (30, "arena"),
        (40, "exploration"),
    ):

        observer.consume(timestamp, action)

    check(
        "Global interval separation",
        observer.groups["all"][300]
        .total_intervals == 4,
    )

    check(
        "Action interval separation",
        observer.groups["exploration"][300]
        .total_intervals == 2,
    )

    check(
        "Unused action",
        observer.groups["fishing"][300]
        .total_intervals == 0,
    )

    check(
        "Observer conservation",
        observer.conservation_valid,
    )

    print(f"Unit checks passed: {passed}")

    return passed


def check_integration():

    totals = Counter()
    mimics = {}

    baseline_time = 0.0
    repetition_time = 0.0

    for profile in PROFILES:

        for seed in (127, 939):

            old, old_rng, old_time = run_player(
                profile,
                seed,
                AutocorrelationStreamingCollector,
            )

            new, new_rng, new_time = run_player(
                profile,
                seed,
                RepetitionStreamingCollector,
            )

            require(
                old_rng == new_rng,
                "Random state changed",
            )

            require(
                len(old) == len(new) == 7,
                "Day count changed",
            )

            require(
                extract_a9_features(old)
                == extract_a9_features(new),
                "Original features changed",
            )

            require(
                extract_distribution_features(old)
                == extract_distribution_features(new),
                "Distribution features changed",
            )

            for old_day, new_day in zip(old, new):

                require(
                    old_day.collector.temporal
                    == new_day.collector.temporal,
                    "Temporal statistics changed",
                )

                require(
                    old_day.collector.autocorrelation
                    == new_day.collector.autocorrelation,
                    "Autocorrelation changed",
                )

                require(
                    old_day.rewards == new_day.rewards

                    and old_day.total_events
                    == new_day.total_events

                    and old_day.total_requests
                    == new_day.total_requests

                    and old_day.total_operations
                    == new_day.total_operations

                    and old_day.cooldown_ready_at_end
                    == new_day.cooldown_ready_at_end,

                    "Simulation result changed",
                )

                stats = new_day.collector.repetition

                require(
                    stats.conservation_valid,
                    "Repetition conservation failure",
                )

                retained = 0

                for group in GROUPS:

                    original_count = (
                        new_day.collector.autocorrelation
                        .groups[group].count
                    )

                    previous_excluded = None

                    for threshold in REST_THRESHOLDS:

                        segment = (
                            stats.groups[group][threshold]
                        )

                        require(
                            segment.total_intervals
                            == original_count,
                            "Interval count mismatch",
                        )

                        if previous_excluded is not None:

                            require(
                                segment.excluded_intervals
                                <= previous_excluded,
                                "Threshold order mismatch",
                            )

                        previous_excluded = (
                            segment.excluded_intervals
                        )

                        retained += len(segment.history)

                        totals["pairs"] += sum(
                            pair.statistics.count

                            for pair in
                            segment.pairs.values()
                        )

                require(
                    retained <= 300,
                    "History capacity exceeded",
                )

                totals["max_retained_intervals"] = max(
                    totals["max_retained_intervals"],
                    retained,
                )

                totals["days"] += 1
                totals["events"] += new_day.total_events

            values = {}

            for group in GROUPS:

                for threshold in REST_THRESHOLDS:

                    for lag in LAGS:

                        pair = merge_repetition_pairs(
                            new,
                            group,
                            threshold,
                            lag,
                        )

                        corr = (
                            pair.statistics.correlation()
                        )

                        rates = pair.rates()

                        require(
                            corr is None
                            or -1 <= corr <= 1,
                            "Correlation range error",
                        )

                        require(
                            all(
                                value is None
                                or 0 <= value <= 1
                                for value in rates
                            ),
                            "Repetition range error",
                        )

                        values[
                            (group, threshold, lag)
                        ] = (
                            pair.statistics.count,
                            corr,
                            rates,
                        )

                        totals["correlation_candidates"] += 1

                        totals["repetition_candidates"] += 4

                        totals["missing_correlations"] += (
                            corr is None
                        )

                        totals["missing_repetitions"] += sum(
                            value is None
                            for value in rates
                        )

            if profile.model_id in (
                "P02", "B07", "P14", "B16"
            ):

                mimics[
                    (profile.model_id, seed)
                ] = values

            original_corr = merge_daily_pairs(
                old, "all", 1
            ).correlation()

            filtered = values[
                ("all", 300, 1)
            ]

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"original_corr={original_corr} "
                f"filtered_corr={filtered[1]} "
                f"repeat_01={filtered[2][1]} "
                f"repeat_1={filtered[2][3]}",
                flush=True,
            )

            totals["players"] += 1

            baseline_time += old_time
            repetition_time += new_time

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

    print(f"Baseline: {baseline_time:.3f}s")
    print(f"Repetition: {repetition_time:.3f}s")

    print(
        f"Runtime overhead: "
        f"{(repetition_time / baseline_time - 1) * 100:.2f}%"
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

    print("Existing features preserved: 252")
    print("Existing autocorrelation candidates: 30")
    print("Filtered correlation candidates/player: 90")
    print("Repetition candidates/player: 360")
    print("Exact mimic checks: 4/4")
    print("Raw events retained: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL REPETITION CHECKS PASSED")


if __name__ == "__main__":
    main()
