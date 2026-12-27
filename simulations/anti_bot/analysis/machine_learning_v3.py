from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import (
    RandomForestClassifier,
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    IsolationForest,
)

from .statistics_v3 import load_dataset, require

from .specialist_base_v3 import (
    split_dataset,
    evaluate_specialist,
)

from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
)


SEED = 20261222
WORKERS = 4


def build_models():
    return {
        "M01_LOGISTIC": make_pipeline(
            SimpleImputer(
                strategy="median",
                add_indicator=True,
            ),
            StandardScaler(),
            LogisticRegression(
                max_iter=2000,
                class_weight="balanced",
                random_state=SEED,
            ),
        ),

        "M02_RANDOM_FOREST": make_pipeline(
            SimpleImputer(
                strategy="median",
                add_indicator=True,
            ),
            RandomForestClassifier(
                n_estimators=300,
                min_samples_leaf=5,
                class_weight="balanced",
                n_jobs=WORKERS,
                random_state=SEED,
            ),
        ),

        "M03_EXTRA_TREES": make_pipeline(
            SimpleImputer(
                strategy="median",
                add_indicator=True,
            ),
            ExtraTreesClassifier(
                n_estimators=300,
                min_samples_leaf=5,
                class_weight="balanced",
                n_jobs=WORKERS,
                random_state=SEED,
            ),
        ),

        "M04_HIST_GRADIENT": (
            HistGradientBoostingClassifier(
                max_iter=200,
                max_leaf_nodes=15,
                min_samples_leaf=20,
                l2_regularization=1.0,
                early_stopping=False,
                random_state=SEED,
            )
        ),

        "M05_ISOLATION_FOREST": make_pipeline(
            SimpleImputer(
                strategy="median",
                add_indicator=True,
            ),
            IsolationForest(
                n_estimators=300,
                max_samples=1024,
                n_jobs=WORKERS,
                random_state=SEED,
            ),
        ),
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, features, _ = load_dataset(
        args.dataset
    )

    excluded = {
        feature
        for group in CONTEXT_ONLY_GROUPS
        for feature in FEATURE_GROUPS[group]
    }

    selected = [
        feature
        for feature in features
        if feature.startswith("behavior__")
        and feature.removeprefix(
            "behavior__"
        ) not in excluded
    ]

    require(
        len(selected) == 52,
        "Invalid feature count",
    )

    require(
        all(
            feature.startswith("behavior__")
            for feature in selected
        ),
        "Unexpected input feature",
    )

    X = frame[selected].to_numpy(
        dtype=float
    )

    y = frame["is_bot"].to_numpy(
        dtype=int
    )

    model_ids = frame[
        "model_id"
    ].to_numpy()

    split = split_dataset(frame)

    require(
        X.shape == (18000, 52),
        "Invalid feature matrix",
    )

    require(
        not np.isinf(X).any(),
        "Infinite feature value",
    )

    print("[PASS] Feature isolation")
    print("[PASS] Dataset split")

    print(f"Players: {len(X):,}")
    print(f"Features: {X.shape[1]}")
    print(f"Training: {split.reference.sum():,}")
    print(f"Calibration: {split.calibration.sum():,}")
    print(f"Evaluation: {split.evaluation.sum():,}")

    records = []
    model_records = []

    membership = np.select(
        [
            split.reference,
            split.calibration,
            split.evaluation,
        ],
        [
            "reference",
            "calibration",
            "evaluation",
        ],
        default="invalid",
    )

    score_frame = pd.DataFrame({
        "task_id": frame["task_id"],
        "split": membership,
    })

    for name, estimator in build_models().items():

        print(f"\n========== {name} ==========")

        started = time.perf_counter()

        if name == "M05_ISOLATION_FOREST":

            training = (
                split.reference & (y == 0)
            )

            estimator.fit(X[training])

            scores = -estimator.score_samples(X)

        else:

            training = split.reference

            estimator.fit(
                X[training],
                y[training],
            )

            scores = estimator.predict_proba(
                X
            )[:, 1]

        eligible = (
            np.isfinite(X).sum(axis=1) > 0
        )

        scores = np.asarray(
            scores,
            dtype=float,
        )

        scores[~eligible] = np.nan

        require(
            np.isfinite(
                scores[eligible]
            ).all(),
            "Invalid prediction score",
        )

        result, details = evaluate_specialist(
            name,
            scores,
            y,
            model_ids,
            split,
        )

        elapsed = (
            time.perf_counter() - started
        )

        for record in result:
            record["elapsed_seconds"] = elapsed

        records.extend(result)
        model_records.extend(details)

        score_frame[name] = scores

        print(f"Training players: {training.sum():,}")
        print(f"Elapsed: {elapsed:.3f}s")

        print(
            pd.DataFrame(result)[[
                "condition",
                "phase",
                "tp",
                "fp",
                "tpr",
                "fpr",
                "max_model_fpr",
            ]].to_string(
                index=False,
                float_format=lambda x: f"{x:.6f}",
            )
        )

        print(f"[PASS] {name}")

    results = pd.DataFrame(records)

    details = pd.DataFrame(
        model_records
    )

    require(
        len(results) == 20,
        "Invalid result count",
    )

    require(
        len(details) == 720,
        "Invalid model result count",
    )

    results.to_csv(
        output / "ml_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "ml_model_comparison.csv",
        index=False,
    )

    score_frame.to_csv(
        output / "ml_scores.csv",
        index=False,
    )

    evaluation = results[
        results["phase"] == "evaluation"
    ].copy()

    print("\n========== FINAL COMPARISON ==========")

    print(
        evaluation[[
            "detector",
            "condition",
            "coverage",
            "tp",
            "fp",
            "tpr",
            "fpr",
            "max_model_fpr",
            "elapsed_seconds",
        ]].sort_values(
            ["condition", "tpr"],
            ascending=[True, False],
        ).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    strict = details[
        (details["condition"] == "B_all_models")
        & (details["phase"] == "evaluation")
    ]

    print("\n========== MODEL EVALUATION ==========")

    print(
        strict.pivot(
            index="model_id",
            columns="detector",
            values="alert_rate",
        ).to_string(
            float_format=lambda x: f"{x:.4f}",
        )
    )

    print("\n========== FINAL SUMMARY ==========")
    print("Algorithms: 5")
    print("Behavior features: 52")
    print("Context-only features: excluded")
    print("Asset features: excluded")
    print("Dataset: development")
    print("External evaluation: not performed")
    print("ALL MACHINE LEARNING CHECKS PASSED")


if __name__ == "__main__":
    main()
