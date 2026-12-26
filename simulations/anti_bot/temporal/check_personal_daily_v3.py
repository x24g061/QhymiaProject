from dataclasses import replace
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from .transition_v3 import (
    TransitionStreamingCollector,
)

from .personal_daily_v3 import (
    extract_daily_history,
    extract_daily_behavior,
)

from .check_autocorrelation_v3 import run_player

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    snapshot,
)

from .check_transition_features_v3 import (
    existing_features,
)

from .transition_features_v3 import (
    extract_transition_features,
)


def main():

    started = perf_counter()

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    players = 0
    days = 0
    events = 0
    operations = 0

    feature_count = None
    context_count = None

    missing = 0
    available = 0

    extraction_time = 0.0

    results = {}

    print("========== PERSONAL DAILY CHECK ==========")

    for profile in PROFILES:

        observations, state, elapsed = run_player(
            profile,
            939,
            TransitionStreamingCollector,
        )

        before = [
            snapshot(vars(day.collector))
            for day in observations
        ]

        old = existing_features(observations)

        transition, context = (
            extract_transition_features(observations)
        )

        old = {
            **old,
            **transition,
            **context,
        }

        require(
            len(old) == 1504,
            "Existing feature count mismatch",
        )

        t0 = perf_counter()

        history = extract_daily_history(observations)

        extraction_time += perf_counter() - t0

        require(
            len(history) == 7,
            "Daily history length mismatch",
        )

        require(
            history == extract_daily_history(observations),
            "Non-deterministic extraction",
        )

        for observation, daily in zip(
            observations,
            history,
        ):

            require(
                daily.day == observation.day,
                "Day identity mismatch",
            )

            require(
                daily == extract_daily_behavior(observation),
                "Daily extraction mismatch",
            )

            count = observation.collector.temporal.normal_count

            require(
                daily.behavior["personal_daily_operations"]
                == count,
                "Operation count mismatch",
            )

            require(
                daily.context["personal_daily_operations"]
                == count,
                "Context operation count mismatch",
            )

            require(
                daily.context["personal_daily_sufficient"]
                == int(count >= 30),
                "Sample eligibility mismatch",
            )

            require(
                not any(
                    name.startswith("asset_")
                    for name in daily.behavior
                ),
                "Asset feature leakage",
            )

            require(
                daily.behavior[
                    "transition_raw_n2_daily_entropy_stddev"
                ] is None,
                "Multi-day statistic leakage",
            )

            if feature_count is None:
                feature_count = len(daily.behavior)
                context_count = len(daily.context)

            require(
                len(daily.behavior) == feature_count,
                "Feature schema mismatch",
            )

            require(
                len(daily.context) == context_count,
                "Context schema mismatch",
            )

            for value in daily.behavior.values():

                if value is None:
                    missing += 1
                else:
                    available += 1

            operations += count
            days += 1

        require(
            before == [
                snapshot(vars(day.collector))
                for day in observations
            ],
            "Observation mutation",
        )

        transition, context = (
            extract_transition_features(observations)
        )

        require(
            old == {
                **existing_features(observations),
                **transition,
                **context,
            },
            "Existing features changed",
        )

        # 未来の観測を追加しても過去の日次値は変化しない。
        require(
            history[:3]
            == extract_daily_history(observations[:3]),
            "Future information leakage",
        )

        # 不完全な観測を受け入れない。
        try:
            extract_daily_behavior(
                replace(
                    observations[0],
                    events_complete=False,
                )
            )

        except ValueError:
            pass

        else:
            raise AssertionError(
                "Incomplete observation accepted"
            )

        results[profile.model_id] = history

        events += sum(
            day.total_events for day in observations
        )

        players += 1

        print(
            f"[PASS] {profile.model_id} "
            f"days={len(history)} "
            f"features={feature_count} "
            f"context={context_count} "
            f"runtime={elapsed:.4f}s",
            flush=True,
        )

        del observations, before

    for player, bot in (
        ("P02", "B07"),
        ("P14", "B16"),
    ):

        require(
            results[player] == results[bot],
            "Mimic equivalence failure",
        )

        print(f"[PASS] Mimic {player}/{bot}")

    require(players == 36, "Player count mismatch")
    require(days == 252, "Day count mismatch")

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Players: {players}")
    print(f"Observation days: {days}")
    print(f"Events: {events:,}")
    print(f"Normal operations: {operations:,}")

    print(f"Daily behavior features: {feature_count}")
    print(f"Daily context features: {context_count}")

    print(f"Available values: {available:,}")
    print(f"Missing values: {missing:,}")

    print(
        f"Availability: "
        f"{available / (available + missing) * 100:.2f}%"
    )

    print(f"Extraction runtime: {extraction_time:.6f}s")
    print("Mimic checks: 2/2")
    print("Existing feature changes: 0")
    print("Observation mutations: 0")
    print("Future information leakage checks: PASS")
    print("Production changes: 0")

    print(f"Elapsed: {perf_counter() - started:.3f}s")

    print("ALL PERSONAL DAILY CHECKS PASSED")


if __name__ == "__main__":
    main()
