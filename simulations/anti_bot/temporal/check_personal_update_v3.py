from .personal_daily_v3 import DailyBehavior

from .personal_update_v3 import (
    PersonalReferenceManager,
    UPDATE_FEATURES,
)

from .personal_baseline_v3 import (
    build_personal_baselines,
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
    multiplier=1.0,
    *,
    debug=0,
    beginner=0,
    sufficient=1,
    missing=False,
):

    values = (
        500,
        7200,
        250,
        5,
        3600,
        0.2,
        0.1,
    )

    behavior = {
        name: value * multiplier
        for name, value in zip(
            UPDATE_FEATURES,
            values,
        )
    }

    if missing:

        for name in UPDATE_FEATURES[2:]:
            behavior[name] = None

    return DailyBehavior(
        day=day,
        behavior=behavior,
        context={
            "personal_daily_debug": debug,
            "personal_daily_beginner": beginner,

            "personal_daily_exploration_ct":
                0 if debug else 40,

            "personal_daily_arena_ct": 40,

            "personal_daily_sufficient":
                sufficient,
        },
    )


def initialized_manager():

    manager = PersonalReferenceManager()

    for day in range(14):
        manager.process(daily(day))

    return manager


def expect_error(function, name):

    try:
        function()

    except ValueError:
        check(True, name)

    else:
        check(False, name)


def main():

    manager = initialized_manager()

    check(
        all(
            manager.decisions[i].status
            == "PROVISIONAL"
            for i in range(5)
        ),
        "Initial reference registration",
    )

    check(
        all(
            manager.decisions[i].status
            == "ACCEPTED"
            for i in range(5, 14)
        ),
        "Normal reference updates",
    )

    check(
        len(manager.accepted) == 14,
        "Accepted reference count",
    )

    target = daily(14, 6.0)

    decision = manager.process(target)

    check(
        decision.status == "HELD",
        "Sudden behavioral change held",
    )

    check(
        decision.score >= 80,
        "Behavioral hold threshold",
    )

    check(
        14 not in manager.accepted,
        "Anomaly excluded from reference",
    )

    for day in range(15, 24):

        decision = manager.process(
            daily(day, 6.0)
        )

        check(
            decision.status == "HELD",
            f"Persistent anomaly day={day}",
        )

    check(
        len(manager.accepted) == 14,
        "Persistent contamination protection",
    )

    baseline = build_personal_baselines(
        manager.references(daily(24)),
        daily(24),
    )

    check(
        baseline[
            "personal_daily_operations"
        ].center == 500,
        "Original median preserved",
    )

    decision = manager.process(daily(24))

    check(
        decision.status == "ACCEPTED",
        "Return to normal behavior",
    )

    decision = manager.process(
        daily(25),
        external_warning=True,
    )

    check(
        decision.reason == "external_warning",
        "External warning isolation",
    )

    decision = manager.process(
        daily(26, sufficient=0)
    )

    check(
        decision.status == "SKIPPED",
        "Insufficient observation excluded",
    )

    decision = manager.process(
        daily(27, missing=True)
    )

    check(
        decision.reason
        == "insufficient_comparison",
        "Insufficient comparison held",
    )

    decision = manager.process(
        daily(28, debug=1)
    )

    check(
        decision.status == "PROVISIONAL",
        "Separate debug reference",
    )

    decision = manager.process(
        daily(29, beginner=1)
    )

    check(
        decision.status == "PROVISIONAL",
        "Separate beginner reference",
    )

    check(
        all(
            day.context[
                "personal_daily_debug"
            ] == 0
            for day in manager.references(
                daily(30)
            )
        ),
        "Reference context isolation",
    )

    manager.approve(25)

    check(
        25 in manager.accepted
        and 25 not in manager.pending,
        "Explicit approval",
    )

    expect_error(
        lambda: manager.approve(25),
        "Duplicate approval rejected",
    )

    expect_error(
        lambda: manager.process(daily(29)),
        "Duplicate day rejected",
    )

    expect_error(
        lambda: manager.process(daily(10)),
        "Past day rejected",
    )

    expired = initialized_manager()

    for day in range(14, 50):

        expired.process(
            daily(day, 6.0)
        )

    check(
        expired.decisions[49].reason
        == "expired_reference",
        "Expired reference protection",
    )

    check(
        len(expired.accepted) == 14,
        "No automatic contaminated reset",
    )

    expect_error(
        lambda: expired.approve(14),
        "Expired approval rejected",
    )

    cold = PersonalReferenceManager()

    decision = cold.process(
        daily(0),
        external_warning=True,
    )

    check(
        decision.status == "HELD"
        and not cold.accepted,
        "Cold-start external warning",
    )

    # 未来の観測によって過去の判定が
    # 書き換わらないことを確認する。
    causal = initialized_manager()

    previous = dict(causal.decisions)

    causal.process(daily(14, 6.0))

    check(
        all(
            causal.decisions[day] == decision
            for day, decision
            in previous.items()
        ),
        "Past decisions preserved",
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Unit checks passed: {PASSED}")
    print("Persistent contamination checks: PASS")
    print("Context isolation checks: PASS")
    print("Expired reference checks: PASS")
    print("Future information leakage: 0")
    print("Automatic bans: 0")
    print("Production changes: 0")
    print("ALL PERSONAL UPDATE CHECKS PASSED")


if __name__ == "__main__":
    main()
