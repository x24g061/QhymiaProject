import gzip
import hashlib
import json
import os

import numpy as np
import sklearn

from apps.anti_bot.live_inference import (
    MODEL_ALGORITHM,
    MODEL_SCHEMA,
    MODEL_MODE,
    LiveMonitorModel,
    feature_keys,
    load_live_model,
)

from ..temporal import unified_dataset_v3 as dataset

from .export_monitor_model_v3 import (
    convert_tree,
    portable_scores,
)

from .unified_comparison_v3 import metrics


def require(condition, message):
    if not condition:
        raise AssertionError(message)

    print("[PASS]", message)


def export_selected_model(
    primary,
    fitted,
    matrices,
    labels,
    calibration,
    evaluation,
    battle_keys,
):

    print("\n========== LIVE MODEL EXPORT ==========")

    require(
        primary == ("LIVE-B", "ET"),
        "Selected algorithm reproduced",
    )

    pipeline, original_threshold, _ = fitted[primary]
    X = matrices["LIVE-B"]

    imputer = pipeline.steps[0][1]
    estimator = pipeline.steps[-1][1]

    estimator.n_jobs = 1

    require(
        estimator.classes_.tolist() == [0, 1],
        "Classifier label ordering",
    )

    keys = feature_keys()

    require(
        keys[10:] == tuple(battle_keys),
        "Training and runtime feature order identical",
    )

    artifact = {
        "format_version": 1,
        "schema": MODEL_SCHEMA,
        "algorithm": MODEL_ALGORITHM,
        "mode": MODEL_MODE,
        "observation_days": 14,
        "source_fingerprint": dataset.expanded_fingerprint(),
        "features": list(keys),
        "medians": imputer.statistics_.tolist(),
        "threshold": float(original_threshold),
        "trees": [
            convert_tree(tree)
            for tree in estimator.estimators_
        ],
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
    }

    portable = LiveMonitorModel(artifact)

    reference = pipeline.predict_proba(X[calibration])[:, 1]
    actual = portable_scores(portable, X[calibration])

    require(
        np.allclose(reference, actual, atol=1e-12, rtol=0),
        "Calibration prediction equivalence",
    )

    threshold = float(np.nextafter(
        actual[labels[calibration] == 0].max(),
        np.inf,
    ))

    require(
        abs(threshold - original_threshold) <= 1e-12,
        "Calibration threshold equivalence",
    )

    artifact["threshold"] = threshold
    portable = LiveMonitorModel(artifact)

    require(
        not np.any(
            actual[labels[calibration] == 0] >= threshold
        ),
        "Zero calibration false positives",
    )

    reference = pipeline.predict_proba(X[evaluation])[:, 1]
    actual = portable_scores(portable, X[evaluation])

    require(
        np.allclose(reference, actual, atol=1e-12, rtol=0),
        "Evaluation prediction equivalence",
    )

    result = metrics(
        labels[evaluation],
        actual >= threshold,
    )

    require(
        (
            result["tp"],
            result["fp"],
            result["tn"],
            result["fn"],
        ) == (1636, 0, 3000, 764),
        "Historical detection performance reproduced",
    )

    print(f"Detection rate: {result['tpr']:.3%}")
    print(f"False positive rate: {result['fpr']:.3%}")

    sample = {
        name: (
            None if np.isnan(value)
            else float(value)
        )
        for name, value in zip(keys, X[0])
    }

    valid = portable.evaluate(
        sample,
        observation_days=14,
        observation_complete=True,
    )

    require(
        valid["automatic_ban"] is False,
        "Automatic BAN disabled",
    )

    for days, complete in (
        (7, True),
        (14, False),
    ):
        output = portable.evaluate(
            sample,
            observation_days=days,
            observation_complete=complete,
        )

        require(
            output["status"] == "INSUFFICIENT_DATA"
            and output["score"] is None,
            "Incomplete observation rejected",
        )

    missing = dict.fromkeys(keys)

    require(
        portable.evaluate(
            missing,
            observation_days=14,
            observation_complete=True,
        )["score"] is None,
        "Missing observation rejected",
    )

    path = dataset.DATASETS / "live_monitor_model_v3.json.gz"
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

        restored = load_live_model(temporary)

        require(
            restored.evaluate(
                sample,
                observation_days=14,
                observation_complete=True,
            ) == valid,
            "Saved model readback equivalence",
        )

        os.replace(temporary, path)

    finally:
        temporary.unlink(missing_ok=True)

    print("Artifact:", path)
    print("Size:", round(path.stat().st_size / 1024, 2), "KiB")
    print("SHA256:", hashlib.sha256(path.read_bytes()).hexdigest())
    print("Features: 318")
    print("Trees: 128")
    print("Mode: SHADOW_ONLY")
    print("ALL LIVE MODEL EXPORT CHECKS PASSED")
