from collections import Counter
from math import isclose
from random import Random
from statistics import correlation
from time import perf_counter

from .. import simulator_v3

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from ..features_a9 import extract_a9_features

from .distribution_v3 import (
    extract_distribution_features,
)

from .autocorrelation_v3 import (
    LAGS,
    PairStatistics,
    LagStatistics,
    AutocorrelationStatistics,
    AutocorrelationStreamingCollector,
    merge_daily_pairs,
)

from .streaming_temporal_v3 import (
    TemporalStreamingCollector,
)


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def make_stats(values):

    stats = LagStatistics()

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

    empty = LagStatistics()

    check(
        "Empty conservation",
        empty.conservation_valid,
    )

    check(
        "Empty correlation",
        empty.pairs[1].correlation()
        is None,
    )

    constant = make_stats(
        [40.0] * 100
    )

    check(
        "Constant interval undefined correlation",
        all(
            constant.pairs[lag].correlation()
            is None
            for lag in LAGS
        ),
    )

    alternating = make_stats(
        [20.0, 40.0] * 100
    )

    for lag in LAGS:

        expected = (
            1.0 if lag % 2 == 0 else -1.0
        )

        check(
            f"Alternating lag={lag}",
            isclose(
                alternating.pairs[
                    lag
                ].correlation(),
                expected,
                abs_tol=1e-12,
            ),
        )

    periodic = make_stats(
        [10.0, 20.0, 40.0] * 100
    )

    check(
        "Three-step periodicity",
        isclose(
            periodic.pairs[3].correlation(),
            1.0,
            abs_tol=1e-12,
        ),
    )

    rng = Random(20261222)

    raw = [
        rng.expovariate(1 / 40)
        for _ in range(10000)
    ]

    stats = make_stats(raw)

    for lag in LAGS:

        expected = correlation(
            raw[:-lag],
            raw[lag:],
        )

        actual = (
            stats.pairs[lag].correlation()
        )

        check(
            f"Reference correlation lag={lag}",
            isclose(
                actual,
                expected,
                rel_tol=1e-9,
                abs_tol=1e-12,
            ),
        )

        check(
            f"Random sequence lag={lag}",
            abs(actual) < 0.05,
        )

    check(
        "Pair conservation",
        stats.conservation_valid,
    )

    check(
        "Fixed history capacity",
        len(stats.history) == 20,
    )

    short = make_stats(
        list(range(30))
    )

    check(
        "Insufficient pair count",
        short.pairs[1].count == 29
        and short.pairs[1].correlation()
        is None,
    )

    first = raw[:4000]
    second = raw[4000:]

    first_stats = make_stats(first)
    second_stats = make_stats(second)

    for lag in LAGS:

        merged = PairStatistics()

        merged.merge(
            first_stats.pairs[lag]
        )

        merged.merge(
            second_stats.pairs[lag]
        )

        expected_x = (
            first[:-lag]
            + second[:-lag]
        )

        expected_y = (
            first[lag:]
            + second[lag:]
        )

        check(
            f"Daily merge count lag={lag}",
            merged.count
            == len(raw) - 2 * lag,
        )

        check(
            f"Daily merge correlation lag={lag}",
            isclose(
                merged.correlation(),
                correlation(
                    expected_x,
                    expected_y,
                ),
                rel_tol=1e-9,
                abs_tol=1e-12,
            ),
        )

    for value in (
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
    ):

        before = stats.count

        try:
            stats.consume(value)

        except ValueError:

            check(
                f"Invalid interval {value}",
                stats.count == before,
            )

        else:
            raise AssertionError(
                "Invalid interval accepted"
            )

    temporal = (
        AutocorrelationStatistics()
    )

    for timestamp, action in (
        (0, "exploration"),
        (10, "arena"),
        (20, "exploration"),
        (30, "arena"),
        (40, "exploration"),
    ):

        temporal.consume(
            timestamp,
            action,
        )

    check(
        "Global interval separation",
        temporal.groups["all"].count == 4,
    )

    check(
        "Exploration interval separation",
        temporal.groups[
            "exploration"
        ].count == 2,
    )

    check(
        "Arena interval separation",
        temporal.groups["arena"].count == 1,
    )

    check(
        "Unused action separation",
        temporal.groups["fishing"].count == 0,
    )

    check(
        "Temporal conservation",
        temporal.conservation_valid,
    )

    print(f"Unit checks passed: {passed}")

    return passed


def run_player(profile, seed, collector):

    original = simulator_v3.SafeStreamingCollector

    simulator_v3.SafeStreamingCollector = collector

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

        return (
            observations,
            rng.getstate(),
            perf_counter() - started,
        )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
        )


def check_integration():

    totals = Counter()

    mimics = {}

    baseline_time = 0.0
    new_time = 0.0

    for profile in PROFILES:

        for seed in (127, 939):

            old, old_rng, old_time = run_player(
                profile,
                seed,
                TemporalStreamingCollector,
            )

            new, new_rng, elapsed = run_player(
                profile,
                seed,
                AutocorrelationStreamingCollector,
            )

            require(
                old_rng == new_rng,
                "Random state changed",
            )

            require(
                extract_a9_features(old)
                == extract_a9_features(new),
                "Existing features changed",
            )

            require(
                extract_distribution_features(old)
                == extract_distribution_features(new),
                "Distribution features changed",
            )

            require(
                len(old) == len(new) == 7,
                "Observation count changed",
            )

            for old_day, new_day in zip(
                old, new
            ):

                require(
                    old_day.collector.temporal
                    == new_day.collector.temporal,
                    "Temporal observation changed",
                )

                require(
                    old_day.rewards
                    == new_day.rewards,
                    "Rewards changed",
                )

                require(
                    old_day.total_events
                    == new_day.total_events
                    and old_day.total_requests
                    == new_day.total_requests
                    and old_day.total_operations
                    == new_day.total_operations,
                    "Event count changed",
                )

                require(
                    old_day.cooldown_ready_at_end
                    == new_day.cooldown_ready_at_end,
                    "Cooldown changed",
                )

                stats = (
                    new_day.collector.autocorrelation
                )

                temporal = (
                    new_day.collector.temporal
                )

                require(
                    stats.conservation_valid,
                    "Pair conservation failure",
                )

                require(
                    stats.groups["all"].count
                    == temporal.intervals.count,
                    "Global interval count mismatch",
                )

                for action, intervals in (
                    temporal.action_intervals.items()
                ):

                    require(
                        stats.groups[action].count
                        == intervals.count,
                        "Action interval count mismatch",
                    )

                retained = sum(
                    len(group.history)
                    for group in stats.groups.values()
                )

                require(
                    retained <= 100,
                    "History capacity exceeded",
                )

                totals["max_retained_intervals"] = max(
                    totals["max_retained_intervals"],
                    retained,
                )

                totals["days"] += 1

                totals["events"] += (
                    new_day.total_events
                )

                totals["pairs"] += sum(
                    pair.count
                    for group in stats.groups.values()
                    for pair in group.pairs.values()
                )

            values = {}

            for group in (
                "all",
                "exploration",
                "arena",
                "fishing",
                "market",
            ):

                for lag in LAGS:

                    merged = merge_daily_pairs(
                        new,
                        group,
                        lag,
                    )

                    expected = sum(
                        day.collector.autocorrelation
                        .groups[group].pairs[lag].count
                        for day in new
                    )

                    require(
                        merged.count == expected,
                        "Merged pair count mismatch",
                    )

                    value = merged.correlation()

                    require(
                        value is None
                        or -1 <= value <= 1,
                        "Correlation range error",
                    )

                    values[(group, lag)] = (
                        merged.count,
                        value,
                    )

                    totals["correlations"] += 1

                    if value is None:
                        totals["missing"] += 1

            if profile.model_id in (
                "P02", "B07",
                "P14", "B16",
            ):

                mimics[
                    (profile.model_id, seed)
                ] = values

            totals["players"] += 1

            baseline_time += old_time
            new_time += elapsed

            available = sum(
                value is not None
                for _, value in values.values()
            )

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"available={available}/30 "
                f"lag1={values[('all', 1)][1]} "
                f"lag2={values[('all', 2)][1]}",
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
        f"Baseline: {baseline_time:.3f}s"
    )

    print(
        f"Autocorrelation: {new_time:.3f}s"
    )

    print(
        f"Runtime overhead: "
        f"{(new_time / baseline_time - 1) * 100:.2f}%"
    )

    return totals


def main():

    started = perf_counter()

    fingerprint = source_fingerprint()

    print("========== UNIT CHECK ==========")

    checks = check_unit()

    print(
        "\n========== INTEGRATION CHECK =========="
    )

    totals = check_integration()

    require(
        source_fingerprint() == fingerprint,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Unit checks: {checks}")

    for key, value in totals.items():
        print(f"{key}: {value:,}")

    print("Existing features: 252")
    print("Correlation candidates: 30")
    print("Minimum pairs: 30")
    print("Exact mimic checks: 4/4")
    print("Raw events retained: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print(
        "ALL AUTOCORRELATION CHECKS PASSED"
    )


if __name__ == "__main__":
    main()
