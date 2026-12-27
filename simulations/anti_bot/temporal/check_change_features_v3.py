from copy import deepcopy
from math import isfinite
from time import perf_counter

from ..dataset_v3 import source_fingerprint

from .change_features_v3 import (
    FEATURE_COUNT,
    CONTEXT_COUNT,
    METRICS,
    GROUPS,
    normalized_distance,
    evaluate_change_feature_days,
    extract_change_features,
)

from .change_point_v3 import (
    evaluate_change_points,
)

from .change_pattern_v3 import (
    evaluate_change_patterns,
    MIN_OBSERVED_DAYS,
)

from .personal_features_v3 import (
    feature_group,
    extract_personal_features,
)

from .personal_daily_v3 import (
    extract_daily_history,
)

from .behavior_switch_v3 import (
    SCENARIOS,
    simulate_switch,
)

from .check_change_point_v3 import make_daily

from .check_personal_features_v3 import (
    full_existing,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    snapshot,
)


def unit_checks():

    passed = 0

    def check(condition, name):

        nonlocal passed

        require(condition, name)
        passed += 1

        print(f"[PASS] {name}")

    features, context = extract_change_features(())

    check(
        len(features) == FEATURE_COUNT
        and len(context) == CONTEXT_COUNT,
        "Empty history schema",
    )

    check(
        all(v is None for v in features.values()),
        "Empty history remains missing",
    )

    check(
        all(v == 0 for v in context.values()),
        "Empty history context",
    )

    check(
        normalized_distance(0) == 0,
        "Zero deviation",
    )

    check(
        normalized_distance(6)
        == normalized_distance(-6),
        "Direction-independent strength",
    )

    check(
        0 < normalized_distance(6)
        < normalized_distance(100)
        < 100,
        "Bounded monotonic strength",
    )

    normal = tuple(
        make_daily(day)
        for day in range(30)
    )

    cold, _ = extract_change_features(normal[:5])

    check(
        all(v is None for v in cold.values()),
        "Cold start excluded",
    )

    short, _ = extract_change_features(normal[:6])

    check(
        all(v is None for v in short.values()),
        "Single evaluated day excluded",
    )

    features, context = extract_change_features(normal)

    check(
        features["change_activity_cp01_sudden_max"]
        == 0,
        "Stable activity has no sudden change",
    )

    check(
        features["change_activity_cp02_gradual_max"]
        == 0,
        "Stable activity has no gradual change",
    )

    check(
        features["change_activity_cp06_strength_max"]
        == 0,
        "Stable activity has zero deviation",
    )

    check(
        features["change_activity_cp08_active_max"]
        == 0,
        "Stable activity has no active change",
    )

    check(
        features["change_fishing_cp01_sudden_max"]
        is None,
        "Unavailable group remains missing",
    )

    check(
        context["change_evaluated_days"] == 25,
        "Evaluated day count",
    )

    abnormal = normal[:14] + tuple(
        make_daily(day, value=600.0)
        for day in range(14, 30)
    )

    original = deepcopy(abnormal)

    rows = evaluate_change_feature_days(abnormal)

    features, context = extract_change_features(
        abnormal
    )

    check(
        features["change_activity_cp01_sudden_max"]
        == 1,
        "Abrupt change ratio",
    )

    check(
        features["change_activity_cp03_persistent_max"]
        == 1,
        "Persistent change ratio",
    )

    check(
        features["change_activity_cp06_strength_max"]
        >= 80,
        "Strong deviation aggregation",
    )

    check(
        features["change_activity_cp07_streak_max"]
        >= 3,
        "Consecutive change duration",
    )

    check(
        features["change_activity_cp08_active_max"]
        == 1,
        "Active change ratio",
    )

    check(
        rows[14].decision.status == "HELD",
        "Existing reference protection preserved",
    )

    check(
        rows[5].groups["activity"][
            "cp04_intermittent"
        ] is None,
        "Intermittent warmup excluded",
    )

    for length in (7, 14, 21, 30):

        check(
            rows[:length]
            == evaluate_change_feature_days(
                abnormal[:length]
            ),
            f"No future leakage: {length} days",
        )

    check(
        abnormal == original,
        "Input history unchanged",
    )

    check(
        (features, context)
        == extract_change_features(abnormal),
        "Deterministic extraction",
    )

    print(f"Unit checks passed: {passed}")


def verify_daily_equivalence(history):

    changes = evaluate_change_points(history)
    patterns = evaluate_change_patterns(history)
    rows = evaluate_change_feature_days(history)

    require(
        len(rows) == len(changes) == len(patterns),
        "Day count mismatch",
    )

    for row, change, pattern in zip(
        rows, changes, patterns
    ):

        require(
            row.day == change.day == pattern.day,
            "Day identity mismatch",
        )

        require(
            row.decision
            == change.decision
            == pattern.decision,
            "Reference decision changed",
        )

        for group in GROUPS:

            names = [
                name
                for name in change.results
                if feature_group(name) == group
            ]

            cp = [
                change.results[name]
                for name in names
            ]

            pt = [
                pattern.results[name]
                for name in names
            ]

            intermittent = [
                r for r in pt
                if r.observed_days >= MIN_OBSERVED_DAYS
            ]

            require(
                row.counts[group] == len(names),
                "Group count mismatch",
            )

            require(
                row.mature_counts[group]
                == sum(r.mature for r in cp),
                "Mature count mismatch",
            )

            require(
                row.intermittent_counts[group]
                == len(intermittent),
                "Intermittent count mismatch",
            )

            expected = {
                "cp01_sudden": [
                    int(r.sudden) for r in cp
                ],
                "cp02_gradual": [
                    int(r.gradual) for r in cp
                ],
                "cp03_persistent": [
                    int(r.persistent) for r in pt
                ],
                "cp04_intermittent": [
                    int(r.intermittent)
                    for r in intermittent
                ],
                "cp05_recovered": [
                    int(r.recovered) for r in pt
                ],
                "cp06_strength": [
                    100 * (
                        abs(r.distance)
                        / (abs(r.distance) + 3)
                    )
                    for r in cp
                ],
                "cp07_streak": [
                    max(
                        r.positive_streak,
                        r.negative_streak,
                    )
                    for r in pt
                ],
                "cp08_active": [
                    int(r.active_change)
                    for r in pt
                ],
            }

            for metric, values in expected.items():

                actual = row.groups[group][metric]

                if len(values) < 3:

                    require(
                        actual is None,
                        "Insufficient group accepted",
                    )

                else:

                    require(
                        abs(
                            actual
                            - sum(values) / len(values)
                        ) < 1e-9,
                        f"Daily aggregation: {metric}",
                    )

    return rows


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Original fingerprint changed",
    )

    unit_checks()

    players = 0
    days = 0
    events = 0

    available = 0
    missing = 0

    extraction_time = 0.0

    for seed in (20261228, 20261229):

        baseline_rows = None

        for scenario in SCENARIOS:

            observations, labels = simulate_switch(
                scenario,
                seed,
            )

            before = [
                snapshot(vars(day.collector))
                for day in observations
            ]

            history = extract_daily_history(
                observations
            )

            original_history = deepcopy(history)

            existing = full_existing(observations)

            personal, personal_context = (
                extract_personal_features(history)
            )

            old = {
                **existing,
                **personal,
                **personal_context,
            }

            require(
                len(old) == 1631,
                "Existing schema mismatch",
            )

            t0 = perf_counter()

            features, context = (
                extract_change_features(history)
            )

            extraction_time += perf_counter() - t0

            require(
                len(features) == 192
                and len(context) == 27,
                "New schema mismatch",
            )

            require(
                not (
                    old.keys() & features.keys()
                    or old.keys() & context.keys()
                    or features.keys() & context.keys()
                ),
                "Duplicate feature names",
            )

            combined = {
                **old,
                **features,
                **context,
            }

            require(
                len(combined) == 1850,
                "Combined schema mismatch",
            )

            rows = verify_daily_equivalence(history)

            require(
                rows[:14]
                == evaluate_change_feature_days(
                    history[:14]
                ),
                "Future information leakage",
            )

            if scenario == "S01":
                baseline_rows = rows

            else:
                require(
                    rows[:14] == baseline_rows[:14],
                    "Pre-switch feature mismatch",
                )

            require(
                (features, context)
                == extract_change_features(history),
                "Non-deterministic extraction",
            )

            require(
                history == original_history,
                "History mutation",
            )

            require(
                existing == full_existing(observations),
                "Existing feature mutation",
            )

            require(
                (personal, personal_context)
                == extract_personal_features(history),
                "Personal feature mutation",
            )

            require(
                before == [
                    snapshot(vars(day.collector))
                    for day in observations
                ],
                "Collector mutation",
            )

            for name, value in features.items():

                if value is None:

                    missing += 1
                    continue

                available += 1

                require(
                    isfinite(value) and value >= 0,
                    f"Invalid feature: {name}",
                )

                if "cp06_strength" in name:

                    require(
                        value <= 100,
                        "Strength outside range",
                    )

                elif "cp07_streak" in name:

                    require(
                        value <= len(history),
                        "Streak outside range",
                    )

                else:

                    require(
                        value <= 1,
                        "Ratio outside range",
                    )

            players += 1
            days += len(observations)

            events += sum(
                day.total_events
                for day in observations
            )

            print(
                f"\n[PASS] {scenario} seed={seed}",
                flush=True,
            )

            print(
                f"Valid features: "
                f"{sum(v is not None for v in features.values())}"
                f"/192"
            )

            print(
                f"Evaluated days: "
                f"{context['change_evaluated_days']}"
            )

            for group in GROUPS:

                print(
                    f"  {group}: "
                    + " ".join(
                        f"{metric}="
                        f"{features[f'change_{group}_{metric}_max']}"
                        for metric in METRICS
                    ),
                    flush=True,
                )

            del observations, before

    require(players == 16, "Scenario count mismatch")
    require(days == 480, "Observation count mismatch")

    require(
        available + missing == players * FEATURE_COUNT,
        "Feature conservation failure",
    )

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Final fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Scenario runs: {players}")
    print(f"Observation days: {days}")
    print(f"Events: {events:,}")

    print("Existing data fields: 1631")
    print("Change behavior features: 192")
    print("Change context fields: 27")
    print("Combined data fields: 1850")

    print(f"Available values: {available:,}")
    print(f"Missing values: {missing:,}")

    print(
        f"Availability: "
        f"{available / (available + missing) * 100:.2f}%"
    )

    print(
        f"Extraction runtime: "
        f"{extraction_time:.6f}s"
    )

    print("Daily aggregation equivalence: PASS")
    print("Pre-switch equivalence: PASS")
    print("Future information leakage: PASS")
    print("Existing feature changes: 0")
    print("Reference decision changes: 0")
    print("Existing threshold changes: 0")
    print("Production changes: 0")
    print("Automatic bans: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL CHANGE FEATURE CHECKS PASSED")


if __name__ == "__main__":
    main()
