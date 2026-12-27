from dataclasses import replace
from copy import deepcopy

from ..dataset_v3 import source_fingerprint

from .personal_daily_v3 import DailyBehavior

from .personal_baseline_v3 import (
    PersonalDeviation,
)

from .personal_features_v3 import (
    evaluate_personal_days,
)

from .change_point_v3 import (
    CUSUMState,
    ChangePointTracker,
    evaluate_change_points,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
)


def make_daily(
    day,
    value=100.0,
    sufficient=True,
    ct=40,
):

    behavior = {
        "personal_daily_operations": value,
        "personal_daily_active_seconds": value,
        "personal_daily_active_density": value,
        "personal_daily_session_count": value,
        "personal_daily_longest_session": value,
        "distribution_all_cv": value,
        "transition_raw_n2_conditional_entropy":
            value,
    }

    context = {
        "personal_daily_operations":
            100 if sufficient else 0,

        "personal_daily_sufficient":
            int(sufficient),

        "personal_daily_debug": 0,
        "personal_daily_beginner": 0,
        "personal_daily_exploration_ct": ct,
        "personal_daily_arena_ct": ct,
    }

    return DailyBehavior(
        day=day,
        behavior=behavior,
        context=context,
    )


def make_deviation(distance):

    return PersonalDeviation(
        feature="test",
        observed=100 + distance,
        center=100,
        signed_distance=distance,
        score=100 * abs(distance)
            / (abs(distance) + 3),
        samples=14,
        mature=True,
    )


def run_sequence(values):

    tracker = ChangePointTracker()

    return [
        tracker.process(
            make_daily(day),
            {
                "test": make_deviation(value)
            },
        )["test"]

        for day, value in enumerate(values)
    ]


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
        "========== CHANGE POINT CHECK =========="
    )

    check(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Original source fingerprint",
    )

    stable = run_sequence(
        [0.2, -0.3, 0.4, -0.2] * 20
    )

    check(
        not any(
            r.sudden or r.gradual
            for r in stable
        ),
        "Stable behavior",
    )

    positive = run_sequence([0, 0, 6])

    check(
        positive[-1].sudden_positive,
        "Sudden positive change",
    )

    negative = run_sequence([0, 0, -6])

    check(
        negative[-1].sudden_negative,
        "Sudden negative change",
    )

    gradual = run_sequence([1.5] * 8)

    check(
        not any(r.sudden for r in gradual)
        and gradual[-1].gradual_positive,
        "Gradual positive change",
    )

    gradual = run_sequence([-1.5] * 8)

    check(
        not any(r.sudden for r in gradual)
        and gradual[-1].gradual_negative,
        "Gradual negative change",
    )

    boundary = run_sequence([1.5] * 8)

    check(
        boundary[-2].cusum_positive == 7.0
        and not boundary[-2].gradual
        and boundary[-1].cusum_positive == 8.0
        and boundary[-1].gradual,
        "Exact CUSUM threshold",
    )

    alternating = run_sequence(
        [2.0, -2.0] * 30
    )

    check(
        not any(
            r.sudden or r.gradual
            for r in alternating
        ),
        "Alternating deviations",
    )

    state = CUSUMState()

    state.consume(1000)

    check(
        state.positive == 9.5,
        "Extreme input clipping",
    )

    state.reset()

    check(
        state.positive == 0
        and state.negative == 0,
        "CUSUM reset",
    )

    tracker = ChangePointTracker()

    tracker.process(
        make_daily(0),
        {"test": make_deviation(5)},
    )

    tracker.process(
        make_daily(1),
        {},
    )

    result = tracker.process(
        make_daily(2),
        {"test": make_deviation(2)},
    )["test"]

    check(
        result.cusum_positive == 1.5,
        "Missing feature resets accumulation",
    )

    tracker = ChangePointTracker()

    tracker.process(
        make_daily(0),
        {"test": make_deviation(5)},
    )

    result = tracker.process(
        make_daily(2),
        {"test": make_deviation(2)},
    )["test"]

    check(
        result.cusum_positive == 1.5,
        "Missing calendar day reset",
    )

    tracker = ChangePointTracker()

    tracker.process(
        make_daily(0),
        {"test": make_deviation(5)},
    )

    result = tracker.process(
        make_daily(1, ct=20),
        {"test": make_deviation(2)},
    )["test"]

    check(
        result.cusum_positive == 1.5,
        "Cooldown context change reset",
    )

    tracker = ChangePointTracker()

    tracker.process(
        make_daily(0),
        {"test": make_deviation(5)},
    )

    skipped = tracker.process(
        make_daily(1, sufficient=False),
        {"test": make_deviation(5)},
    )

    result = tracker.process(
        make_daily(2),
        {"test": make_deviation(2)},
    )["test"]

    check(
        skipped == {}
        and result.cusum_positive == 1.5,
        "Insufficient observation reset",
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

    for value in (
        float("nan"),
        float("inf"),
        float("-inf"),
    ):

        state = CUSUMState()

        try:

            state.consume(value)

        except ValueError:

            check(
                True,
                f"Invalid input rejected: {value}",
            )

        else:

            raise AssertionError(
                "Invalid input accepted"
            )

    history = tuple(
        make_daily(
            day,
            value=100.0 if day < 15 else 200.0,
        )
        for day in range(30)
    )

    original = deepcopy(history)

    results = evaluate_change_points(history)

    check(
        all(
            not row.results
            for row in results[:5]
        ),
        "Cold start has no detection",
    )

    check(
        not any(
            result.sudden or result.gradual
            for row in results[:15]
            for result in row.results.values()
        ),
        "Stable baseline has no alerts",
    )

    check(
        any(
            result.sudden
            for result in results[15].results.values()
        ),
        "Abrupt change detected on change day",
    )

    check(
        all(
            result.mature
            for result in results[15].results.values()
        ),
        "Mature reference retained",
    )

    check(
        results[15].decision.status == "HELD",
        "Existing baseline hold preserved",
    )

    existing = evaluate_personal_days(history)

    check(
        tuple(
            row.decision
            for row in results
        )
        == tuple(
            row.decision
            for row in existing
        ),
        "Existing update decisions unchanged",
    )

    for period in (7, 14, 21, 30):

        check(
            results[:period]
            == evaluate_change_points(
                history[:period]
            ),
            f"No future leakage: {period} days",
        )

    check(
        history == original,
        "Input history unchanged",
    )

    check(
        results
        == evaluate_change_points(history),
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
    print("ALL CHANGE POINT CHECKS PASSED")


if __name__ == "__main__":
    main()
