from collections import Counter
from math import isclose, isfinite, ceil
from random import Random
from statistics import mean, pvariance
from time import perf_counter

from .. import simulator_v3
from ..dataset_v3 import PROFILES
from ..features_a9 import extract_a9_features

from .streaming_temporal_v3 import (
    INTERVAL_EDGES,
    IntervalStatistics,
    TemporalStreamingCollector,
)

from .distribution_v3 import (
    FEATURE_NAMES,
    merge_intervals,
    quantile_bounds,
    approximate_quantile,
    fraction_below,
    fraction_at_least,
    normalized_entropy,
    distribution_features,
    extract_distribution_features,
)


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def make_stats(values):

    stats = IntervalStatistics()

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
        "Empty merge",
        merge_intervals([]).count == 0,
    )

    check(
        "Empty quantile",
        quantile_bounds(empty, 0.5)
        is None,
    )

    check(
        "Empty features",
        all(
            value is None
            for value in
            distribution_features(
                empty
            ).values()
        ),
    )

    small = make_stats([10] * 29)

    check(
        "Insufficient samples",
        all(
            value is None
            for value in
            distribution_features(
                small
            ).values()
        ),
    )

    constant = make_stats([40] * 100)

    values = distribution_features(
        constant
    )

    check(
        "Constant mean",
        values["mean"] == 40,
    )

    check(
        "Constant standard deviation",
        values["stddev"] == 0,
    )

    check(
        "Constant quantiles",
        all(
            values[name] == 40
            for name in (
                "q05", "q25", "q50",
                "q75", "q95",
            )
        ),
    )

    check(
        "Constant IQR",
        values["iqr"] == 0,
    )

    check(
        "Constant entropy",
        values["entropy"] == 0,
    )

    check(
        "Constant concentration",
        values["peak_bin_fraction"] == 1,
    )

    zero = make_stats([0] * 100)

    zero_features = distribution_features(
        zero
    )

    check(
        "Zero denominator handling",
        zero_features["cv"] is None
        and zero_features[
            "quartile_dispersion"
        ] is None,
    )

    uniform = make_stats(
        [0] + list(INTERVAL_EDGES)
    )

    check(
        "Uniform histogram entropy",
        isclose(
            normalized_entropy(uniform),
            1.0,
        ),
    )

    boundaries = make_stats(
        [0, 1, 5, 60, 300, 900]
    )

    check(
        "Below one second",
        isclose(
            fraction_below(
                boundaries, 1
            ),
            1 / 6,
        ),
    )

    check(
        "Below five seconds",
        isclose(
            fraction_below(
                boundaries, 5
            ),
            2 / 6,
        ),
    )

    check(
        "At least 60 seconds",
        isclose(
            fraction_at_least(
                boundaries, 60
            ),
            3 / 6,
        ),
    )

    check(
        "At least 300 seconds",
        isclose(
            fraction_at_least(
                boundaries, 300
            ),
            2 / 6,
        ),
    )

    check(
        "At least 900 seconds",
        isclose(
            fraction_at_least(
                boundaries, 900
            ),
            1 / 6,
        ),
    )

    rng = Random(20261222)

    raw = [
        rng.expovariate(1 / 40)
        for _ in range(10000)
    ]

    raw.extend(
        [0, 300, 7200, 40000]
    )

    groups = [
        make_stats(raw[:1000]),
        make_stats(raw[1000:5000]),
        make_stats(raw[5000:]),
        empty,
    ]

    merged = merge_intervals(groups)

    direct = make_stats(raw)

    check(
        "Merged sample count",
        merged.count == len(raw),
    )

    check(
        "Merged mean",
        isclose(
            merged.mean,
            mean(raw),
        ),
    )

    check(
        "Merged variance",
        isclose(
            merged.variance,
            pvariance(raw),
        ),
    )

    check(
        "Merged histogram",
        merged.histogram
        == direct.histogram,
    )

    check(
        "Merged extrema",
        merged.minimum == min(raw)
        and merged.maximum == max(raw),
    )

    sorted_raw = sorted(raw)

    for p in (
        0.0, 0.05, 0.25, 0.5,
        0.75, 0.95, 1.0,
    ):

        lower, upper = quantile_bounds(
            merged,
            p,
        )

        exact = sorted_raw[
            max(
                0,
                ceil(p * len(raw)) - 1,
            )
        ]

        approximate = approximate_quantile(
            merged,
            p,
        )

        check(
            f"Quantile bounds p={p}",
            lower <= exact <= upper
            and lower <= approximate <= upper,
        )

    check(
        "Feature schema",
        tuple(
            distribution_features(
                merged
            )
        ) == FEATURE_NAMES,
    )

    print(f"Unit checks passed: {passed}")

    return passed


def check_integration():

    original = (
        simulator_v3.SafeStreamingCollector
    )

    simulator_v3.SafeStreamingCollector = (
        TemporalStreamingCollector
    )

    totals = Counter()

    mimics = {}

    missing = Counter()

    try:

        for profile in PROFILES:

            for seed in (127, 939):

                observations = (
                    simulator_v3.simulate_player_v3(
                        profile,
                        Random(seed),
                        days=7,
                        include_independent=True,
                        include_fishing=True,
                        protect_fishing_start=False,
                    )
                )

                features, context = (
                    extract_distribution_features(
                        observations
                    )
                )

                old = extract_a9_features(
                    observations
                )

                require(
                    len(old.behavior) == 57
                    and len(old.context) == 32
                    and len(old.asset) == 58,
                    "Original schema mismatch",
                )

                require(
                    len(features) == 100
                    and len(context) == 5,
                    "New schema mismatch",
                )

                for name, value in (
                    features.items()
                ):

                    if value is None:
                        missing[name] += 1
                        continue

                    require(
                        isfinite(value)
                        and value >= 0,
                        f"Invalid feature: {name}",
                    )

                    if (
                        name.endswith(
                            "_fraction"
                        )
                        or name.endswith(
                            "_entropy"
                        )
                        or name.endswith(
                            "_quartile_dispersion"
                        )
                    ):

                        require(
                            value <= 1,
                            f"Range error: {name}",
                        )

                for group in (
                    "all",
                    "exploration",
                    "arena",
                    "fishing",
                    "market",
                ):

                    prefix = (
                        f"distribution_{group}_"
                    )

                    quantiles = [
                        features[
                            prefix + name
                        ]
                        for name in (
                            "q05", "q25",
                            "q50", "q75",
                            "q95",
                        )
                    ]

                    if all(
                        q is not None
                        for q in quantiles
                    ):

                        require(
                            quantiles
                            == sorted(quantiles),
                            "Quantile order mismatch",
                        )

                if profile.model_id in (
                    "P02", "B07",
                    "P14", "B16",
                ):

                    mimics[
                        (profile.model_id, seed)
                    ] = (
                        features,
                        context,
                    )

                totals["players"] += 1

                totals["days"] += len(
                    observations
                )

                totals["events"] += sum(
                    day.total_events
                    for day in observations
                )

                totals["requests"] += sum(
                    day.total_requests
                    for day in observations
                )

                totals["operations"] += sum(
                    day.total_operations
                    for day in observations
                )

                totals["feature_values"] += (
                    len(features)
                )

                totals["missing_values"] += sum(
                    value is None
                    for value in features.values()
                )

                available = sum(
                    value is not None
                    for value in features.values()
                )

                print(
                    f"[PASS] "
                    f"{profile.model_id} "
                    f"seed={seed} "
                    f"available={available}/100 "
                    f"median="
                    f"{features['distribution_all_q50']}",
                    flush=True,
                )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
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
                f"{player}/{bot} "
                f"seed={seed}"
            )

    require(
        totals["players"] == 72
        and totals["days"] == 504,
        "Integration count mismatch",
    )

    print("\n========== MISSING FEATURES ==========")

    for name, count in missing.most_common():

        print(
            f"{name}: "
            f"{count}/72 "
            f"({count / 72:.2%})"
        )

    return totals


def main():

    started = perf_counter()

    print("========== UNIT CHECK ==========")

    checks = check_unit()

    print("\n========== INTEGRATION CHECK ==========")

    totals = check_integration()

    print("\n========== FINAL SUMMARY ==========")

    print(f"Unit checks: {checks}")

    for name, value in totals.items():
        print(f"{name}: {value:,}")

    print("Original features: 147")
    print("Distribution features: 100")
    print("Additional sample contexts: 5")
    print("Minimum samples: 30")
    print("Exact mimic checks: 4/4")
    print("Raw events retained: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print(
        "ALL DISTRIBUTION CHECKS PASSED"
    )


if __name__ == "__main__":
    main()
