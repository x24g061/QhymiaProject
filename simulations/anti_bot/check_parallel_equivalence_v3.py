from dataclasses import replace
from time import perf_counter

from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3
from .parallel_v3 import SimulationTask, run_parallel


PROFILES = (
    tuple(PLAYER_PROFILES_V3)
    + tuple(BOT_PROFILES_V3)
)

SEED = 20261217
DAYS = 7
MODES = (None, "E00", "E08")


def create_tasks(mode):
    return tuple(
        SimulationTask(
            task_id=index,
            profile=profile,
            seed=SEED + index,
            days=DAYS,
            asset_fault_model=mode,
        )
        for index, profile in enumerate(PROFILES)
    )


def run(tasks, workers):
    started = perf_counter()
    results = {}

    for result, elapsed in run_parallel(tasks, workers):
        task_id = result["task_id"]

        assert task_id not in results
        assert len(result["daily"]) == DAYS
        assert all(day[-1] for day in result["daily"])

        results[task_id] = result

        print(
            f'{result["model_id"]}: '
            f'operations={result["operations"]:,} '
            f'events={result["events"]:,} '
            f'time={elapsed:.3f}s',
            flush=True,
        )

    assert len(results) == len(tasks)

    return results, perf_counter() - started


def behavior_view(result):
    return {
        key: value
        for key, value in result.items()
        if key != "asset"
    }


def main():
    print("V3 LONG-TERM PARALLEL EQUIVALENCE")
    print(f"Models: {len(PROFILES)}")
    print(f"Days: {DAYS}")
    print(f"Modes: {MODES}")

    started = perf_counter()
    references = {}
    measurements = {}

    for mode in MODES:
        name = mode or "BEHAVIOR"
        tasks = create_tasks(mode)

        print(f"\n=== {name}: SERIAL ===")

        serial, serial_time = run(tasks, 1)

        print(f"\n=== {name}: PARALLEL ===")

        parallel, parallel_time = run(tasks, 4)

        assert serial.keys() == parallel.keys()

        for task_id in serial:
            assert serial[task_id] == parallel[task_id], (
                f"Parallel mismatch: {name}, {task_id}"
            )

        references[name] = serial

        measurements[name] = (
            serial_time,
            parallel_time,
        )

        print(f"Serial: {serial_time:.3f}s")
        print(f"Parallel: {parallel_time:.3f}s")
        print(f"Speedup: {serial_time / parallel_time:.3f}x")
        print("Parallel equivalence: PASS")

    print("\n=== CROSS-MODE VALIDATION ===")

    behavior = references["BEHAVIOR"]
    normal = references["E00"]
    anomaly = references["E08"]

    violations = 0

    for task_id in behavior:

        assert (
            behavior_view(behavior[task_id])
            == behavior_view(normal[task_id])
            == behavior_view(anomaly[task_id])
        ), f"Behavior mismatch: {task_id}"

        no_audit = behavior[task_id]["asset"]
        normal_audit = normal[task_id]["asset"]
        anomaly_audit = anomaly[task_id]["asset"]

        assert no_audit["asset_audit_coverage"] == 0

        assert normal_audit["asset_audit_coverage"] == 1
        assert anomaly_audit["asset_audit_coverage"] == 1

        assert (
            normal_audit["asset_integrity_violations"] == 0
        )

        count = anomaly_audit[
            "asset_integrity_violations"
        ]

        assert count >= 0

        violations += count

    assert violations > 0

    print("Cross-mode behavior: IDENTICAL")
    print("Cross-mode context: IDENTICAL")
    print("Cross-mode gameplay rewards: IDENTICAL")
    print("Cross-mode cooldown state: IDENTICAL")
    print("E00 false positives: 0")
    print(f"E08 observed violations: {violations:,}")
    print("Asset audit independence: PASS")

    print("\n=== FINAL SUMMARY ===")

    for name, (serial, parallel) in measurements.items():
        print(
            f"{name}: "
            f"serial={serial:.3f}s "
            f"parallel={parallel:.3f}s "
            f"speedup={serial / parallel:.3f}x"
        )

    for key in ("operations", "requests", "events"):
        total = sum(
            result[key]
            for result in behavior.values()
        )

        print(f"Unique workload {key}: {total:,}")
        print(f"All six runs {key}: {total * 6:,}")

    print(f"Elapsed: {perf_counter() - started:.3f}s")
    print("ALL EQUIVALENCE CHECKS PASSED")


if __name__ == "__main__":
    main()
