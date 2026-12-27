from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.model_selection import ParameterSampler
from sklearn.ensemble import (
    RandomForestClassifier,
    HistGradientBoostingClassifier,
)
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer

from .statistics_v3 import load_dataset, require

from .specialist_base_v3 import (
    split_dataset,
    calibrate_threshold,
    evaluate_specialist,
)

from .discrimination_v3 import evaluate_threshold

from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
)

from .machine_learning_v3 import build_models


SEED = 20261222
WORKERS = 4


def build_candidates():
    original = build_models()

    yield (
        "HG_BASE",
        "HG",
        {},
        original["M04_HIST_GRADIENT"],
    )

    yield (
        "RF_BASE",
        "RF",
        {},
        original["M02_RANDOM_FOREST"],
    )

    hg_parameters = {
        "max_iter": [100, 200, 300, 400],
        "max_leaf_nodes": [7, 15, 31, 63],
        "min_samples_leaf": [10, 20, 30, 40],
        "learning_rate": [0.03, 0.05, 0.1, 0.15],
        "l2_regularization": [0.0, 0.5, 1.0, 5.0],
    }

    rf_parameters = {
        "n_estimators": [200, 300, 500],
        "max_depth": [8, 12, 20, None],
        "min_samples_leaf": [2, 5, 10, 20],
        "max_features": ["sqrt", 0.5, 1.0],
    }

    for index, params in enumerate(
        ParameterSampler(
            hg_parameters,
            n_iter=24,
            random_state=SEED,
        ),
        start=1,
    ):
        yield (
            f"HG_{index:02d}",
            "HG",
            params,
            HistGradientBoostingClassifier(
                **params,
                early_stopping=False,
                random_state=SEED,
            ),
        )

    for index, params in enumerate(
        ParameterSampler(
            rf_parameters,
            n_iter=16,
            random_state=SEED,
        ),
        start=1,
    ):
        yield (
            f"RF_{index:02d}",
            "RF",
            params,
            make_pipeline(
                SimpleImputer(
                    strategy="median",
                    add_indicator=True,
                ),
                RandomForestClassifier(
                    **params,
                    class_weight="balanced",
                    n_jobs=WORKERS,
                    random_state=SEED,
                ),
            ),
        )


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

    X = frame[selected].to_numpy(dtype=float)

    y = frame["is_bot"].to_numpy(dtype=int)

    models = frame["model_id"].to_numpy()

    split = split_dataset(frame)

    require(
        X.shape == (18000, 52),
        "Invalid feature matrix",
    )

    require(
        not np.isinf(X).any(),
        "Infinite feature values",
    )

    eligible = np.isfinite(X).any(axis=1)

    require(
        eligible.all(),
        "Unexpected empty feature row",
    )

    candidates = list(build_candidates())

    require(
        len(candidates) == 42,
        "Invalid candidate count",
    )

    print("[PASS] Dataset and feature validation")
    print("Training: 9000")
    print("Calibration: 4500")
    print("Evaluation: 4500")
    print("Candidates: 42 (40 new + 2 baseline)")

    records = []
    saved_scores = {}
    started = time.perf_counter()

    # Search uses training and calibration only.
    search_mask = (
        split.reference | split.calibration
    )

    search_X = X[search_mask]
    search_y = y[search_mask]
    search_models = models[search_mask]

    train = split.reference[search_mask]
    calibration = split.calibration[search_mask]

    for index, (
        name,
        family,
        params,
        estimator,
    ) in enumerate(candidates, start=1):

        candidate_started = time.perf_counter()

        estimator.fit(
            search_X[train],
            search_y[train],
        )

        scores = estimator.predict_proba(
            search_X
        )[:, 1]

        require(
            np.isfinite(scores).all(),
            f"Invalid scores: {name}",
        )

        threshold = calibrate_threshold(
            scores,
            search_y,
            search_models,
            calibration,
            strict=True,
        )

        metrics, details = evaluate_threshold(
            scores[calibration],
            search_y[calibration],
            search_models[calibration],
            threshold,
        )

        require(
            metrics["fp"] == 0,
            f"Calibration false positives: {name}",
        )

        bot_rates = {
            row["model_id"]: row["alert_rate"]
            for row in details
            if row["is_bot"] == 1
        }

        elapsed = (
            time.perf_counter()
            - candidate_started
        )

        records.append({
            "detector": name,
            "family": family,
            "parameters": json.dumps(
                params,
                sort_keys=True,
            ),
            "b02_tpr": bot_rates["B02"],
            "b03_tpr": bot_rates["B03"],
            "elapsed_seconds": elapsed,
            **metrics,
        })

        print(
            f"[{index:02d}/42] {name:<10} "
            f"TPR={metrics['tpr']:.4%} "
            f"FP={metrics['fp']} "
            f"B02={bot_rates['B02']:.2%} "
            f"B03={bot_rates['B03']:.2%} "
            f"time={elapsed:.2f}s",
            flush=True,
        )

    results = pd.DataFrame(records)

    results["weak_bot_mean"] = (
        results["b02_tpr"]
        + results["b03_tpr"]
    ) / 2

    results = results.sort_values(
        ["tpr", "weak_bot_mean", "detector"],
        ascending=[False, False, True],
    )

    results.to_csv(
        output / "optimization_calibration.csv",
        index=False,
    )

    # Select winners before accessing evaluation.
    winners = {}

    for family in ("HG", "RF"):
        ranked = results[
            results["family"] == family
        ]

        winners[family] = ranked.iloc[0]["detector"]

    selected_names = {
        "HG_BASE",
        "RF_BASE",
        *winners.values(),
    }

    print("\n========== SELECTED MODELS ==========")

    print(json.dumps(
        winners,
        indent=2,
    ))

    print("\n========== CALIBRATION TOP 15 ==========")

    columns = [
        "detector",
        "tp",
        "fp",
        "tpr",
        "b02_tpr",
        "b03_tpr",
        "weak_bot_mean",
    ]

    print(
        results[columns].head(15).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== FINAL EVALUATION ==========")

    evaluation_records = []
    model_records = []

    for name, family, params, estimator in (
        build_candidates()
    ):
        if name not in selected_names:
            continue

        estimator.fit(
            X[split.reference],
            y[split.reference],
        )

        scores = estimator.predict_proba(
            X
        )[:, 1]

        saved_scores[name] = scores

        result, details = evaluate_specialist(
            name,
            scores,
            y,
            models,
            split,
        )

        # Verify calibration reproducibility.
        strict_calibration = next(
            row for row in result
            if row["condition"] == "B_all_models"
            and row["phase"] == "calibration"
        )

        original = results[
            results["detector"] == name
        ].iloc[0]

        require(
            strict_calibration["tp"] == original["tp"]
            and strict_calibration["fp"] == original["fp"],
            f"Calibration mismatch: {name}",
        )

        evaluation_records.extend(result)
        model_records.extend(details)

        print(f"[PASS] Reproducibility: {name}")

    evaluation = pd.DataFrame(
        evaluation_records
    )

    details = pd.DataFrame(model_records)

    evaluation.to_csv(
        output / "optimization_evaluation.csv",
        index=False,
    )

    details.to_csv(
        output / "optimization_model_evaluation.csv",
        index=False,
    )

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

    pd.DataFrame({
        "task_id": frame["task_id"],
        "split": membership,
        **saved_scores,
    }).to_csv(
        output / "optimization_scores.csv",
        index=False,
    )

    strict = evaluation[
        (evaluation["condition"] == "B_all_models")
        & (evaluation["phase"] == "evaluation")
    ]

    print(
        strict[[
            "detector",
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

    strict_details = details[
        (details["condition"] == "B_all_models")
        & (details["phase"] == "evaluation")
    ]

    print("\n========== MODEL EVALUATION ==========")

    print(
        strict_details.pivot(
            index="model_id",
            columns="detector",
            values="alert_rate",
        ).to_string(
            float_format=lambda x: f"{x:.4f}",
        )
    )

    print("\n========== WINNER PARAMETERS ==========")

    for family, name in winners.items():
        row = results[
            results["detector"] == name
        ].iloc[0]

        print(
            family,
            name,
            row["parameters"],
        )

    elapsed = time.perf_counter() - started

    print("\n========== FINAL SUMMARY ==========")
    print("New candidates: 40")
    print("Baseline candidates: 2")
    print(f"Evaluated finalists: {len(selected_names)}")
    print("Selection: calibration only")
    print("External evaluation: not performed")
    print(f"Elapsed: {elapsed:.3f}s")
    print("ALL OPTIMIZATION CHECKS PASSED")


if __name__ == "__main__":
    main()
