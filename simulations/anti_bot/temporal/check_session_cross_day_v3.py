from collections import Counter
from random import Random
from types import SimpleNamespace
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .order_v3 import ACTIONS

from .streaming_temporal_v3 import REST_THRESHOLDS

from .session_v3 import (
    ObservedSessionStatistics,
    SessionStreamingCollector,
)

from .session_cross_day_v3 import merge_session_days

from .check_session_v3 import (
    close,
    reference_sessions,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    combined_features,
)

from .check_autocorrelation_v3 import run_player


def make_observations(days):

    observations = []

    for index, events in enumerate(days):

        stats = ObservedSessionStatistics()

        for timestamp, action in events:
            stats.consume(timestamp, action)

        observations.append(
            SimpleNamespace(
                day=index,
                events_complete=True,
                collector=SimpleNamespace(
                    observed_sessions=stats
                ),
            )
        )

    return observations


def check_reference(days):

    observations = make_observations(days)

    summaries = merge_session_days(observations)

    events = [
        (index * 86400 + timestamp, action)
        for index, items in enumerate(days)
        for timestamp, action in items
    ]

    for threshold, actual in summaries.items():

        groups = reference_sessions(
            events,
            threshold,
        )

        durations = [
            group[-1][0] - group[0][0]
            for group in groups
        ]

        rests = [
            b[0][0] - a[-1][0]
            for a, b in zip(groups, groups[1:])
        ]

        require(
            actual.session_count == len(groups),
            "Session count mismatch",
        )

        require(
            actual.operations == len(events),
            "Operation count mismatch",
        )

        require(
            close(actual.active_seconds, sum(durations)),
            "Active duration mismatch",
        )

        require(
            close(
                actual.longest_session_seconds,
                max(durations, default=0),
            ),
            "Longest session mismatch",
        )

        require(
            actual.rest_count == len(rests),
            "Rest count mismatch",
        )

        require(
            close(actual.rest_seconds, sum(rests)),
            "Rest duration mismatch",
        )

        require(
            actual.resume_actions == Counter(
                group[0][1]
                for group in groups[1:]
            ),
            "Resume action mismatch",
        )

        require(
            actual.resume_transitions == Counter(
                (a[-1][1], b[0][1])
                for a, b in zip(groups, groups[1:])
            ),
            "Resume transition mismatch",
        )

        active_days = [
            (index, items)
            for index, items in enumerate(days)
            if items
        ]

        boundary_gaps = [
            (j - i) * 86400
            + b[0][0] - a[-1][0]
            for (i, a), (j, b)
            in zip(active_days, active_days[1:])
        ]

        require(
            actual.cross_day_connections == sum(
                gap < threshold
                for gap in boundary_gaps
            ),
            "Connection count mismatch",
        )

        require(
            actual.cross_day_rests == sum(
                gap >= threshold
                for gap in boundary_gaps
            ),
            "Boundary rest mismatch",
        )

        require(
            actual.conservation_valid,
            "Conservation failure",
        )


def unit_checks():

    cases = [
        [[]],
        [[], [], []],
        [[(0, "arena")]],
        [
            [(86399, "arena")],
            [(0, "market")],
        ],
        [
            [(86399, "arena")],
            [],
            [(0, "market")],
        ],
    ]

    for threshold in REST_THRESHOLDS:

        for gap in (
            threshold - 0.001,
            threshold,
            threshold + 0.001,
        ):

            cases.append([
                [(86399, "exploration")],
                [(gap - 1, "arena")],
            ])

    # 7日間連続で活動するケース
    cases.append([
        [
            (timestamp, "exploration")
            for timestamp in range(0, 86400, 20)
        ]
        for _ in range(7)
    ])

    rng = Random(20261223)

    for _ in range(100):

        days = []

        for _ in range(7):

            count = rng.randint(0, 300)

            timestamps = sorted(
                rng.uniform(0, 86399)
                for _ in range(count)
            )

            days.append([
                (timestamp, rng.choice(ACTIONS))
                for timestamp in timestamps
            ])

        cases.append(days)

    for days in cases:
        check_reference(days)

    print(
        f"[PASS] Reference comparisons: {len(cases)}"
    )

    for mode in ("missing", "duplicate", "incomplete"):

        observations = make_observations([
            [(0, "arena")],
            [(0, "market")],
        ])

        if mode == "missing":
            observations[1].day = 2

        elif mode == "duplicate":
            observations[1].day = 0

        else:
            observations[1].events_complete = False

        try:
            merge_session_days(observations)
        except ValueError:
            print(f"[PASS] Invalid input: {mode}")
        else:
            raise AssertionError(
                f"Invalid input accepted: {mode}"
            )


def main():

    started = perf_counter()

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    unit_checks()

    print("\n========== MODEL CHECKS ==========")

    total_events = 0
    total_connections = Counter()
    total_boundary_rests = Counter()

    results = {}

    for profile in PROFILES:

        observations, state, elapsed = run_player(
            profile,
            127,
            SessionStreamingCollector,
        )

        before = combined_features(observations)

        summaries = merge_session_days(observations)

        require(
            before == combined_features(observations),
            "Existing features changed",
        )

        require(
            len(before) == 1087,
            "Existing feature count mismatch",
        )

        for threshold, summary in summaries.items():

            daily_count = sum(
                day.collector.observed_sessions
                .groups[threshold].session_count
                for day in observations
            )

            require(
                daily_count
                - summary.cross_day_connections
                == summary.session_count,
                "Daily session conservation failure",
            )

            total_connections[threshold] += (
                summary.cross_day_connections
            )

            total_boundary_rests[threshold] += (
                summary.cross_day_rests
            )

        total_events += sum(
            day.total_events
            for day in observations
        )

        results[profile.model_id] = summaries

        group = summaries[300]

        print(
            f"[PASS] {profile.model_id} "
            f"sessions={group.session_count} "
            f"connections={group.cross_day_connections} "
            f"longest={group.longest_session_seconds:.2f}s",
            flush=True,
        )

        del observations

    for player, bot in (
        ("P02", "B07"),
        ("P14", "B16"),
    ):

        require(
            results[player] == results[bot],
            "Mimic equivalence failure",
        )

        print(f"[PASS] Mimic: {player}/{bot}")

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Observation days: {len(PROFILES) * 7}")
    print(f"Events: {total_events:,}")

    for threshold in REST_THRESHOLDS:

        print(
            f"Threshold {threshold}s: "
            f"connections={total_connections[threshold]} "
            f"boundary_rests={total_boundary_rests[threshold]}"
        )

    print("Existing candidates: 1087")
    print("Existing feature changes: 0")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL CROSS-DAY SESSION CHECKS PASSED")


if __name__ == "__main__":
    main()
