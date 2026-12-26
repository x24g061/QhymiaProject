from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require
from .specialist_base_v3 import (
    split_dataset,
    evaluate_specialist,
)
from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
)
from .unknown_bot_v3 import build_estimator


TARGETS = ("HG_21", "RF_08")

CONDITIONS = {
    "AB00_ALL": (),
    "AB01_NO_FISHING": ("G05",),
    "AB02_NO_EXPLORATION": ("G03",),
    "AB03_NO_ARENA": ("G04",),
    "AB04_NO_MARKET": ("G06",),
    "AB05_NO_ACTIVITY": ("G07",),
    "AB06_NO_NETWORK": ("G01",),
    "AB07_NO_USAGE_PROXY": (),
    "AB08_COMMON_ONLY": (
        "G03", "G04", "G05", "G06", "G09",
    ),
}

EXPECTED_COUNTS = {
    "AB00_ALL": 52,
    "AB01_NO_FISHING": 35,
    "AB02_NO_EXPLORATION": 44,
    "AB03_NO_ARENA": 44,
    "AB04_NO_MARKET": 48,
    "AB05_NO_ACTIVITY": 49,
    "AB06_NO_NETWORK": 43,
    "AB07_NO_USAGE_PROXY": 50,
    "AB08_COMMON_ONLY": 14,
}


def select_features(features, condition):
    excluded_groups = (
        set(CONTEXT_ONLY_GROUPS)
        | set(CONDITIONS[condition])
    )

    excluded = {
        name
        for group in excluded_groups
        for name in FEATURE_GROUPS[group]
    }

    selected = [
        name for name in features
        if name.startswith("behavior__")
        and name.removeprefix("behavior__")
        not in excluded
    ]

    if condition == "AB07_NO_USAGE_PROXY":
        selected = [
            name for name in selected
            if not name.removeprefix(
                "behavior__"
            ).startswith(("J01", "J02"))
        ]

    return selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, features, _ = load_dataset(args.dataset)

    split = split_dataset(frame)

    y = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    records = []
    model_records = []
    feature_records = []
    saved_scores = {}

    started = time.perf_counter()

    matrices = {}

    for condition in CONDITIONS:
        selected = select_features(
            features, condition
        )

        require(
            len(selected) == EXPECTED_COUNTS[condition],
            f"Feature count mismatch: {condition}: "
            f"{len(selected)}",
        )

        X = frame[selected].to_numpy(dtype=float)

        require(
            not np.isinf(X).any(),
            f"Infinite feature: {condition}",
        )

        matrices[condition] = X

        for feature in selected:
            feature_records.append({
                "condition": condition,
                "feature": feature,
            })

        print(
            f"[PASS] {condition}: "
            f"{len(selected)} features"
        )

    print("\n========== ABLATION TEST ==========")

    for target in TARGETS:
        for condition, X in matrices.items():

            run_started = time.perf_counter()

            name = f"{target}_{condition}"

            estimator = build_estimator(target)

            estimator.fit(
                X[split.reference],
                y[split.reference],
            )

            scores = estimator.predict_proba(X)[:, 1]

            eligible = np.isfinite(X).any(axis=1)
            scores[~eligible] = np.nan

            saved_scores[name] = scores

            result, details = evaluate_specialist(
                name,
                scores,
                y,
                models,
                split,
            )

            for row in result:
                records.append({
                    **row,
                    "family": target,
                    "ablation": condition,
                    "feature_count": X.shape[1],
                })

            for row in details:
                model_records.append({
                    **row,
                    "family": target,
                    "ablation": condition,
                })

            strict_cal = next(
                row for row in result
                if row["condition"] == "B_all_models"
                and row["phase"] == "calibration"
            )

            require(
                strict_cal["fp"] == 0,
                f"Calibration FP: {name}",
            )

            elapsed = (
                time.perf_counter() - run_started
            )

            print(
                f"[PASS] {name} "
                f"features={X.shape[1]} "
                f"calibration TPR="
                f"{strict_cal['tpr']:.2%} "
                f"time={elapsed:.2f}s",
                flush=True,
            )

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 72,
        "Invalid result count",
    )

    require(
        len(details) == 2592,
        "Invalid model result count",
    )

    results.to_csv(
        output / "ablation_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "ablation_model_details.csv",
        index=False,
    )

    pd.DataFrame(feature_records).to_csv(
        output / "ablation_features.csv",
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
        output / "ablation_scores.csv",
        index=False,
    )

    strict = results[
        results["condition"] == "B_all_models"
    ]

    columns = [
        "detector",
        "feature_count",
        "tp",
        "fp",
        "tpr",
        "fpr",
        "max_model_fpr",
    ]

    print("\n========== CALIBRATION ==========")

    calibration = strict[
        strict["phase"] == "calibration"
    ]

    print(
        calibration[columns].sort_values(
            "tpr",
            ascending=False,
        ).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== EVALUATION ==========")

    evaluation = strict[
        strict["phase"] == "evaluation"
    ]

    print(
        evaluation[columns].to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== MODEL EVALUATION ==========")

    model_eval = details[
        (details["condition"] == "B_all_models")
        & (details["phase"] == "evaluation")
    ]

    for target in TARGETS:
        print(f"\n{target}")

        print(
            model_eval[
                model_eval["family"] == target
            ].pivot(
                index="model_id",
                columns="ablation",
                values="alert_rate",
            ).to_string(
                float_format=lambda x: f"{x:.4f}",
            )
        )

    print("\n========== FINAL SUMMARY ==========")
    print("Estimators: 2")
    print("Ablation conditions: 9")
    print("Training runs: 18")
    print("External evaluation: not performed")
    print(
        f"Elapsed: "
        f"{time.perf_counter() - started:.3f}s"
    )
    print("ALL ABLATION CHECKS PASSED")


if __name__ == "__main__":
    main()
