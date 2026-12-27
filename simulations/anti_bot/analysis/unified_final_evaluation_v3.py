import json
import sqlite3

from collections import Counter
from contextlib import closing
from time import perf_counter

import numpy as np

from scipy.stats import beta
from sklearn.metrics import roc_auc_score

from ..features_a9 import extract_a9_features

from ..temporal import unified_dataset_v3 as dataset

from ..temporal.feature_catalog_v3 import (
    get_feature_catalog,
)

from .unified_comparison_v3 import (
    make_model,
    calibrate,
    metrics,
)


SEED = 20261228
FPR_TARGET = 0.001


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def upper_bound(failures, count):
    if failures == count:
        return 1.0

    return float(
        beta.ppf(
            0.95,
            failures + 1,
            count - failures,
        )
    )


def load_dataset():
    print("========== DATABASE VERIFICATION ==========")

    path = dataset.dataset_path(
        "unified_development_18000_14d_v3.sqlite3"
    )

    config = dataset.create_config(
        500, 14, 20261227, "development"
    )

    uri = path.resolve().as_uri() + "?mode=ro"

    with closing(
        sqlite3.connect(uri, uri=True)
    ) as connection:

        require(
            connection.execute(
                "PRAGMA application_id"
            ).fetchone()[0] == dataset.APPLICATION_ID,
            "Invalid database type",
        )

        saved_config = json.loads(
            connection.execute(
                "SELECT value FROM metadata WHERE key='config'"
            ).fetchone()[0]
        )

        require(
            saved_config == config,
            "Dataset configuration changed",
        )

        require(
            connection.execute(
                "PRAGMA quick_check"
            ).fetchone()[0] == "ok",
            "Database integrity failure",
        )

        require(
            not connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall(),
            "Foreign key failure",
        )

        for table in ("observations", "labels"):
            require(
                connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0] == 18000,
                f"Incomplete table: {table}",
            )

    print("[PASS] Database integrity and configuration")
    print("[PASS] All 18,000 observations and labels")

    catalog = get_feature_catalog()

    old_keys = tuple(sorted(
        extract_a9_features(()).behavior
    ))

    new_keys = catalog.candidate

    controlled = [
        i for i, name in enumerate(old_keys)
        if name in new_keys
    ]

    require(
        (len(old_keys), len(controlled), len(new_keys))
        == (57, 51, 1342),
        "Feature schema mismatch",
    )

    old = np.empty((18000, 57), dtype=np.float64)
    new = np.empty((18000, 1342), dtype=np.float64)

    labels = np.empty(18000, dtype=int)
    models = np.empty(18000, dtype="U8")
    seeds = set()

    tasks = tuple(dataset.create_tasks(config))

    events = requests = operations = days = count = 0

    print("\n========== FEATURE LOADING ==========")

    for index, row in enumerate(dataset.read_records(path)):
        require(index < len(tasks), "Unexpected extra row")

        task = tasks[index]
        meta = row["metadata"]

        require(
            meta["task_id"] == task.task_id
            and meta["model_id"] == task.profile.model_id
            and meta["seed"] == task.seed
            and meta["split"] == "development",
            "Task identity mismatch",
        )

        require(
            meta["seed"] not in seeds,
            "Duplicate simulation seed",
        )

        seeds.add(meta["seed"])

        require(
            meta["is_bot"] == int(
                meta["model_id"].startswith("B")
            ),
            "Incorrect label",
        )

        require(
            len(row["daily"]) == 14
            and all(day[-1] for day in row["daily"]),
            "Incomplete daily observation",
        )

        for i, name in enumerate(
            ("operations", "requests", "events")
        ):
            require(
                row[name] == sum(
                    day[i] for day in row["daily"]
                ),
                "Daily total mismatch",
            )

        features = row["features"].behavior

        old[index] = [
            features[key] for key in old_keys
        ]

        new[index] = [
            features[key] for key in new_keys
        ]

        labels[index] = meta["is_bot"]
        models[index] = meta["model_id"]

        operations += row["operations"]
        requests += row["requests"]
        events += row["events"]
        days += len(row["daily"])
        count += 1

        if count % 3000 == 0:
            print(f"Loaded: {count}/18000")

    require(count == 18000, "Missing observations")

    counts = Counter(models)

    require(
        len(counts) == 36
        and set(counts.values()) == {500},
        "Invalid model balance",
    )

    require(
        (labels == 0).sum() == 10000
        and (labels == 1).sum() == 8000,
        "Invalid class balance",
    )

    require(days == 252000, "Invalid observation days")

    matrices = {
        "OLD57": old,
        "OLD51": old[:, controlled],
        "NEW1342": new,
    }

    for name, X in matrices.items():
        require(
            not np.isinf(X).any(),
            "Infinite feature",
        )

        print(
            f"{name}: {X.shape} "
            f"availability={np.isfinite(X).mean():.2%}"
        )

    print("\n========== DATASET TOTALS ==========")
    print(f"Players: {count:,}")
    print(f"Observation days: {days:,}")
    print(f"Operations: {operations:,}")
    print(f"Requests: {requests:,}")
    print(f"Events: {events:,}")
    print(
        f"Database size: "
        f"{path.stat().st_size / 1024**2:.2f} MiB"
    )

    return matrices, labels, models


def make_splits(labels, models):
    # The first 360 pilot players belong to training only.
    player_index = np.arange(len(labels)) // 36

    train = player_index < 200

    calibration = (
        (player_index >= 200)
        & (player_index < 350)
    )

    test = player_index >= 350

    require(
        np.all(train | calibration | test),
        "Incomplete split",
    )

    require(
        not np.any(train & calibration)
        and not np.any(train & test)
        and not np.any(calibration & test),
        "Overlapping split",
    )

    require(train[:360].all(), "Pilot data leakage")

    print("\n========== DATA SPLITS ==========")

    for name, mask, size in (
        ("TRAIN", train, 200),
        ("CALIBRATION", calibration, 150),
        ("EVALUATION", test, 150),
    ):
        counts = Counter(models[mask])

        require(
            len(counts) == 36
            and set(counts.values()) == {size},
            "Unbalanced split",
        )

        print(
            f"{name}: "
            f"normal={int((labels[mask] == 0).sum())} "
            f"bot={int((labels[mask] == 1).sum())}"
        )

    print("[PASS] Independent splits")
    print("[PASS] Pilot data isolated from final evaluation")

    return train, calibration, test


def fit_model(X, labels, train, cal, kind):
    require(not np.any(train & cal), "Training leakage")

    model = make_model(kind, SEED)

    model.fit(
        X[train],
        labels[train],
    )

    scores = model.predict_proba(X[cal])[:, 1]

    threshold = calibrate(scores, labels[cal])

    return model, threshold, scores


def score_model(model, threshold, X, labels, mask):
    scores = model.predict_proba(X[mask])[:, 1]
    predicted = scores >= threshold

    result = metrics(labels[mask], predicted)

    result["auc"] = roc_auc_score(
        labels[mask], scores
    )

    result["upper"] = upper_bound(
        result["fp"],
        result["fp"] + result["tn"],
    )

    return result, predicted


def format_result(result):
    return (
        f"AUC={result['auc']:.5f} "
        f"TPR={result['tpr']:.3%} "
        f"FPR={result['fpr']:.3%} "
        f"FPR95upper={result['upper']:.4%} "
        f"TP={result['tp']} FP={result['fp']} "
        f"TN={result['tn']} FN={result['fn']}"
    )


def known_comparison(
    matrices, labels, models,
    train, cal, test,
):
    print("\n========== KNOWN BOT CALIBRATION ==========")

    fitted = {}

    for name, X in matrices.items():
        for kind in ("LR", "ET"):
            started = perf_counter()

            model, threshold, scores = fit_model(
                X, labels, train, cal, kind
            )

            result = metrics(
                labels[cal],
                scores >= threshold,
            )

            require(
                result["fp"] == 0,
                "Calibration threshold failure",
            )

            key = (name, kind)

            fitted[key] = (
                model,
                threshold,
                result["tpr"],
            )

            print(
                f"{name}/{kind} "
                f"threshold={threshold:.10f} "
                f"cal_TPR={result['tpr']:.3%} "
                f"cal_FP={result['fp']} "
                f"time={perf_counter()-started:.2f}s"
            )

    # Choose using calibration only, before testing.
    primary = max(
        fitted,
        key=lambda key: (
            fitted[key][2],
            -matrices[key[0]].shape[1],
        ),
    )

    print(
        "\nPrimary candidate selected before evaluation:",
        "/".join(primary),
    )

    print("\n========== FINAL KNOWN BOT EVALUATION ==========")

    primary_predictions = None

    for key, (model, threshold, _) in fitted.items():
        name, kind = key

        result, predicted = score_model(
            model,
            threshold,
            matrices[name],
            labels,
            test,
        )

        print(
            f"{name}/{kind} | "
            + format_result(result)
        )

        if key == primary:
            primary_predictions = predicted

            print(
                "  Empirical FPR target:",
                "PASS" if result["fpr"] < FPR_TARGET
                else "NOT MET",
            )

            print(
                "  One-sided 95% upper bound:",
                "PASS" if result["upper"] < FPR_TARGET
                else "NOT MET",
            )

    print("\n========== PRIMARY MODEL DETAILS ==========")

    for name in sorted(set(models)):
        selected = models[test] == name

        flagged = int(
            primary_predictions[selected].sum()
        )

        count = int(selected.sum())

        print(
            f"{name}: {flagged}/{count} "
            f"({flagged/count:.3%})"
        )

    return primary


def unknown_comparison(
    matrices, labels, models,
    train, cal, test, primary,
):
    print("\n========== UNKNOWN BOT EVALUATION ==========")

    variants = list(dict.fromkeys([
        ("OLD57", "ET"),
        ("NEW1342", "ET"),
        primary,
    ]))

    results = {key: [] for key in variants}

    normal_cal = cal & (labels == 0)
    normal_test = test & (labels == 0)

    for target in sorted(
        name for name in set(models)
        if name.startswith("B")
    ):
        target_mask = models == target

        local_train = train & ~target_mask
        local_test = normal_test | (test & target_mask)

        require(
            not np.any(local_train & target_mask)
            and not np.any(normal_cal & target_mask),
            "Unknown model leakage",
        )

        for name, kind in variants:
            started = perf_counter()

            model, threshold, _ = fit_model(
                matrices[name],
                labels,
                local_train,
                normal_cal,
                kind,
            )

            result, _ = score_model(
                model,
                threshold,
                matrices[name],
                labels,
                local_test,
            )

            results[(name, kind)].append(result)

            print(
                f"{target} {name}/{kind} | "
                + format_result(result)
                + f" time={perf_counter()-started:.2f}s"
            )

    print("\n========== UNKNOWN BOT SUMMARY ==========")

    for key, values in results.items():
        print(
            f'{"/".join(key)}: '
            f'mean_AUC={np.mean([r["auc"] for r in values]):.5f} '
            f'mean_TPR={np.mean([r["tpr"] for r in values]):.3%} '
            f'mean_FPR={np.mean([r["fpr"] for r in values]):.3%} '
            f'worst_FPR={max(r["fpr"] for r in values):.3%}'
        )

    print(
        "Note: unknown experiments reuse "
        "the same normal evaluation population."
    )

    return len(variants) * 16


def main():
    started = perf_counter()

    matrices, labels, models = load_dataset()

    train, cal, test = make_splits(
        labels, models
    )

    primary = known_comparison(
        matrices, labels, models,
        train, cal, test,
    )

    unknown_fits = unknown_comparison(
        matrices, labels, models,
        train, cal, test, primary,
    )

    print("\n========== FINAL SUMMARY ==========")
    print("Players: 18,000")
    print("Models: 36")
    print("Observation days: 252,000")
    print("Features: 1,850")
    print("Primary candidate:", "/".join(primary))
    print("Known comparison fits: 6")
    print("Unknown comparison fits:", unknown_fits)
    print("Final evaluation normals: 3,000")
    print("Database access: read only")
    print("Automatic BAN: not enabled")
    print(f"Elapsed: {perf_counter()-started:.3f}s")
    print("ALL LARGE SCALE EVALUATIONS COMPLETED")


if __name__ == "__main__":
    main()
