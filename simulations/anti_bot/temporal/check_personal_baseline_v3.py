from math import isclose

from .personal_daily_v3 import DailyBehavior

from .personal_baseline_v3 import (
    build_personal_baselines,
    calculate_deviation,
    evaluate_personal_day,
    evaluate_personal_history,
)


PASSED = 0


def check(condition, name):

    global PASSED

    if not condition:
        raise AssertionError(name)

    PASSED += 1
    print(f"[PASS] {name}")


def daily(
    day,
    value=500,
    *,
    debug=0,
    beginner=0,
    exploration_ct=40,
    arena_ct=40,
    sufficient=1,
):

    return DailyBehavior(
        day=day,

        behavior={
            "operations": value,
        },

        context={
            "personal_daily_debug": debug,
            "personal_daily_beginner": beginner,

            "personal_daily_exploration_ct":
                exploration_ct,

            "personal_daily_arena_ct":
                arena_ct,

            "personal_daily_sufficient":
                sufficient,
        },
    )


def expect_error(function, name):

    try:
        function()

    except ValueError:
        check(True, name)

    else:
        check(False, name)


def main():

    history = [
        daily(i)
        for i in range(14)
    ]

    target = daily(14)

    baseline = build_personal_baselines(
        history,
        target,
    )["operations"]

    check(
        baseline.samples == 14,
        "Reference sample count",
    )

    check(
        baseline.center == 500,
        "Median baseline",
    )

    check(
        baseline.mad == 0,
        "Constant behavior MAD",
    )

    check(
        baseline.scale == 25,
        "Relative scale floor",
    )

    check(
        baseline.mature,
        "Mature baseline",
    )

    normal = calculate_deviation(
        500,
        baseline,
    )

    check(
        normal.score == 0,
        "Unchanged behavior",
    )

    increase = calculate_deviation(
        3000,
        baseline,
    )

    decrease = calculate_deviation(
        100,
        baseline,
    )

    check(
        increase.signed_distance > 0,
        "Positive deviation",
    )

    check(
        decrease.signed_distance < 0,
        "Negative deviation",
    )

    check(
        0 < increase.score < 100,
        "Bounded anomaly score",
    )

    check(
        increase.score > decrease.score,
        "Deviation magnitude ordering",
    )

    check(
        calculate_deviation(
            None,
            baseline,
        ) is None,
        "Missing observation",
    )

    check(
        evaluate_personal_day(
            history[:4],
            target,
        ) == {},
        "Insufficient history",
    )

    provisional = build_personal_baselines(
        history[:5],
        target,
    )["operations"]

    check(
        not provisional.mature,
        "Provisional baseline",
    )

    check(
        evaluate_personal_day(
            history,
            daily(14, sufficient=0),
        ) == {},
        "Insufficient target observations",
    )

    check(
        evaluate_personal_day(
            history,
            daily(14, debug=1),
        ) == {},
        "Debug context isolation",
    )

    check(
        evaluate_personal_day(
            history,
            daily(14, beginner=1),
        ) == {},
        "Beginner context isolation",
    )

    check(
        evaluate_personal_day(
            history,
            daily(14, exploration_ct=20),
        ) == {},
        "Exploration cooldown isolation",
    )

    check(
        evaluate_personal_day(
            history,
            daily(14, arena_ct=20),
        ) == {},
        "Arena cooldown isolation",
    )

    contaminated = [
        daily(i, 500 if i < 13 else 100000)
        for i in range(14)
    ]

    robust = build_personal_baselines(
        contaminated,
        target,
    )["operations"]

    check(
        robust.center == 500,
        "Single outlier resistance",
    )

    check(
        robust.mad == 0,
        "Robust dispersion",
    )

    long_history = [
        daily(i, i)
        for i in range(60)
    ]

    recent = build_personal_baselines(
        long_history,
        daily(60),
    )["operations"]

    check(
        recent.samples == 30,
        "Maximum reference window",
    )

    check(
        recent.first_day == 30
        and recent.last_day == 59,
        "Reference window boundaries",
    )

    check(
        isclose(recent.center, 44.5),
        "Window median",
    )

    expect_error(
        lambda: build_personal_baselines(
            history + [target],
            target,
        ),
        "Current day rejection",
    )

    expect_error(
        lambda: build_personal_baselines(
            history + [daily(15)],
            target,
        ),
        "Future day rejection",
    )

    expect_error(
        lambda: build_personal_baselines(
            history + [history[0]],
            target,
        ),
        "Duplicate day rejection",
    )

    check(
        build_personal_baselines(
            list(reversed(history)),
            target,
        )["operations"] == baseline,
        "History ordering invariance",
    )

    zero_history = [
        daily(i, 0)
        for i in range(14)
    ]

    zero = build_personal_baselines(
        zero_history,
        daily(14, 1),
    )["operations"]

    check(
        zero.scale > 0,
        "Zero baseline protection",
    )

    check(
        0 < calculate_deviation(
            1,
            zero,
        ).score <= 100,
        "Zero baseline deviation",
    )

    missing_history = [
        daily(i, None if i < 10 else 500)
        for i in range(14)
    ]

    check(
        build_personal_baselines(
            missing_history,
            target,
        ) == {},
        "Per-feature sample eligibility",
    )

    sequence = history + [
        daily(14, 3000),
        daily(15, 500),
    ]

    evaluated = evaluate_personal_history(
        sequence,
    )

    check(
        all(not row for row in evaluated[:5]),
        "Cold-start behavior",
    )

    check(
        evaluated[14]["operations"].score
        == increase.score,
        "Chronological deviation",
    )

    check(
        evaluated[:10]
        == evaluate_personal_history(
            sequence[:10]
        ),
        "Future information isolation",
    )

    check(
        evaluated
        == evaluate_personal_history(sequence),
        "Deterministic evaluation",
    )

    expect_error(
        lambda: evaluate_personal_history(
            list(reversed(sequence))
        ),
        "Non-chronological history rejection",
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Unit checks passed: {PASSED}")
    print(f"Normal score: {normal.score:.6f}")
    print(f"Increase score: {increase.score:.6f}")
    print(f"Decrease score: {decrease.score:.6f}")

    print("Current information leakage: 0")
    print("Future information leakage: 0")
    print("Production changes: 0")

    print("ALL PERSONAL BASELINE CHECKS PASSED")


if __name__ == "__main__":
    main()
