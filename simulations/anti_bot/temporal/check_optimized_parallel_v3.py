from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from statistics import median
from time import perf_counter
from hashlib import sha256
import pickle

from ..dataset_v3 import PROFILES, source_fingerprint

from .repetition_v3 import (
    RepetitionStreamingCollector,
)

from .optimized_pairs_v3 import (
    OptimizedPairStreamingCollector,
)

from .check_optimized_pairs_v3 import (
    EXPECTED_FINGERPRINT,
    require,
    compare_players,
    combined_features,
)

from .check_autocorrelation_v3 import run_player


WORKERS = (1, 2, 4, 8)
SEEDS = (127, 939)
REPEATS = 2


def check_b04():

    profile = next(
        p for p in PROFILES
        if p.model_id == "B04"
    )

    collectors = (
        RepetitionStreamingCollector,
        OptimizedPairStreamingCollector,
    )

    print("========== B04 RETEST ==========")

    for seed in SEEDS:

        timings = {0: [], 1: []}

        for repeat in range(5):

            order = (
                (0, 1)
                if repeat % 2 == 0
                else (1, 0)
            )

            results = {}

            for index in order:

                observations, state, elapsed = (
                    run_player(
                        profile,
                        seed,
                        collectors[index],
                    )
                )

                results[index] = (
                    observations,
                    state,
                )

                timings[index].append(elapsed)

            old, old_state = results[0]
            new, new_state = results[1]

            require(
                old_state == new_state,
                "B04 random state mismatch",
            )

            compare_players(old, new)

            print(
                f"[PASS] B04 seed={seed} "
                f"repeat={repeat + 1} "
                f"V0={timings[0][-1]:.6f}s "
                f"V1={timings[1][-1]:.6f}s",
                flush=True,
            )

        v0 = median(timings[0])
        v1 = median(timings[1])

        print(
            f"B04 seed={seed} "
            f"median_V0={v0:.6f}s "
            f"median_V1={v1:.6f}s "
            f"speedup={v0 / v1:.3f}x"
        )


def simulate_task(task):

    task_id, profile, seed = task

    observations, state, elapsed = run_player(
        profile,
        seed,
        OptimizedPairStreamingCollector,
    )

    features = combined_features(observations)

    require(
        len(features) == 1087,
        "Feature count mismatch",
    )

    daily = tuple(
        (
            day.total_events,
            day.total_requests,
            day.total_operations,
            day.rewards,
            day.cooldown_ready_at_end,
            day.events_complete,
        )
        for day in observations
    )

    require(
        all(day.events_complete for day in observations),
        "Incomplete observation",
    )

    require(
        all(
            day.collector.temporal.conservation_valid
            and day.collector.autocorrelation.conservation_valid
            and day.collector.repetition.conservation_valid
            for day in observations
        ),
        "Observation conservation failure",
    )

    rng_digest = sha256(
        pickle.dumps(state, protocol=5)
    ).hexdigest()

    return {
        "task_id": task_id,
        "model_id": profile.model_id,
        "seed": seed,
        "features": features,
        "daily": daily,
        "rng_digest": rng_digest,
    }


def execute(tasks, workers):

    started = perf_counter()

    if workers == 1:

        results = [
            simulate_task(task)
            for task in tasks
        ]

    else:

        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=get_context("spawn"),
        ) as executor:

            results = list(
                executor.map(
                    simulate_task,
                    tasks,
                    chunksize=1,
                )
            )

    elapsed = perf_counter() - started

    require(
        len(results) == len(tasks),
        "Result count mismatch",
    )

    require(
        [row["task_id"] for row in results]
        == [task[0] for task in tasks],
        "Task order mismatch",
    )

    return results, elapsed


def check_parallel():

    print("\n========== PARALLEL CHECK ==========")

    tasks = [
        (index, profile, seed)
        for index, (profile, seed) in enumerate(
            (profile, seed)
            for profile in PROFILES
            for seed in SEEDS
        )
    ]

    require(len(tasks) == 72, "Task count mismatch")

    reference = None

    timings = {
        workers: []
        for workers in WORKERS
    }

    for order in (
        WORKERS,
        tuple(reversed(WORKERS)),
    ):

        for workers in order:

            results, elapsed = execute(
                tasks,
                workers,
            )

            if reference is None:
                reference = results

            else:

                require(
                    results == reference,
                    f"Parallel mismatch: workers={workers}",
                )

            timings[workers].append(elapsed)

            print(
                f"[PASS] workers={workers} "
                f"repeat={len(timings[workers])} "
                f"players={len(results)} "
                f"elapsed={elapsed:.6f}s",
                flush=True,
            )

            del results

    medians = {
        workers: median(values)
        for workers, values in timings.items()
    }

    baseline = medians[1]

    print("\n========== PERFORMANCE SUMMARY ==========")

    for workers in WORKERS:

        elapsed = medians[workers]

        print(
            f"workers={workers} "
            f"median={elapsed:.6f}s "
            f"speedup={baseline / elapsed:.3f}x "
            f"players_per_second={len(tasks) / elapsed:.3f} "
            f"reduction="
            f"{(1 - elapsed / baseline) * 100:.2f}%"
        )

    best = min(medians, key=medians.get)

    events = sum(
        day[0]
        for row in reference
        for day in row["daily"]
    )

    requests = sum(
        day[1]
        for row in reference
        for day in row["daily"]
    )

    operations = sum(
        day[2]
        for row in reference
        for day in row["daily"]
    )

    print("\n========== FINAL SUMMARY ==========")

    print(f"Models: {len(PROFILES)}")
    print(f"Players per run: {len(tasks)}")
    print(f"Days per run: {len(tasks) * 7}")
    print(f"Events per run: {events:,}")
    print(f"Requests per run: {requests:,}")
    print(f"Operations per run: {operations:,}")

    print(
        f"Total parallel benchmark events: "
        f"{events * len(WORKERS) * REPEATS:,}"
    )

    print(f"Best workers: {best}")
    print(f"Best runtime: {medians[best]:.6f}s")

    print(
        f"Best speedup: "
        f"{baseline / medians[best]:.3f}x"
    )

    print(
        f"Projected 18000 players: "
        f"{medians[best] / len(tasks) * 18000 / 3600:.3f} hours"
    )

    print("Combined candidates: 1087")
    print("Parallel result changes: 0")
    print("Production changes: 0")


def main():

    started = perf_counter()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Unexpected source fingerprint",
    )

    check_b04()
    check_parallel()

    require(
        source_fingerprint()
        == EXPECTED_FINGERPRINT,
        "Source fingerprint changed",
    )

    print(
        f"Total elapsed: "
        f"{perf_counter() - started:.3f}s"
    )

    print("ALL OPTIMIZED PARALLEL CHECKS PASSED")


if __name__ == "__main__":
    main()
