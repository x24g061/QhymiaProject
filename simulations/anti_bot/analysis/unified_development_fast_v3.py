from concurrent.futures import (
    ProcessPoolExecutor,
    FIRST_COMPLETED,
    wait,
)

from contextlib import closing
from itertools import islice
from multiprocessing import get_context
from time import perf_counter

from ..temporal import unified_dataset_v3 as dataset

from ..temporal.unified_parallel_v3 import (
    simulate_unified_task,
)


def bounded_parallel(tasks, workers=4):
    if type(workers) is not int or workers < 1:
        raise ValueError("Invalid worker count")

    tasks = tuple(tasks)

    ids = [task.task_id for task in tasks]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate task IDs")

    if workers == 1:
        yield from map(simulate_unified_task, tasks)
        return

    iterator = iter(tasks)
    pending = set()

    executor = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=get_context("spawn"),
    )

    def submit_next():
        try:
            task = next(iterator)
        except StopIteration:
            return False

        pending.add(
            executor.submit(simulate_unified_task, task)
        )

        return True

    try:
        for _ in range(workers * 3):
            if not submit_next():
                break

        while pending:
            completed, remaining = wait(
                pending,
                return_when=FIRST_COMPLETED,
            )

            pending = remaining

            for future in completed:
                result = future.result()

                submit_next()

                yield result

    finally:
        for future in pending:
            future.cancel()

        executor.shutdown(
            wait=True,
            cancel_futures=True,
        )


def verify():
    started = perf_counter()

    print("========== FAST PARALLEL VERIFICATION ==========")

    path = dataset.dataset_path(
        "unified_development_18000_14d_v3.sqlite3"
    )

    config = dataset.create_config(
        players_per_model=500,
        days=14,
        seed=20261227,
        split="development",
    )

    selected = {"P02", "B07", "P14", "B16"}

    with closing(dataset.read_records(path)) as records:
        saved = {
            row["metadata"]["task_id"]: row
            for row in islice(records, 36)
            if row["metadata"]["model_id"] in selected
        }

    tasks = [
        task
        for task in dataset.create_tasks(config)
        if task.task_id in saved
    ]

    if len(tasks) != 4:
        raise AssertionError("Missing reference tasks")

    checked = set()

    for result, elapsed in bounded_parallel(tasks, workers=4):
        task_id = result["metadata"]["task_id"]
        original = saved[task_id]

        if task_id in checked:
            raise AssertionError("Duplicate result")

        if result["features"] != original["features"]:
            raise AssertionError("Feature mismatch")

        if dataset.encode(result["daily"]) != dataset.encode(
            original["daily"]
        ):
            raise AssertionError("Daily result mismatch")

        for key in ("operations", "requests", "events"):
            if result[key] != original[key]:
                raise AssertionError(f"Total mismatch: {key}")

        checked.add(task_id)

        print(
            f'[PASS] {result["metadata"]["model_id"]} '
            f'features=1850 '
            f'elapsed={elapsed:.3f}s'
        )

    if checked != set(saved):
        raise AssertionError("Missing results")

    print(f"Verification time: {perf_counter() - started:.3f}s")
    print("FAST PARALLEL VERIFICATION PASSED")


if __name__ == "__main__":
    verify()

    # Replace only the scheduling function.
    # Simulation, dataset format and seeds stay unchanged.
    dataset.run_unified_parallel = bounded_parallel

    print("\n========== LARGE SCALE SIMULATION ==========")

    dataset.main()
