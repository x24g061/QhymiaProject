from collections import Counter
from random import Random
from time import perf_counter

from .. import simulator_v3

from ..dataset_v3 import (
    source_fingerprint,
)

from .behavior_switch_v3 import (
    SCENARIOS,
    PROFILE_MAP,
    automation_fraction,
    simulate_switch,
)

from .transition_v3 import (
    TransitionStreamingCollector,
)

from .personal_daily_v3 import (
    extract_daily_history,
)

from .change_point_v3 import (
    evaluate_change_points,
)

from .change_pattern_v3 import (
    evaluate_change_patterns,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
)


SEEDS = (20261228, 20261229)


def snapshot(observations):

    return tuple(
        (
            day.day,
            day.total_operations,
            day.total_requests,
            day.total_events,
            day.rewards,
            day.network,
            day.fishing,
            day.sessions,
            day.cooldown_ready_at_end,
            day.pending_network_events,
        )
        for day in observations
    )


def simulate_original(seed):

    original = (
        simulator_v3.SafeStreamingCollector
    )

    try:

        simulator_v3.SafeStreamingCollector = (
            TransitionStreamingCollector
        )

        return simulator_v3.simulate_player_v3(
            PROFILE_MAP["P02"],
            Random(seed),
            days=30,
            include_independent=True,
            include_fishing=True,
            protect_fishing_start=False,
        )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
        )


def daily_alerts(change, pattern):

    return {
        "CP01": sum(
            result.sudden
            for result in change.results.values()
        ),

        "CP02": sum(
            result.gradual
            for result in change.results.values()
        ),

        "CP03": sum(
            result.persistent
            for result in pattern.results.values()
        ),

        "CP04": sum(
            result.intermittent
            for result in pattern.results.values()
        ),

        "CP05": sum(
            result.recovered
            for result in pattern.results.values()
        ),
    }


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Original source fingerprint changed",
    )

    require(
        all(
            automation_fraction("S01", day) == 0
            for day in range(30)
        ),
        "S01 label mismatch",
    )

    require(
        automation_fraction("S02", 13) == 0
        and automation_fraction("S02", 14) == 1,
        "S02 boundary mismatch",
    )

    require(
        automation_fraction("S03", 14) == 0.125
        and automation_fraction("S03", 21) == 1,
        "S03 transition mismatch",
    )

    require(
        automation_fraction("S04", 14) == 1
        and automation_fraction("S04", 15) == 0,
        "S04 intermittent mismatch",
    )

    require(
        automation_fraction("S05", 20) == 1
        and automation_fraction("S05", 21) == 0,
        "S05 recovery mismatch",
    )

    print("[PASS] Scenario label boundaries")

    total_players = 0
    total_days = 0
    total_events = 0

    for seed in SEEDS:

        baseline = None
        baseline_snapshot = None

        for scenario in SCENARIOS:

            t0 = perf_counter()

            observations, labels = (
                simulate_switch(
                    scenario,
                    seed,
                )
            )

            require(
                len(observations)
                == len(labels)
                == 30,
                "Observation count mismatch",
            )

            require(
                all(
                    day.events_complete
                    and day.network.conservation_valid
                    and day.collector.temporal.conservation_valid
                    and day.collector.action_transitions.conservation_valid
                    for day in observations
                ),
                "Observation conservation failed",
            )

            require(
                len({
                    day.cooldown_mode
                    for day in observations
                }) == 1,
                "Unexpected cooldown mode change",
            )

            history = extract_daily_history(
                observations
            )

            current_snapshot = snapshot(
                observations
            )

            if scenario == "S01":

                baseline = history
                baseline_snapshot = current_snapshot

                original = simulate_original(seed)

                require(
                    current_snapshot
                    == snapshot(original),
                    "S01 original simulation mismatch",
                )

                require(
                    history
                    == extract_daily_history(original),
                    "S01 original feature mismatch",
                )

                del original

            else:

                require(
                    history[:14]
                    == baseline[:14],
                    "Pre-switch feature mismatch",
                )

                require(
                    current_snapshot[:14]
                    == baseline_snapshot[:14],
                    "Pre-switch observation mismatch",
                )

            changes = evaluate_change_points(
                history
            )

            patterns = evaluate_change_patterns(
                history
            )

            require(
                changes[:14]
                == evaluate_change_points(
                    history[:14]
                ),
                "Change point future leakage",
            )

            require(
                patterns[:14]
                == evaluate_change_patterns(
                    history[:14]
                ),
                "Change pattern future leakage",
            )

            counts = Counter()

            print(
                f"\n========== {scenario} "
                f"seed={seed} ==========",
                flush=True,
            )

            for daily, label, change, pattern in zip(
                history,
                labels,
                changes,
                patterns,
            ):

                alerts = daily_alerts(
                    change,
                    pattern,
                )

                phase = (
                    "before"
                    if daily.day < 14
                    else "after"
                )

                counts[f"{phase}_days"] += 1

                counts[f"{phase}_evaluated"] += int(
                    bool(change.results)
                )

                for name, count in alerts.items():

                    counts[
                        f"{phase}_{name}_days"
                    ] += int(count > 0)

                print(
                    f"day={daily.day + 1:02d} "
                    f"automation={label:.3f} "
                    f"operations="
                    f"{daily.context['personal_daily_operations']} "
                    f"compared={len(change.results)} "
                    f"CP01={alerts['CP01']} "
                    f"CP02={alerts['CP02']} "
                    f"CP03={alerts['CP03']} "
                    f"CP04={alerts['CP04']} "
                    f"CP05={alerts['CP05']} "
                    f"reference={change.decision.status}",
                    flush=True,
                )

            print(
                f"Alert summary: {dict(counts)}"
            )

            require(
                snapshot(observations)
                == current_snapshot,
                "Observation mutated",
            )

            total_players += 1
            total_days += len(observations)

            total_events += sum(
                day.total_events
                for day in observations
            )

            print(
                f"Runtime: "
                f"{perf_counter() - t0:.3f}s",
                flush=True,
            )

            del observations

    require(
        total_players == 16,
        "Player count mismatch",
    )

    require(
        total_days == 480,
        "Day count mismatch",
    )

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Final source fingerprint changed",
    )

    print(
        "\n========== FINAL SUMMARY =========="
    )

    print(f"Scenario runs: {total_players}")
    print(f"Observation days: {total_days}")
    print(f"Events: {total_events:,}")
    print("Original simulation equivalence: PASS")
    print("Pre-switch equivalence: PASS")
    print("Future information leakage: PASS")
    print("Existing threshold changes: 0")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL BEHAVIOR SWITCH CHECKS PASSED")


if __name__ == "__main__":
    main()
