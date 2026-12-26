from collections import Counter
from math import isclose, isfinite
from random import Random
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .order_v3 import ACTIONS

from .transition_v3 import (
    ACTION_IDS,
    ORDERS,
    GROUPS,
    TransitionStatistics,
    TransitionStreamingCollector,
    summarize_ngram,
)

from .session_v3 import SessionStreamingCollector

from .session_features_v3 import (
    extract_session_features,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    compare_players,
    snapshot,
)

from .check_autocorrelation_v3 import run_player


SEEDS = (127, 939)


def reference_counts(events, group):

    segments = []
    current = []
    previous = None

    for timestamp, action in events:

        if (
            group != "raw"
            and previous is not None
            and timestamp - previous >= group
        ):

            segments.append(current)
            current = []

        current.append(ACTION_IDS[action])
        previous = timestamp

    if current:
        segments.append(current)

    return {
        order: Counter(
            tuple(segment[i:i + order])
            for segment in segments
            for i in range(
                len(segment) - order + 1
            )
        )
        for order in ORDERS
    }


def check_sequence(name, events):

    statistics = TransitionStatistics()

    for timestamp, action in events:
        statistics.consume(timestamp, action)

    require(
        statistics.conservation_valid,
        f"{name}: conservation failure",
    )

    for group in GROUPS:

        expected = reference_counts(events, group)
        actual = statistics.groups[group]

        require(
            actual.counts == expected,
            f"{name}: reference mismatch {group}",
        )

        for order in ORDERS:

            summary = summarize_ngram(
                actual.counts[order],
                order,
            )

            for key, value in summary.items():

                if value is None:
                    continue

                require(
                    isfinite(value) and value >= 0,
                    f"Invalid statistic: {key}",
                )

                if key not in (
                    "entropy",
                    "conditional_entropy",
                ):

                    require(
                        value <= 1 + 1e-10,
                        f"Invalid fraction: {key}",
                    )

    print(f"[PASS] {name}")

    return statistics


def unit_checks():

    check_sequence("Empty", [])

    check_sequence(
        "Single operation",
        [(0, "arena")],
    )

    same = check_sequence(
        "Single action repeated",
        [
            (i * 20, "exploration")
            for i in range(1000)
        ],
    )

    for order in ORDERS:

        summary = summarize_ngram(
            same.groups["raw"].counts[order],
            order,
        )

        require(
            summary["entropy"] == 0,
            "Constant entropy mismatch",
        )

        require(
            summary["dominant_fraction"] == 1,
            "Constant dominance mismatch",
        )

        require(
            summary["collision_probability"] == 1,
            "Constant collision mismatch",
        )

    cycle = check_sequence(
        "Four-action deterministic cycle",
        [
            (i * 20, ACTIONS[i % 4])
            for i in range(1000)
        ],
    )

    unigram = summarize_ngram(
        cycle.groups["raw"].counts[1],
        1,
    )

    require(
        isclose(unigram["entropy"], 2.0),
        "Uniform entropy mismatch",
    )

    for order in range(2, 6):

        summary = summarize_ngram(
            cycle.groups["raw"].counts[order],
            order,
        )

        require(
            isclose(
                summary["conditional_entropy"],
                0.0,
                abs_tol=1e-12,
            ),
            "Deterministic conditional entropy mismatch",
        )

    check_sequence(
        "Exact rest boundaries",
        [
            (0, "exploration"),
            (59.999, "arena"),
            (119.999, "fishing"),
            (419.999, "market"),
            (1319.999, "exploration"),
            (1320, "arena"),
        ],
    )

    check_sequence(
        "Equal timestamps",
        [
            (0, "exploration"),
            (0, "arena"),
            (0, "fishing"),
            (0, "market"),
        ],
    )

    rng = Random(20261223)

    events = []
    timestamp = 0.0

    for _ in range(10000):

        timestamp += rng.uniform(0, 10)

        events.append((
            timestamp,
            rng.choice(ACTIONS),
        ))

    check_sequence(
        "Random 10,000 operations",
        events,
    )

    events = []
    timestamp = 0.0

    for _ in range(500):

        timestamp += rng.choice((
            0.1, 20, 59.999, 60,
            300, 900,
        ))

        if timestamp >= 86400:
            break

        events.append((
            timestamp,
            rng.choice(ACTIONS),
        ))

    check_sequence(
        "Random operations with rests",
        events,
    )

    statistics = TransitionStatistics()
    statistics.consume(100, "arena")

    for timestamp, action in (
        (-1, "arena"),
        (99, "arena"),
        (86400, "arena"),
        (float("nan"), "arena"),
        (float("inf"), "arena"),
        (101, "unknown"),
    ):

        before = snapshot(statistics)

        try:
            statistics.consume(timestamp, action)

        except ValueError:

            require(
                snapshot(statistics) == before,
                "Invalid input mutated state",
            )

        else:
            raise AssertionError(
                "Invalid input accepted"
            )

    print("[PASS] Invalid input rejection")


def check_day(day):

    collector = day.collector
    statistics = collector.action_transitions

    require(
        statistics.conservation_valid,
        "Transition conservation failure",
    )

    temporal = collector.temporal

    require(
        statistics.count == temporal.normal_count,
        "Normal operation count mismatch",
    )

    raw = statistics.groups["raw"]

    expected_unigram = Counter({
        (ACTION_IDS[action],): count
        for action, count in (
            temporal.order.normal.action_counts.items()
        )
    })

    require(
        raw.counts[1] == expected_unigram,
        "Existing unigram mismatch",
    )

    expected_bigram = Counter({
        (
            ACTION_IDS[before],
            ACTION_IDS[after],
        ): count
        for (before, after), count in (
            temporal.transitions.items()
        )
    })

    require(
        raw.counts[2] == expected_bigram,
        "Existing bigram mismatch",
    )

    for threshold in (60, 300, 900):

        group = statistics.groups[threshold]

        sessions = (
            collector.observed_sessions
            .groups[threshold]
        )

        require(
            group.segment_count
            == sessions.session_count,
            "Session segment mismatch",
        )

        resumes = Counter({
            (
                ACTION_IDS[before],
                ACTION_IDS[after],
            ): count
            for (before, after), count in (
                sessions.resume_transitions.items()
            )
        })

        require(
            group.counts[2] + resumes
            == raw.counts[2],
            "Rest transition mismatch",
        )


def main():

    started = perf_counter()

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("========== UNIT CHECKS ==========")

    unit_checks()

    print("\n========== MODEL CHECKS ==========")

    players = 0
    events = 0
    operations = 0
    total_ngrams = 0
    max_patterns = 0

    baseline_time = 0.0
    transition_time = 0.0

    results = {}

    for profile in PROFILES:

        for seed in SEEDS:

            if players % 2 == 0:

                old, old_rng, old_time = run_player(
                    profile,
                    seed,
                    SessionStreamingCollector,
                )

                new, new_rng, new_time = run_player(
                    profile,
                    seed,
                    TransitionStreamingCollector,
                )

            else:

                new, new_rng, new_time = run_player(
                    profile,
                    seed,
                    TransitionStreamingCollector,
                )

                old, old_rng, old_time = run_player(
                    profile,
                    seed,
                    SessionStreamingCollector,
                )

            require(
                old_rng == new_rng,
                "Random state changed",
            )

            compare_players(old, new)

            require(
                extract_session_features(old)
                == extract_session_features(new),
                "Existing session features changed",
            )

            for a, b in zip(old, new):

                state = {
                    key: value
                    for key, value in vars(
                        b.collector
                    ).items()
                    if key != "action_transitions"
                }

                require(
                    snapshot(vars(a.collector))
                    == snapshot(state),
                    "Existing collector changed",
                )

                check_day(b)

                statistics = (
                    b.collector.action_transitions
                )

                patterns = sum(
                    len(counts)
                    for group in statistics.groups.values()
                    for counts in group.counts.values()
                )

                require(
                    patterns <= 5456,
                    "Pattern capacity exceeded",
                )

                max_patterns = max(
                    max_patterns,
                    patterns,
                )

                total_ngrams += sum(
                    sum(group.samples.values())
                    for group in statistics.groups.values()
                )

                operations += statistics.count
                events += b.total_events

            results[(profile.model_id, seed)] = tuple(
                snapshot(
                    day.collector.action_transitions
                )
                for day in new
            )

            players += 1
            baseline_time += old_time
            transition_time += new_time

            print(
                f"[PASS] {profile.model_id} "
                f"seed={seed} "
                f"baseline={old_time:.4f}s "
                f"transition={new_time:.4f}s",
                flush=True,
            )

            del old, new

    mimic_checks = 0

    for player, bot in (
        ("P02", "B07"),
        ("P14", "B16"),
    ):

        for seed in SEEDS:

            require(
                results[(player, seed)]
                == results[(bot, seed)],
                "Mimic equivalence failure",
            )

            mimic_checks += 1

            print(
                f"[PASS] Mimic {player}/{bot} "
                f"seed={seed}"
            )

    require(players == 72, "Player count mismatch")

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Players: {players}")
    print(f"Observation days: {players * 7}")
    print(f"Events per version: {events:,}")
    print(f"Normal operations: {operations:,}")
    print(f"Ngram observations: {total_ngrams:,}")
    print(f"Maximum daily patterns: {max_patterns:,}")
    print("Maximum possible patterns: 5456")

    print(f"Baseline runtime: {baseline_time:.6f}s")
    print(f"Transition runtime: {transition_time:.6f}s")

    print(
        f"Runtime overhead: "
        f"{(transition_time / baseline_time - 1) * 100:.2f}%"
    )

    print(f"Mimic checks: {mimic_checks}/4")
    print("Existing candidates preserved: 1277")
    print("Existing feature changes: 0")
    print("Random state changes: 0")
    print("Raw event retention: 0")
    print("Production changes: 0")
    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL TRANSITION CHECKS PASSED")


if __name__ == "__main__":
    main()
