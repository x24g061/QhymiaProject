import json
import sqlite3

from collections import Counter
from contextlib import closing
from time import perf_counter

import numpy as np

from apps.anti_bot.live_volume import (
    VOLUME_KEYS,
    volume_vector,
)

from ..temporal import unified_dataset_v3 as dataset
from ..temporal.feature_catalog_v3 import get_feature_catalog

from .unified_final_evaluation_v3 import (
    make_splits,
    fit_model,
    score_model,
    format_result,
    require,
)

from .unified_comparison_v3 import metrics


BATTLE_PREFIXES = (
    "distribution_exploration_",
    "distribution_arena_",
    "periodicity_exploration_",
    "periodicity_arena_",
)


def check_contract():
    values = volume_vector([0] * 14, 0, 0)

    require(len(values) == 10, "Volume schema mismatch")
    require(all(v == 0 for v in values), "Empty case mismatch")

    values = volume_vector([100] * 14, 56, 4)

    require(values[0] == 100, "Request mean mismatch")
    require(values[1] == 0, "Request stddev mismatch")
    require(values[6] == 1, "Active days mismatch")
    require(values[9] == 4, "Peak hours mismatch")

    for args in (
        ([10] * 13, 30, 4),
        ([-1] * 14, 0, 0),
        ([0] * 14, 1, 1),
        ([1] * 14, 14, 24),
    ):
        try:
            volume_vector(*args)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid observation accepted")

    print("[PASS] Live volume feature contract")


def main():
    started = perf_counter()

    check_contract()

    print("\n========== SOURCE DATASET ==========")

    path = dataset.dataset_path(
        "unified_development_18000_14d_v3.sqlite3"
    )

    require(path.is_file(), "Dataset missing")

    config = dataset.create_config(
        500, 14, 20261227, "development"
    )

    uri = path.resolve().as_uri() + "?mode=ro"

    with closing(sqlite3.connect(uri, uri=True)) as connection:

        require(
            connection.execute(
                "PRAGMA application_id"
            ).fetchone()[0] == dataset.APPLICATION_ID,
            "Invalid database type",
        )

        saved = json.loads(connection.execute(
            "SELECT value FROM metadata WHERE key='config'"
        ).fetchone()[0])

        require(saved == config, "Dataset config mismatch")

    catalog = get_feature_catalog()

    battle_keys = tuple(
        name for name in catalog.candidate
        if name.startswith(BATTLE_PREFIXES)
    )

    require(
        len(battle_keys) == 308,
        f"Unexpected battle schema: {len(battle_keys)}",
    )

    print("Volume keys:", len(VOLUME_KEYS))
    print("Battle timing keys:", len(battle_keys))
    print("Combined keys:", len(VOLUME_KEYS) + len(battle_keys))

    matrices = {
        "LIVE-A": [],
        "LIVE-B": [],
    }

    labels = []
    models = []
    seeds = set()

    tasks = tuple(dataset.create_tasks(config))

    print("\n========== FEATURE PROJECTION ==========")

    for i, record in enumerate(dataset.read_records(path)):

        metadata = record["metadata"]
        daily = record["daily"]
        behavior = record["features"].behavior

        task = tasks[i]

        require(
            metadata["task_id"] == task.task_id
            and metadata["model_id"] == task.profile.model_id
            and metadata["seed"] == task.seed,
            "Task identity mismatch",
        )

        require(
            metadata["seed"] not in seeds,
            "Duplicate seed",
        )

        seeds.add(metadata["seed"])

        require(
            len(daily) == 14
            and all(day[-1] for day in daily),
            "Incomplete observation",
        )

        counts = [day[1] for day in daily]

        require(
            sum(counts) == record["requests"],
            "Request conservation failure",
        )

        occupied = round(
            behavior["occupied_hour_fraction"] * 336
        )

        require(
            abs(
                occupied / 336
                - behavior["occupied_hour_fraction"]
            ) < 1e-9,
            "Occupied hour reconstruction failure",
        )

        peak = int(behavior["peak_daily_occupied_hours"])

        volume = volume_vector(counts, occupied, peak)

        battle = tuple(
            behavior[name] for name in battle_keys
        )

        matrices["LIVE-A"].append(volume)
        matrices["LIVE-B"].append(volume + battle)

        labels.append(metadata["is_bot"])
        models.append(metadata["model_id"])

        if (i + 1) % 3000 == 0:
            print(f"Loaded: {i+1:,}/18,000")

    labels = np.asarray(labels, dtype=int)
    models = np.asarray(models)

    require(len(labels) == 18000, "Incomplete dataset")
    require(len(seeds) == 18000, "Seed count mismatch")

    require(
        Counter(labels) == {0: 10000, 1: 8000},
        "Label balance mismatch",
    )

    for name, rows in matrices.items():

        X = np.asarray(rows, dtype=np.float64)

        require(not np.isinf(X).any(), "Infinite features")

        matrices[name] = X

        print(
            f"{name}: shape={X.shape} "
            f"availability={np.isfinite(X).mean():.2%}"
        )

    train, calibration, evaluation = make_splits(
        labels, models
    )

    print("\n========== LIVE MODEL CALIBRATION ==========")

    fitted = {}

    for name, X in matrices.items():
        for kind in ("LR", "ET"):

            model, threshold, scores = fit_model(
                X, labels, train, calibration, kind
            )

            result = metrics(
                labels[calibration],
                scores >= threshold,
            )

            require(result["fp"] == 0, "Calibration FP")

            fitted[(name, kind)] = (
                model,
                threshold,
                result["tpr"],
            )

            print(
                f"{name}/{kind} "
                f"cal_TPR={result['tpr']:.3%} "
                f"cal_FP={result['fp']} "
                f"threshold={threshold:.10f}"
            )

    primary = max(
        fitted,
        key=lambda k: (
            fitted[k][2],
            -matrices[k[0]].shape[1],
        ),
    )

    print("Selected by calibration:", "/".join(primary))

    print("\n========== HISTORICAL EVALUATION ==========")

    primary_predictions = None

    for key, (model, threshold, _) in fitted.items():

        result, predicted = score_model(
            model,
            threshold,
            matrices[key[0]],
            labels,
            evaluation,
        )

        print("/".join(key), "|", format_result(result))

        if key == primary:
            primary_predictions = predicted

    print("\n========== MODEL DETAILS ==========")

    for name in sorted(set(models)):

        mask = models[evaluation] == name
        flagged = int(primary_predictions[mask].sum())
        count = int(mask.sum())

        print(
            f"{name}: {flagged}/{count} "
            f"({flagged/count:.3%})"
        )

    print("\n========== SUMMARY ==========")
    print("Players: 18,000")
    print("Existing dataset reused: YES")
    print("Additional event simulation: NONE")
    print("Primary:", "/".join(primary))
    print("Runtime feature parity: NOT YET VERIFIED")
    print("Real-world calibration: NOT YET VERIFIED")
    print("Historical split reused: YES")
    print("Live inference enabled: FALSE")
    print("Automatic BAN: FALSE")
    print(f"Elapsed: {perf_counter()-started:.2f}s")
    print("ALL LIVE CANDIDATE CHECKS COMPLETED")

    from .export_live_model_v3 import export_selected_model

    export_selected_model(
        primary,
        fitted,
        matrices,
        labels,
        calibration,
        evaluation,
        battle_keys,
    )



if __name__ == "__main__":
    main()
