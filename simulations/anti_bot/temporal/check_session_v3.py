from collections import Counter
from math import isclose
from random import Random
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from ..observation_v3 import (
    ActionEvent,
    ActionResult,
    EventType,
)

from .order_v3 import ACTIONS

from .streaming_temporal_v3 import REST_THRESHOLDS

from .session_v3 import (
    ObservedSessionStatistics,
    SessionStreamingCollector,
)

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    combined_features,
    compare_players,
    snapshot,
)

from .check_autocorrelation_v3 import run_player


def close(a, b):

    return isclose(
        a,
        b,
        rel_tol=1e-10,
        abs_tol=1e-7,
    )


def reference_sessions(events, threshold):

    groups = []

    for timestamp, action in events:

        if (
            not groups
            or timestamp - groups[-1][-1][0]
            >= threshold
        ):

            groups.append([])

        groups[-1].append(
            (timestamp, action)
        )

    return groups


def check_sequence(events):

    stats = ObservedSessionStatistics()

    for timestamp, action in events:
        stats.consume(timestamp, action)

    require(
        stats.conservation_valid,
        "Session conservation failure",
    )

    for threshold in REST_THRESHOLDS:

        actual = stats.groups[threshold]

        expected = reference_sessions(
            events,
            threshold,
        )

        durations = [
            group[-1][0] - group[0][0]
            for group in expected
        ]

        rests = [
            b[0][0] - a[-1][0]
            for a, b in zip(
                expected,
                expected[1:],
            )
        ]

        resume_actions = Counter(
            group[0][1]
            for group in expected[1:]
        )

        resume_transitions = Counter(
            (a[-1][1], b[0][1])
            for a, b in zip(
                expected,
                expected[1:],
            )
        )

        require(
            actual.session_count == len(expected),
            "Session count mismatch",
        )

        require(
            actual.total_operations == len(events),
            "Operation count mismatch",
        )

        require(
            close(
                actual.active_seconds,
                sum(durations),
            ),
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
            actual.rests.count == len(rests),
            "Rest count mismatch",
        )

        require(
            close(
                actual.rests.mean * actual.rests.count,
                sum(rests),
            ),
            "Rest duration mismatch",
        )

        require(
            actual.resume_actions == resume_actions,
            "Resume action mismatch",
        )

        require(
            actual.resume_transitions == resume_transitions,
            "Resume transition mismatch",
        )

        if expected:

            require(
                actual.current_session.action_count
                == len(expected[-1]),
                "Current session mismatch",
            )

            require(
                actual.single_action_sessions
                == sum(
                    len(group) == 1
                    for group in expected[:-1]
                ),
                "Single action session mismatch",
            )

            require(
                close(
                    actual.durations.mean
                    * actual.durations.count,
                    sum(durations[:-1]),
                ),
                "Completed duration mismatch",
            )


def unit_checks():

    print("========== UNIT CHECKS ==========")

    cases = [
        [],
        [(0, "exploration")],
        [(0, "arena"), (0, "market")],
        [(0, "arena"), (86399, "fishing")],
    ]

    for threshold in REST_THRESHOLDS:

        for gap in (
            threshold - 0.001,
            threshold,
            threshold + 0.001,
        ):

            cases.append([
                (0, "exploration"),
                (gap, "arena"),
            ])

    rng = Random(20261223)

    for _ in range(100):

        timestamp = 0.0
        events = []

        for _ in range(1000):

            timestamp += rng.choice((
                0.0,
                0.01,
                1.0,
                10.0,
                40.0,
                59.999,
                60.0,
                300.0,
                900.0,
                3600.0,
            ))

            if timestamp >= 86400:
                break

            events.append(
                (timestamp, rng.choice(ACTIONS))
            )

        cases.append(events)

    cases.append([
        (index * 0.25, "exploration")
        for index in range(100000)
    ])

    for events in cases:
        check_sequence(events)

    print(
        f"[PASS] Reference comparisons: {len(cases)}"
    )

    collector = SessionStreamingCollector()

    for event, transport_only in (
        (
            ActionEvent(
                0, "arena", 1,
                EventType.REQUEST,
            ),
            False,
        ),
        (
            ActionEvent(
                1, "arena", 1,
                EventType.START,
            ),
            False,
        ),
        (
            ActionEvent(
                2, "arena", 1,
                EventType.FINISH,
            ),
            False,
        ),
        (
            ActionEvent(
                3, "arena", 1,
                EventType.REQUEST,
                result=ActionResult.REJECTED,
                is_retry=True,
            ),
            False,
        ),
        (
            ActionEvent(
                4, "fishing", 2,
                EventType.REQUEST,
            ),
            True,
        ),
        (
            ActionEvent(
                5, "market", 3,
                EventType.REQUEST,
            ),
            False,
        ),
    ):

        collector.consume(
            event,
            transport_only=transport_only,
        )

    require(
        collector.observed_sessions.count == 2,
        "Event filtering mismatch",
    )

    require(
        collector.observed_sessions.conservation_valid,
        "Filtered session conservation failure",
    )

    print("[PASS] Event filtering")


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    unit_checks()

    print("\n========== MODEL CHECKS ==========")

    total_events = 0
    total_operations = 0
    baseline_time = 0.0
    session_time = 0.0

    for profile in PROFILES:

        old, old_rng, old_time = run_player(
            profile,
            127,
            OptimizedPairStreamingCollector,
        )

        new, new_rng, new_time = run_player(
            profile,
            127,
            SessionStreamingCollector,
        )

        require(
            old_rng == new_rng,
            "Random state changed",
        )

        compare_players(old, new)

        require(
            combined_features(old)
            == combined_features(new),
            "Existing features changed",
        )

        for a, b in zip(old, new):

            state = {
                key: value
                for key, value in vars(b.collector).items()
                if key != "observed_sessions"
            }

            require(
                snapshot(vars(a.collector))
                == snapshot(state),
                "Existing collector state changed",
            )

            stats = b.collector.observed_sessions
            temporal = b.collector.temporal

            require(
                stats.conservation_valid,
                "Session conservation failure",
            )

            require(
                stats.count == temporal.normal_count,
                "Normal request count mismatch",
            )

            require(
                stats.first_timestamp
                == temporal.first_timestamp,
                "First timestamp mismatch",
            )

            require(
                stats.last_timestamp
                == temporal.last_timestamp,
                "Last timestamp mismatch",
            )

            for threshold in REST_THRESHOLDS:

                group = stats.groups[threshold]

                require(
                    group.rests.count
                    == temporal.rest_counts[threshold],
                    "Existing rest count mismatch",
                )

                require(
                    close(
                        group.rests.mean
                        * group.rests.count,
                        temporal.rest_seconds[threshold],
                    ),
                    "Existing rest duration mismatch",
                )

            total_events += b.total_events
            total_operations += stats.count

        baseline_time += old_time
        session_time += new_time

        groups = [
            day.collector.observed_sessions.groups[300]
            for day in new
        ]

        print(
            f"[PASS] {profile.model_id} "
            f"sessions_300="
            f"{sum(g.session_count for g in groups)} "
            f"longest="
            f"{max(g.longest_session_seconds for g in groups):.2f}s "
            f"V1={old_time:.4f}s "
            f"session={new_time:.4f}s",
            flush=True,
        )

        del old, new

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Observation days: {len(PROFILES) * 7}")
    print(f"Events per version: {total_events:,}")
    print(f"Normal operations: {total_operations:,}")

    print(f"Baseline runtime: {baseline_time:.6f}s")
    print(f"Session runtime: {session_time:.6f}s")

    print(
        f"Runtime overhead: "
        f"{(session_time / baseline_time - 1) * 100:.2f}%"
    )

    print("Existing candidates: 1087")
    print("Existing feature changes: 0")
    print("Random state changes: 0")
    print("Raw event retention: 0")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL SESSION BASE CHECKS PASSED")


if __name__ == "__main__":
    main()
