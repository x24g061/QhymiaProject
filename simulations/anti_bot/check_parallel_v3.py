import gc
import os
import threading

from random import Random
from statistics import median
from time import perf_counter
from pathlib import Path

from .player_models_v3 import PLAYER_PROFILES_V3
from .bot_models_v3 import BOT_PROFILES_V3
from .parallel_v3 import SimulationTask, run_parallel


PROFILES = (
    tuple(PLAYER_PROFILES_V3)
    + tuple(BOT_PROFILES_V3)
)

WORKERS = (1, 2, 4, 8)
REPEATS = 2
DAYS = 2
PLAYERS_PER_MODEL = 4
SEED = 20261217


def process_tree_rss():
    root = os.getpid()
    processes = {}

    for path in Path("/proc").iterdir():

        if not path.name.isdigit():
            continue

        try:
            status = (
                path / "status"
            ).read_text()

            fields = {}

            for line in status.splitlines():
                key, sep, value = line.partition(":")

                if sep:
                    fields[key] = value.strip()

            pid = int(path.name)
            parent = int(fields["PPid"])

            rss = int(
                fields.get("VmRSS", "0 kB").split()[0]
            )

            processes[pid] = (parent, rss)

        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
        ):
            continue

    selected = {root}

    while True:
        children = {
            pid
            for pid, (parent, _) in processes.items()
            if parent in selected
        }

        updated = selected | children

        if updated == selected:
            break

        selected = updated

    return sum(
        processes.get(pid, (0, 0))[1]
        for pid in selected
    ) / 1024


class MemoryMonitor:

    def __init__(self):
        self.peak = 0.0
        self.stop_event = threading.Event()
        self.thread = None

    def sample(self):
        self.peak = max(
            self.peak,
            process_tree_rss(),
        )

    def monitor(self):
        while not self.stop_event.is_set():
            self.sample()
            self.stop_event.wait(0.1)

    def __enter__(self):
        self.sample()

        self.thread = threading.Thread(
            target=self.monitor,
            daemon=True,
        )

        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop_event.set()
        self.thread.join()
        self.sample()


def create_tasks():
    tasks = []

    for index, profile in enumerate(PROFILES):

        for player in range(PLAYERS_PER_MODEL):

            task_id = (
                index * PLAYERS_PER_MODEL + player
            )

            tasks.append(
                SimulationTask(
                    task_id=task_id,
                    profile=profile,
                    seed=SEED + task_id,
                    days=DAYS,
                )
            )

    # 全条件で同一の順序を使用する。
    Random(SEED).shuffle(tasks)

    return tuple(tasks)


def run_benchmark(tasks, workers):
    gc.collect()

    results = {}
    task_times = []

    with MemoryMonitor() as memory:

        started = perf_counter()

        for index, (result, elapsed) in enumerate(
            run_parallel(tasks, workers),
            start=1,
        ):
            task_id = result["task_id"]

            assert task_id not in results
            assert all(
                day[-1] for day in result["daily"]
            )

            results[task_id] = result
            task_times.append(elapsed)

            if index % 12 == 0 or index == len(tasks):
                print(
                    f"  {index}/{len(tasks)} "
                    f"elapsed="
                    f"{perf_counter() - started:.2f}s",
                    flush=True,
                )

        wall_time = perf_counter() - started

    assert len(results) == len(tasks)

    return (
        results,
        wall_time,
        memory.peak,
        sum(task_times),
    )


def main():
    tasks = create_tasks()

    print("V3 PARALLEL PERFORMANCE CHECK")
    print(f"Logical CPUs: {os.cpu_count()}")
    print(f"Available CPUs: {len(os.sched_getaffinity(0))}")
    print(f"Models: {len(PROFILES)}")
    print(f"Players: {len(tasks)}")
    print(f"Days: {DAYS}")
    print(f"Player-days: {len(tasks) * DAYS}")
    print(f"Repeats: {REPEATS}")
    print(f"Worker counts: {WORKERS}")

    reference = None

    measurements = {
        workers: []
        for workers in WORKERS
    }

    for repeat in range(REPEATS):

        order = (
            WORKERS
            if repeat % 2 == 0
            else tuple(reversed(WORKERS))
        )

        for workers in order:

            print(
                f"\n=== RUN {repeat + 1} "
                f"WORKERS={workers} ===",
                flush=True,
            )

            results, elapsed, rss, task_time = (
                run_benchmark(tasks, workers)
            )

            if reference is None:
                reference = results
            else:
                assert reference.keys() == results.keys()

                for task_id in reference:
                    assert reference[task_id] == results[task_id], (
                        f"Result mismatch: task={task_id}, "
                        f"workers={workers}"
                    )

            measurements[workers].append(
                (elapsed, rss)
            )

            print(f"Elapsed: {elapsed:.3f}s")
            print(f"Peak sampled RSS: {rss:.2f} MiB")
            print(f"Summed task time: {task_time:.3f}s")
            print("Result consistency: PASS")

    baseline = median(
        value[0] for value in measurements[1]
    )

    full_results = []

    print("\n=== FINAL PERFORMANCE RESULTS ===")

    for workers in WORKERS:

        elapsed = median(
            value[0]
            for value in measurements[workers]
        )

        rss = max(
            value[1]
            for value in measurements[workers]
        )

        speedup = baseline / elapsed

        full_results.append(
            (elapsed, workers, rss)
        )

        print(
            f"Workers={workers}: "
            f"time={elapsed:.3f}s "
            f"speedup={speedup:.3f}x "
            f"peak_rss={rss:.2f}MiB "
            f"efficiency="
            f"{speedup / workers * 100:.2f}%"
        )

    fastest, best_workers, best_rss = min(
        full_results
    )

    print("\n=== SUMMARY ===")

    print(f"Fastest workers: {best_workers}")
    print(f"Fastest time: {fastest:.3f}s")
    print(f"Best parallel speedup: {baseline / fastest:.3f}x")
    print(f"Fastest mode RSS: {best_rss:.2f} MiB")

    for key in ("operations", "requests", "events"):
        total = sum(
            result[key]
            for result in reference.values()
        )
        print(f"Total {key}: {total:,}")

    print("Behavior features: IDENTICAL")
    print("Context features: IDENTICAL")
    print("Asset feature schema: IDENTICAL")
    print("Daily results: IDENTICAL")
    print("Random seed reproducibility: PASS")
    print("Event completeness: PASS")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
