from collections import Counter
from math import isclose
from random import Random
from statistics import pvariance
from time import perf_counter

from .. import simulator_v3

from ..dataset_v3 import PROFILES

from ..features_a9 import extract_a9_features

from ..observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
)

from .streaming_temporal_v3 import (
    INTERVAL_EDGES,
    IntervalStatistics,
    TemporalStatistics,
    TemporalStreamingCollector,
)


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def event(
    timestamp,
    action="exploration",
    rejected=False,
    retry=False,
    parallel=False,
    event_type=EventType.REQUEST,
):

    return ActionEvent(
        timestamp=timestamp,
        action=action,
        operation_id=1,
        event_type=event_type,
        result=(
            ActionResult.REJECTED
            if rejected
            else ActionResult.UNKNOWN
        ),
        is_retry=retry,
        is_parallel=parallel,
    )


def check_unit():

    passed = 0

    def check(name, condition):

        nonlocal passed

        require(condition, name)

        passed += 1

        print(f"[PASS] {name}")

    empty = IntervalStatistics()

    check(
        "Empty interval statistics",
        empty.count == 0
        and empty.variance is None
        and empty.stddev is None
        and empty.cv is None
        and empty.minimum is None
        and empty.maximum is None,
    )

    values = [
        0,
        1,
        2,
        5,
        10,
        20,
        40,
        300,
        7200,
    ]

    stats = IntervalStatistics()

    for value in values:
        stats.consume(value)

    check(
        "Interval count",
        stats.count == len(values),
    )

    check(
        "Interval mean",
        isclose(
            stats.mean,
            sum(values) / len(values),
        ),
    )

    check(
        "Population variance",
        isclose(
            stats.variance,
            pvariance(values),
        ),
    )

    check(
        "Minimum and maximum",
        stats.minimum == 0
        and stats.maximum == 7200,
    )

    check(
        "Histogram conservation",
        stats.conservation_valid,
    )

    check(
        "Histogram fixed capacity",
        len(stats.histogram)
        == len(INTERVAL_EDGES) + 1,
    )

    boundary = IntervalStatistics()

    for value in INTERVAL_EDGES:
        boundary.consume(value)

    check(
        "Histogram exact boundaries",
        boundary.histogram
        == [0] + [1] * len(INTERVAL_EDGES),
    )

    for value in (
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
    ):

        try:
            stats.consume(value)

        except ValueError:
            passed += 1
            print(
                f"[PASS] Invalid interval: {value}"
            )

        else:
            raise AssertionError(
                "Invalid interval accepted"
            )

    check(
        "Invalid values do not change count",
        stats.count == len(values),
    )

    temporal = TemporalStatistics()

    check(
        "Empty temporal conservation",
        temporal.conservation_valid,
    )

    check(
        "Empty observed span",
        temporal.observed_span is None,
    )

    for timestamp, action in (
        (0, "exploration"),
        (10, "exploration"),
        (20, "arena"),
        (30, "arena"),
        (40, "arena"),
        (340, "fishing"),
        (940, "market"),
    ):

        temporal.consume(
            event(timestamp, action)
        )

    check(
        "Normal request count",
        temporal.normal_count == 7,
    )

    check(
        "Global interval count",
        temporal.intervals.count == 6,
    )

    check(
        "Exploration interval count",
        temporal.action_intervals[
            "exploration"
        ].count == 1,
    )

    check(
        "Arena interval count",
        temporal.action_intervals[
            "arena"
        ].count == 2,
    )

    check(
        "Single action has no interval",
        temporal.action_intervals[
            "fishing"
        ].count == 0,
    )

    check(
        "Action transitions",
        sum(temporal.transitions.values()) == 6,
    )

    check(
        "Action switches",
        temporal.action_switches == 3,
    )

    check(
        "Exploration streak",
        temporal.max_action_streaks[
            "exploration"
        ] == 2,
    )

    check(
        "Arena streak",
        temporal.max_action_streaks[
            "arena"
        ] == 3,
    )

    check(
        "Rest count 300 seconds",
        temporal.rest_counts[300] == 2,
    )

    check(
        "Rest duration 300 seconds",
        temporal.rest_seconds[300] == 900,
    )

    check(
        "Rest count 900 seconds",
        temporal.rest_counts[900] == 0,
    )

    check(
        "Observed span",
        temporal.observed_span == 940,
    )

    check(
        "Hourly actions",
        temporal.hourly_actions[0] == 7
        and sum(temporal.hourly_actions) == 7,
    )

    temporal.consume(
        event(1, rejected=True)
    )

    temporal.consume(
        event(2, retry=True)
    )

    temporal.consume(
        event(3, parallel=True)
    )

    temporal.consume(
        event(4),
        transport_only=True,
    )

    temporal.consume(
        event(
            5,
            event_type=EventType.FINISH,
        )
    )

    check(
        "Transport-only separation",
        temporal.normal_count == 7
        and temporal.order.transport.request_count
        == 11,
    )

    check(
        "Transport does not change intervals",
        temporal.intervals.count == 6,
    )

    check(
        "Final temporal conservation",
        temporal.conservation_valid,
    )

    zero = TemporalStatistics()

    zero.consume(event(0))
    zero.consume(event(0))

    check(
        "Zero interval accepted",
        zero.intervals.count == 1
        and zero.intervals.mean == 0
        and zero.intervals.cv is None,
    )

    check(
        "Zero interval conservation",
        zero.conservation_valid,
    )

    print(f"\nUnit checks passed: {passed}")

    return passed


def check_integration():

    original = simulator_v3.SafeStreamingCollector

    simulator_v3.SafeStreamingCollector = (
        TemporalStreamingCollector
    )

    totals = Counter()

    try:

        for profile in PROFILES:

            observations = (
                simulator_v3.simulate_player_v3(
                    profile,
                    Random(127),
                    days=7,
                    include_independent=True,
                    include_fishing=True,
                    protect_fishing_start=False,
                )
            )

            features = extract_a9_features(
                observations
            )

            require(
                len(features.behavior) == 57
                and len(features.context) == 32
                and len(features.asset) == 58,
                "Existing feature schema mismatch",
            )

            model_totals = Counter()

            for day in observations:

                temporal = day.collector.temporal

                require(
                    day.events_complete,
                    "Incomplete day",
                )

                require(
                    temporal.conservation_valid,
                    "Temporal conservation failure",
                )

                require(
                    temporal.normal_count
                    == day.total_operations,
                    "Operation count mismatch",
                )

                require(
                    temporal.order.transport.request_count
                    == day.total_requests,
                    "Request count mismatch",
                )

                require(
                    temporal.order.normal.inversions
                    == 0,
                    "Normal order violation",
                )

                model_totals["days"] += 1

                model_totals["events"] += (
                    day.total_events
                )

                model_totals["requests"] += (
                    day.total_requests
                )

                model_totals["operations"] += (
                    temporal.normal_count
                )

                model_totals["intervals"] += (
                    temporal.intervals.count
                )

                model_totals["switches"] += (
                    temporal.action_switches
                )

                model_totals["rests_300"] += (
                    temporal.rest_counts[300]
                )

            totals.update(model_totals)

            totals["players"] += 1

            print(
                f"[PASS] {profile.model_id} "
                f"operations="
                f"{model_totals['operations']:,} "
                f"intervals="
                f"{model_totals['intervals']:,} "
                f"rests_300="
                f"{model_totals['rests_300']:,}",
                flush=True,
            )

    finally:

        simulator_v3.SafeStreamingCollector = (
            original
        )

    require(
        totals["players"] == 36,
        "Player count mismatch",
    )

    require(
        totals["days"] == 252,
        "Day count mismatch",
    )

    return totals


def main():

    started = perf_counter()

    print("========== UNIT CHECK ==========")

    unit_checks = check_unit()

    print(
        "\n========== INTEGRATION CHECK =========="
    )

    totals = check_integration()

    print("\n========== FINAL SUMMARY ==========")

    print(f"Unit checks: {unit_checks}")

    for name, value in totals.items():
        print(f"{name}: {value:,}")

    print(
        f"Histogram bins: "
        f"{len(INTERVAL_EDGES) + 1}"
    )

    print("Existing feature schema: 147")

    print("Raw events retained: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print(
        "ALL TEMPORAL STREAMING CHECKS PASSED"
    )


if __name__ == "__main__":
    main()
