import gzip
import hashlib
import json
import os

from time import perf_counter

import numpy as np
import sklearn

from ..temporal import unified_dataset_v3 as dataset

from ..temporal.feature_catalog_v3 import (
    get_feature_catalog,
)

from .unified_final_evaluation_v3 import (
    load_dataset,
    make_splits,
    fit_model,
)

from .monitor_inference_v3 import (
    MonitorModel,
    load_monitor_model,
)

from .unified_comparison_v3 import metrics


def require(condition, message):
    if not condition:
        raise AssertionError(message)

    print(f"[PASS] {message}")


def convert_tree(estimator):
    tree = estimator.tree_

    values = tree.value[:, 0, :]
    totals = values.sum(axis=1)

    if not np.all(totals > 0):
        raise ValueError("Empty tree node")

    probabilities = values[:, 1] / totals

    return {
        "left": tree.children_left.tolist(),
        "right": tree.children_right.tolist(),
        "feature": tree.feature.tolist(),
        "threshold": tree.threshold.tolist(),
        "probability": probabilities.tolist(),
    }


def portable_scores(model, X):
    scores = np.empty(len(X), dtype=float)

    for index, row in enumerate(X):
        values = [
            None if np.isnan(value) else float(value)
            for value in row
        ]

        scores[index] = model.score_vector(values)

    return scores


def main():
    started = perf_counter()

    matrices, labels, models = load_dataset()

    train, cal, test = make_splits(
        labels, models
    )

    X = matrices["NEW1342"]

    print("\n========== MODEL TRAINING ==========")

    pipeline, original_threshold, _ = fit_model(
        X, labels, train, cal, "ET"
    )

    imputer = pipeline.steps[0][1]
    estimator = pipeline.steps[-1][1]

    require(
        estimator.classes_.tolist() == [0, 1],
        "Classifier label contract",
    )

    require(
        len(estimator.estimators_) == 128,
        "All 128 trees available",
    )

    estimator.n_jobs = 1

    catalog = get_feature_catalog()

    artifact = {
        "format_version": 1,
        "algorithm": "NEW1342/ET",
        "mode": "MONITOR_ONLY",
        "observation_days": 14,
        "catalog_fingerprint": catalog.fingerprint,
        "source_fingerprint": dataset.expanded_fingerprint(),
        "features": list(catalog.candidate),
        "medians": imputer.statistics_.tolist(),
        "threshold": float(original_threshold),
        "trees": [
            convert_tree(tree)
            for tree in estimator.estimators_
        ],
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
    }

    print("\n========== PORTABLE INFERENCE ==========")

    portable = MonitorModel(artifact)

    reference_cal = pipeline.predict_proba(
        X[cal]
    )[:, 1]

    actual_cal = portable_scores(
        portable, X[cal]
    )

    require(
        np.allclose(
            reference_cal,
            actual_cal,
            atol=1e-12,
            rtol=0,
        ),
        "Calibration score equivalence",
    )

    # Recompute threshold from calibration normals only.
    # Avoid floating-point rounding differences.
    threshold = float(
        np.nextafter(
            actual_cal[labels[cal] == 0].max(),
            np.inf,
        )
    )

    require(
        abs(threshold - original_threshold) <= 1e-12,
        "Original threshold reproduced",
    )

    artifact["threshold"] = threshold

    portable = MonitorModel(artifact)

    require(
        not np.any(
            actual_cal[labels[cal] == 0] >= threshold
        ),
        "Zero calibration false positives",
    )

    reference_test = pipeline.predict_proba(
        X[test]
    )[:, 1]

    actual_test = portable_scores(
        portable, X[test]
    )

    require(
        np.allclose(
            reference_test,
            actual_test,
            atol=1e-12,
            rtol=0,
        ),
        "Evaluation score equivalence",
    )

    result = metrics(
        labels[test],
        actual_test >= threshold,
    )

    print("\n========== REPRODUCED PERFORMANCE ==========")
    print(f"TPR: {result['tpr']:.3%}")
    print(f"FPR: {result['fpr']:.3%}")
    print(f"TP={result['tp']} FP={result['fp']}")
    print(f"TN={result['tn']} FN={result['fn']}")

    require(
        result["tp"] == 2032
        and result["fp"] == 1
        and result["tn"] == 2999
        and result["fn"] == 368,
        "Original final evaluation reproduced",
    )

    print("\n========== MONITOR SAFETY ==========")

    sample = {
        name: (
            None if np.isnan(value)
            else float(value)
        )
        for name, value in zip(
            catalog.candidate, X[0]
        )
    }

    normal = portable.evaluate(
        sample,
        observation_days=14,
        observation_complete=True,
    )

    require(
        normal["automatic_ban"] is False,
        "Automatic BAN disabled",
    )

    incomplete = portable.evaluate(
        sample,
        observation_days=7,
        observation_complete=True,
    )

    require(
        incomplete["status"] == "INSUFFICIENT_DATA"
        and incomplete["score"] is None,
        "Insufficient observation period rejected",
    )

    incomplete = portable.evaluate(
        sample,
        observation_days=14,
        observation_complete=False,
    )

    require(
        incomplete["status"] == "INSUFFICIENT_DATA",
        "Incomplete observations rejected",
    )

    missing = dict.fromkeys(catalog.candidate)

    require(
        portable.evaluate(
            missing,
            observation_days=14,
            observation_complete=True,
        )["status"] == "INSUFFICIENT_DATA",
        "All missing features rejected",
    )

    modified = dict(sample)
    modified["model_id"] = 1

    try:
        portable.evaluate(
            modified,
            observation_days=14,
            observation_complete=True,
        )
    except ValueError:
        print("[PASS] Unexpected input rejected")
    else:
        raise AssertionError("Unexpected input accepted")

    print("\n========== MODEL EXPORT ==========")

    path = (
        dataset.DATASETS
        / "unified_monitor_model_v3.json.gz"
    )

    temporary = path.with_suffix(".tmp")

    try:
        with gzip.open(
            temporary, "wt", encoding="utf-8",
            compresslevel=6,
        ) as file:
            json.dump(
                artifact,
                file,
                allow_nan=False,
                separators=(",", ":"),
            )

        restored = load_monitor_model(temporary)

        require(
            restored.evaluate(
                sample,
                observation_days=14,
                observation_complete=True,
            ) == normal,
            "Saved model readback equivalence",
        )

        os.replace(temporary, path)

    finally:
        temporary.unlink(missing_ok=True)

    digest = hashlib.sha256(
        path.read_bytes()
    ).hexdigest()

    print("Model:", path)
    print(f"Model size: {path.stat().st_size/1024**2:.2f} MiB")
    print("SHA256:", digest)
    print("Algorithm: NEW1342/ET")
    print("Trees: 128")
    print("Input features: 1342")
    print("Mode: MONITOR_ONLY")
    print(f"Elapsed: {perf_counter()-started:.3f}s")
    print("ALL MODEL EXPORT CHECKS PASSED")


if __name__ == "__main__":
    main()
