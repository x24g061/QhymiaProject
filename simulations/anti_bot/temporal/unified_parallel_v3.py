from concurrent.futures import ProcessPoolExecutor
from itertools import islice
from multiprocessing import get_context
from random import Random
from time import perf_counter
from unittest.mock import patch

from .. import simulator_v3

from .transition_v3 import TransitionStreamingCollector
from .unified_features_v3 import extract_unified_features
from .feature_catalog_v3 import validate_catalog


def simulate_unified_task(task):
    started = perf_counter()

    if type(task.days) is not int or task.days < 1:
        raise ValueError("Invalid observation days")

    with patch.object(
        simulator_v3,
        "SafeStreamingCollector",
        TransitionStreamingCollector,
    ):
        observations = simulator_v3.simulate_player_v3(
            task.profile,
            Random(task.seed),
            days=task.days,
            include_independent=True,
            include_fishing=True,
            protect_fishing_start=False,
            asset_fault_model=task.asset_fault_model,
        )

    features = extract_unified_features(observations)
    catalog = validate_catalog(features)

    result = {
        "metadata": {
            "task_id": task.task_id,
            "model_id": task.profile.model_id,
            "seed": task.seed,
            "days": task.days,
            "asset_fault_model": task.asset_fault_model,
        },
        "features": features,
        "catalog_fingerprint": catalog.fingerprint,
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


def run_unified_parallel(tasks, workers=1):
    if type(workers) is not int or workers < 1:
        raise ValueError("Invalid worker count")

    tasks = tuple(tasks)
    ids = [task.task_id for task in tasks]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate task IDs")

    if workers == 1:
        yield from map(simulate_unified_task, tasks)
        return

    # Limit pending results and preserve deterministic order.
    iterator = iter(tasks)

    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=get_context("spawn"),
    ) as executor:

        while batch := tuple(islice(iterator, workers * 2)):
            yield from executor.map(
                simulate_unified_task,
                batch,
                chunksize=1,
            )
