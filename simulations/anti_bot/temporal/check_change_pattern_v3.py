from copy import deepcopy

from ..dataset_v3 import source_fingerprint

from .change_point_v3 import (
    ChangePointResult,
    evaluate_change_points,
)

from .change_pattern_v3 import (
    ChangePatternTracker,
    evaluate_change_patterns,
)

from .check_change_point_v3 import (
    make_daily,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
)


def make_result(day, distance):

    return ChangePointResult(
        day=day,
        feature="test",
        distance=distance,

        sudden_positive=distance >= 6,
        sudden_negative=distance <= -6,

        cusum_positive=0.0,
        cusum_negative=0.0,

        gradual_positive=False,
        gradual_negative=False,

        samples=14,
        mature=True,
    )


def run_sequence(values):

    tracker = ChangePatternTracker()

    output = []

    for day, value in enumerate(values):

        results = (
            {"test": make_result(day, value)}
            if value is not None else {}
        )

        row = tracker.process(
            make_daily(day),
            results,
        )

        output.append(row.get("test"))

    return output


def main():

    passed = 0

    def check(condition, name):

        nonlocal passed

        require(condition, name)

        passed += 1

        print(
            f"[PASS] {name}",
            flush=True,
        )

    print(
        "========== CHANGE PATTERN CHECK =========="
    )

    check(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Original source fingerprint",
    )

    stable = run_sequence(
        [0.2, -0.5, 0.8, -0.3] * 20
    )

    check(
        not any(
            r.persistent
            or r.intermittent
            or r.recovered
            or r.active_change
            for r in stable
        ),
        "Stable behavior",
    )

    positive = run_sequence(
        [0, 3, 3, 3]
    )

    check(
        not positive[-2].persistent
        and positive[-1].persistent_positive,
        "Persistent positive boundary",
    )

    negative = run_sequence(
        [0, -3, -3, -3]
    )

    check(
        not negative[-2].persistent
        and negative[-1].persistent_negative,
        "Persistent negative boundary",
    )

    intermittent = run_sequence(
        [4, 0, 4, 0, 4]
    )

    check(
        intermittent[-1].intermittent_positive
        and not intermittent[-1].persistent,
        "Intermittent positive change",
    )

    intermittent = run_sequence(
        [-4, 0, -4, 0, -4]
    )

    check(
        intermittent[-1].intermittent_negative
        and not intermittent[-1].persistent,
        "Intermittent negative change",
    )

    alternating = run_sequence(
        [4, -4] * 10
    )

    check(
        not any(
            r.persistent or r.intermittent
            for r in alternating
        ),
        "Opposite directions not combined",
    )

    insufficient = run_sequence(
        [4, None, 4, None, 4]
    )

    check(
        not insufficient[-1].intermittent
        and insufficient[-1].observed_days == 3,
        "Missing days not treated as normal",
    )

    missing = run_sequence(
        [4, 4, None, 4]
    )

    check(
        missing[-1].positive_streak == 1,
        "Missing observation breaks streak",
    )

    expired = run_sequence(
        [4, 4, 4] + [0] * 7
    )

    check(
        expired[-1].positive_days == 0
        and expired[-1].observed_days == 7,
        "Seven-day window expiration",
    )

    recovery = run_sequence(
        [7, 0.5, 0.5, 0.5]
    )

    check(
        recovery[0].active_change
        and not recovery[1].recovered
        and recovery[2].recovered
        and not recovery[2].active_change
        and not recovery[3].recovered,
        "Recovery emitted once",
    )

    recovery = run_sequence(
        [7, 0.5, None, 0.5, 0.5]
    )

    check(
        not recovery[3].recovered
        and recovery[4].recovered,
        "Recovery requires consecutive days",
    )

    recovery = run_sequence(
        [7, 0.5, 2, 0.5, 0.5]
    )

    check(
        not recovery[3].recovered
        and recovery[4].recovered,
        "Recovery interrupted by deviation",
    )

    tracker = ChangePatternTracker()

    tracker.process(
        make_daily(0),
        {"test": make_result(0, 4)},
    )

    tracker.process(
        make_daily(1),
        {"test": make_result(1, 4)},
    )

    changed = tracker.process(
        make_daily(2, ct=20),
        {"test": make_result(2, 4)},
    )["test"]

    check(
        changed.positive_streak == 1
        and changed.observed_days == 1,
        "Cooldown change resets pattern",
    )

    tracker = ChangePatternTracker()

    tracker.process(
        make_daily(0),
        {"test": make_result(0, 4)},
    )

    tracker.process(
        make_daily(1, sufficient=False),
        {"test": make_result(1, 4)},
    )

    result = tracker.process(
        make_daily(2),
        {"test": make_result(2, 4)},
    )["test"]

    check(
        result.positive_streak == 1
        and result.observed_days == 2,
        "Insufficient day excluded",
    )

    try:

        tracker.process(
            make_daily(2),
            {},
        )

    except ValueError:

        check(
            True,
            "Duplicate day rejection",
        )

    else:

        raise AssertionError(
            "Duplicate day accepted"
        )

    history = tuple(
        make_daily(
            day,
            value=100.0 if day < 15 else 200.0,
        )
        for day in range(30)
    )

    original = deepcopy(history)

    changes = evaluate_change_points(
        history
    )

    patterns = evaluate_change_patterns(
        history
    )

    check(
        all(
            not row.results
            for row in patterns[:5]
        ),
        "Cold start excluded",
    )

    check(
        any(
            result.persistent
            for result in patterns[17].results.values()
        ),
        "Persistent change integration",
    )

    check(
        tuple(
            row.decision
            for row in patterns
        )
        == tuple(
            row.decision
            for row in changes
        ),
        "Existing decisions unchanged",
    )

    for period in (7, 14, 21, 30):

        check(
            patterns[:period]
            == evaluate_change_patterns(
                history[:period]
            ),
            f"No future leakage: {period} days",
        )

    check(
        history == original,
        "Input history unchanged",
    )

    check(
        patterns
        == evaluate_change_patterns(history),
        "Deterministic reproduction",
    )

    check(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Final source fingerprint unchanged",
    )

    print(
        "\n========== FINAL SUMMARY =========="
    )

    print(f"Checks passed: {passed}")
    print("Existing threshold changes: 0")
    print("Production changes: 0")
    print("ALL CHANGE PATTERN CHECKS PASSED")


if __name__ == "__main__":
    main()
