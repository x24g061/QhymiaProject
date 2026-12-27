from dataclasses import replace
from pathlib import Path
from time import perf_counter

from ..dataset_v3 import PROFILES, source_fingerprint
from ..parallel_v3 import SimulationTask

from .feature_catalog_v3 import (
    get_feature_catalog,
    split_feature_roles,
    model_inputs,
    validate_catalog,
)

from .unified_parallel_v3 import run_unified_parallel


EXPECTED_FINGERPRINT = (
    "076ce4c85f203da2d435f2d1076cc86e"
    "8029e387732eb755d44673165afc8e9e"
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)

    print(f"[PASS] {message}")


def rejected(function, message):
    try:
        function()
    except ValueError:
        print(f"[PASS] {message}")
    else:
        raise AssertionError(message)


def main():
    started = perf_counter()

    print("========== FEATURE CATALOG V3 ==========")

    catalog = get_feature_catalog()

    roles = (
        "candidate",
        "style",
        "diagnostic",
        "context",
        "asset",
    )

    for role in roles:
        print(f"{role}: {len(getattr(catalog, role))}")

    fields = [
        key
        for role in roles
        for key in getattr(catalog, role)
    ]

    require(
        len(fields) == len(set(fields)) == 1850,
        "All fields classified without duplication",
    )

    print("Catalog fingerprint:", catalog.fingerprint)

    profiles = {p.model_id: p for p in PROFILES}

    tasks = [
        SimulationTask(
            task_id=i,
            profile=profiles[name],
            seed=20261226,
            days=14,
        )
        for i, name in enumerate(
            ("P02", "B07", "P14", "B16"), 1
        )
    ]

    print("\n========== SERIAL CHECK ==========")

    start = perf_counter()
    serial = [
        result
        for result, _ in run_unified_parallel(tasks, workers=1)
    ]
    serial_time = perf_counter() - start

    for row in serial:
        features = row["features"]
        parts = split_feature_roles(features)

        require(
            {
                key: value
                for part in parts.values()
                for key, value in part.items()
            } == features.flatten(),
            f'{row["metadata"]["model_id"]}: no information loss',
        )

        require(
            set(model_inputs(features)) == set(catalog.candidate),
            "Only approved candidate fields exported",
        )

    features = serial[0]["features"]

    print("\n========== LEAKAGE CONTRACT ==========")

    for forbidden in (
        "model_id",
        "task_id",
        "seed",
        "label",
        "is_bot",
        "profile",
        "automation_fraction",
        "planned_active_seconds",
        "asset_fault_evaluation",
        "unknown_feature",
    ):
        modified = dict(features.behavior)
        modified.pop(next(iter(modified)))
        modified[forbidden] = 1

        rejected(
            lambda: model_inputs(
                replace(features, behavior=modified)
            ),
            f"Rejected field: {forbidden}",
        )

    behavior = dict(features.behavior)
    context = dict(features.context)

    b = next(iter(behavior))
    c = next(iter(context))

    behavior.pop(b)
    context.pop(c)

    behavior[c] = 1
    context[b] = 1

    rejected(
        lambda: validate_catalog(
            replace(
                features,
                behavior=behavior,
                context=context,
            )
        ),
        "Rejected role substitution",
    )

    behavior = dict(features.behavior)
    key1, key2 = catalog.candidate[:2]

    behavior[key1] = None
    behavior[key2] = -0.5

    projected = model_inputs(
        replace(features, behavior=behavior)
    )

    require(
        projected[key1] is None
        and projected[key2] == -0.5,
        "Missing and signed values preserved",
    )

    require(
        serial[0]["features"] == serial[1]["features"],
        "Exact mimic P02/B07",
    )

    require(
        serial[2]["features"] == serial[3]["features"],
        "Exact mimic P14/B16",
    )

    print("\n========== PARALLEL CHECK ==========")

    start = perf_counter()
    parallel = [
        result
        for result, _ in run_unified_parallel(tasks, workers=2)
    ]
    parallel_time = perf_counter() - start

    require(
        serial == parallel,
        "Serial and parallel results exactly identical",
    )

    rejected(
        lambda: list(run_unified_parallel(tasks, workers=0)),
        "Invalid worker count rejected",
    )

    rejected(
        lambda: list(run_unified_parallel([tasks[0]] * 2)),
        "Duplicate tasks rejected",
    )

    require(
        source_fingerprint() == EXPECTED_FINGERPRINT,
        "Original source fingerprint unchanged",
    )

    print("\n========== SUMMARY ==========")
    print("Models:", len(tasks))
    print("Observation days:", sum(t.days for t in tasks))
    print("Events:", sum(row["events"] for row in serial))
    print("Total features:", len(fields))
    print("Model input features:", len(catalog.candidate))
    print(f"Serial time: {serial_time:.3f}s")
    print(f"Parallel time: {parallel_time:.3f}s")
    print(f"Speedup: {serial_time / parallel_time:.2f}x")
    print(f"Elapsed: {perf_counter() - started:.3f}s")
    print("ALL CATALOG AND PARALLEL CHECKS PASSED")


if __name__ == "__main__":
    main()
