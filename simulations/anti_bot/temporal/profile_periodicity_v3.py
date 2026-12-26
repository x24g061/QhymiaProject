import cProfile
import pstats

from statistics import median
from time import perf_counter

from ..dataset_v3 import (
    PROFILES,
    source_fingerprint,
)

from ..features_a9 import extract_a9_features

from .distribution_v3 import (
    extract_distribution_features,
)

from .autocorrelation_v3 import (
    AutocorrelationStreamingCollector,
)

from .repetition_v3 import (
    RepetitionStreamingCollector,
)

from .periodicity_v3 import (
    extract_periodicity_features,
)

from .check_autocorrelation_v3 import (
    run_player,
)


TARGET_MODELS = (
    "P02",
    "P13",
    "P14",
    "P20",
    "B01",
    "B02",
    "B03",
    "B09",
)

SEED = 939
REPEATS = 2


def require(condition, message):

    if not condition:
        raise AssertionError(message)


def summarize_observations(observations):

    return (
        extract_a9_features(observations),
        extract_distribution_features(observations),
        tuple(
            (
                day.total_events,
                day.total_requests,
                day.total_operations,
                day.rewards,
                day.cooldown_ready_at_end,
                day.events_complete,
            )
            for day in observations
        ),
    )


def benchmark(profile):

    old_times = []
    new_times = []

    events = 0
    operations = 0

    for index in range(REPEATS):

        if index % 2 == 0:

            old, old_rng, old_time = run_player(
                profile,
                SEED,
                AutocorrelationStreamingCollector,
            )

            new, new_rng, new_time = run_player(
                profile,
                SEED,
                RepetitionStreamingCollector,
            )

        else:

            new, new_rng, new_time = run_player(
                profile,
                SEED,
                RepetitionStreamingCollector,
            )

            old, old_rng, old_time = run_player(
                profile,
                SEED,
                AutocorrelationStreamingCollector,
            )

        require(
            old_rng == new_rng,
            "Random state changed",
        )

        require(
            summarize_observations(old)
            == summarize_observations(new),
            "Simulation results changed",
        )

        for old_day, new_day in zip(old, new):

            require(
                old_day.collector.temporal
                == new_day.collector.temporal,
                "Temporal statistics changed",
            )

            require(
                old_day.collector.autocorrelation
                == new_day.collector.autocorrelation,
                "Autocorrelation changed",
            )

            require(
                new_day.collector.repetition
                .conservation_valid,
                "Invalid repetition statistics",
            )

        features, context = (
            extract_periodicity_features(new)
        )

        require(
            len(features) == 670
            and len(context) == 165,
            "Periodicity schema mismatch",
        )

        old_times.append(old_time)
        new_times.append(new_time)

        events = sum(
            day.total_events
            for day in new
        )

        operations = sum(
            day.total_operations
            for day in new
        )

    baseline = median(old_times)
    current = median(new_times)

    print(
        f"[PASS] {profile.model_id} "
        f"events={events:,} "
        f"operations={operations:,} "
        f"baseline={baseline:.6f}s "
        f"current={current:.6f}s "
        f"overhead="
        f"{(current / baseline - 1) * 100:.2f}% "
        f"extra_us_per_operation="
        f"{(current - baseline) * 1e6 / max(1, operations):.3f}",
        flush=True,
    )

    return baseline, current


def run_profile(profiles, collector, name):

    profiler = cProfile.Profile()

    print(
        f"\n========== PROFILE {name} ==========",
        flush=True,
    )

    profiler.enable()

    try:

        for profile in profiles:

            run_player(
                profile,
                SEED,
                collector,
            )

    finally:

        profiler.disable()

    stats = pstats.Stats(profiler)

    print("\n--- TOTAL PROFILE ---")

    stats.strip_dirs()

    stats.sort_stats(
        "cumulative"
    ).print_stats(30)

    print("\n--- INTERNAL TIME ---")

    stats.sort_stats(
        "tottime"
    ).print_stats(30)

    for filename in (
        "repetition_v3.py",
        "autocorrelation_v3.py",
        "streaming_temporal_v3.py",
        "order_v3.py",
        "streaming_v3_safe.py",
    ):

        print(
            f"\n--- MODULE: {filename} ---"
        )

        stats.sort_stats(
            "tottime"
        ).print_stats(filename)

    print("\n--- CALLERS OF PAIR CALCULATIONS ---")

    stats.print_callers(
        "autocorrelation_v3.py"
    )

    print("\n--- REPETITION CALLEES ---")

    stats.print_callees(
        "repetition_v3.py"
    )


def main():

    started = perf_counter()

    fingerprint = source_fingerprint()

    profiles = {
        profile.model_id: profile
        for profile in PROFILES
    }

    targets = [
        profiles[model_id]
        for model_id in TARGET_MODELS
    ]

    print("========== BENCHMARK ==========")

    baseline_total = 0.0
    current_total = 0.0

    for profile in targets:

        baseline, current = benchmark(
            profile
        )

        baseline_total += baseline
        current_total += current

    print("\n========== BENCHMARK SUMMARY ==========")

    print(
        f"Baseline total: "
        f"{baseline_total:.6f}s"
    )

    print(
        f"Current total: "
        f"{current_total:.6f}s"
    )

    print(
        f"Total overhead: "
        f"{(current_total / baseline_total - 1) * 100:.2f}%"
    )

    profile_targets = [
        profiles["P14"],
        profiles["B09"],
    ]

    run_profile(
        profile_targets,
        AutocorrelationStreamingCollector,
        "BASELINE",
    )

    run_profile(
        profile_targets,
        RepetitionStreamingCollector,
        "REPETITION",
    )

    require(
        source_fingerprint() == fingerprint,
        "Source fingerprint changed",
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Benchmark models: {len(targets)}")
    print(f"Repeats: {REPEATS}")
    print("Profile models: P14, B09")
    print("Observation days: 7")
    print("Existing candidates: 1087")
    print("Production changes: 0")

    print(
        f"Elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print(
        "ALL PERIODICITY PROFILE CHECKS PASSED"
    )


if __name__ == "__main__":
    main()
