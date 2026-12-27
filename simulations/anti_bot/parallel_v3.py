from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from random import Random
from multiprocessing import get_context
from time import perf_counter

from .simulator_v3 import simulate_player_v3
from .features_a9 import extract_a9_features


@dataclass(frozen=True, slots=True)
class SimulationTask:
    task_id: int
    profile: object
    seed: int
    days: int = 7
    asset_fault_model: str | None = None


def simulate_task(task):
    started = perf_counter()

    observations = simulate_player_v3(
        task.profile,
        Random(task.seed),
        days=task.days,
        include_independent=True,
        include_fishing=True,
        protect_fishing_start=False,
        asset_fault_model=task.asset_fault_model,
    )

    features = extract_a9_features(observations)

    result = {
        "task_id": task.task_id,
        "model_id": task.profile.model_id,
        "seed": task.seed,
        "behavior": features.behavior,
        "context": features.context,
        "asset": features.asset,
        "operations": sum(
            d.total_operations for d in observations
        ),
        "requests": sum(
            d.total_requests for d in observations
        ),
        "events": sum(
            d.total_events for d in observations
        ),
        "daily": tuple(
            (
                d.total_operations,
                d.total_requests,
                d.total_events,
                d.rewards.exp_earned,
                d.rewards.gold_earned,
                d.rewards.gold_spent,
                d.rewards.items_earned,
                d.cooldown_ready_at_end,
                d.events_complete,
            )
            for d in observations
        ),
    }

    return result, perf_counter() - started


def run_parallel(tasks, workers=1):
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")

    tasks = tuple(tasks)

    ids = [task.task_id for task in tasks]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate task IDs")

    if workers == 1:
        yield from map(simulate_task, tasks)
        return

    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=get_context("spawn"),
    ) as executor:

        yield from executor.map(
            simulate_task,
            tasks,
            chunksize=1,
        )
