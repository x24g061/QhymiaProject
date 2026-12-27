from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require

from .specialist_base_v3 import (
    split_dataset,
    calibrate_threshold,
)

from .discrimination_v3 import evaluate_threshold

from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
)

from .ml_optimization_v3 import build_candidates


TARGETS = ("HG_21", "RF_08")

BOT_MODELS = tuple(
    f"B{i:02d}" for i in range(1, 17)
)


def build_estimator(target):
    for name, _, _, estimator in build_candidates():
        if name == target:
            return estimator

    raise ValueError(
        f"Unknown estimator: {target}"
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
        feature for feature in features
        if feature.startswith("behavior__")
        and feature.removeprefix("behavior__")
        not in excluded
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

    records = []
    model_records = []

    started = time.perf_counter()

    print("[PASS] Dataset validation")
    print("Method: Leave-One-Bot-Model-Out")
    print("Estimators: 2")
    print("Excluded BOT models: 16")
    print("Total training runs: 32")

    for target in TARGETS:

        print(f"\n========== {target} ==========")

        for held_out in BOT_MODELS:

            run_started = time.perf_counter()

            # Completely exclude the held-out BOT
            # model from training and calibration.

            train = (
                split.reference
                & (models != held_out)
            )

            calibration = (
                split.calibration
                & (models != held_out)
            )

            evaluation = split.evaluation

            unknown = (
                evaluation
                & (models == held_out)
            )

            known = (
                evaluation
                & (y == 1)
                & (models != held_out)
            )

            normal = (
                evaluation & (y == 0)
            )

            require(
                train.sum() == 8750,
                "Invalid training count",
            )

            require(
                calibration.sum() == 4375,
                "Invalid calibration count",
            )

            require(
                unknown.sum() == 125,
                "Invalid unknown BOT count",
            )

            require(
                known.sum() == 1875,
                "Invalid known BOT count",
            )

            require(
                normal.sum() == 2500,
                "Invalid normal count",
            )

            require(
                not np.any(
                    train & (models == held_out)
                ),
                "Training leakage",
            )

            require(
                not np.any(
                    calibration & (models == held_out)
                ),
                "Calibration leakage",
            )

            estimator = build_estimator(target)

            estimator.fit(
                X[train],
                y[train],
            )

            scores = estimator.predict_proba(
                X
            )[:, 1]

            require(
                np.isfinite(scores).all(),
                "Invalid scores",
            )

            threshold = calibrate_threshold(
                scores,
                y,
                models,
                calibration,
                strict=True,
            )

            cal_metrics, _ = evaluate_threshold(
                scores[calibration],
                y[calibration],
                models[calibration],
                threshold,
            )

            require(
                cal_metrics["fp"] == 0,
                "Calibration false positives",
            )

            predicted = (
                np.isfinite(scores)
                & (scores >= threshold)
            )

            unknown_tp = int(
                (predicted & unknown).sum()
            )

            known_tp = int(
                (predicted & known).sum()
            )

            normal_fp = int(
                (predicted & normal).sum()
            )

            metrics, details = evaluate_threshold(
                scores[evaluation],
                y[evaluation],
                models[evaluation],
                threshold,
            )

            require(
                metrics["tp"] == unknown_tp + known_tp,
                "BOT count mismatch",
            )

            require(
                metrics["fp"] == normal_fp,
                "Normal count mismatch",
            )

            elapsed = (
                time.perf_counter() - run_started
            )

            records.append({
                "detector": target,
                "held_out": held_out,
                "training_players": int(train.sum()),
                "calibration_players": int(
                    calibration.sum()
                ),
                "unknown_players": int(unknown.sum()),
                "unknown_tp": unknown_tp,
                "unknown_tpr": (
                    unknown_tp / unknown.sum()
                ),
                "known_tp": known_tp,
                "known_tpr": (
                    known_tp / known.sum()
                ),
                "normal_fp": normal_fp,
                "normal_fpr": (
                    normal_fp / normal.sum()
                ),
                "max_model_fpr": (
                    metrics["max_model_fpr"]
                ),
                "threshold": (
                    float(threshold)
                    if np.isfinite(threshold)
                    else None
                ),
                "threshold_mode": (
                    metrics["threshold_mode"]
                ),
                "elapsed_seconds": elapsed,
            })

            for detail in details:
                model_records.append({
                    "detector": target,
                    "held_out": held_out,
                    **detail,
                })

            print(
                f"[PASS] {held_out} "
                f"unknown={unknown_tp / 125:.2%} "
                f"known={known_tp / 1875:.2%} "
                f"FP={normal_fp} "
                f"FPR={normal_fp / 2500:.4%} "
                f"time={elapsed:.2f}s",
                flush=True,
            )

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 32,
        "Invalid result count",
    )

    require(
        len(details) == 1152,
        "Invalid model result count",
    )

    require(
        not results.duplicated(
            ["detector", "held_out"]
        ).any(),
        "Duplicate evaluation",
    )

    results.to_csv(
        output / "unknown_bot_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "unknown_bot_model_details.csv",
        index=False,
    )

    print("\n========== UNKNOWN BOT TPR ==========")

    print(
        results.pivot(
            index="held_out",
            columns="detector",
            values="unknown_tpr",
        ).to_string(
            float_format=lambda x: f"{x:.4f}",
        )
    )

    print("\n========== NORMAL FPR ==========")

    print(
        results.pivot(
            index="held_out",
            columns="detector",
            values="normal_fpr",
        ).to_string(
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== SUMMARY ==========")

    for target in TARGETS:

        rows = results[
            results["detector"] == target
        ]

        identifiable = rows[
            ~rows["held_out"].isin(
                ["B07", "B16"]
            )
        ]

        print(f"\n{target}")

        print(
            "Mean unknown TPR: "
            f"{rows['unknown_tpr'].mean():.4%}"
        )

        print(
            "Mean unknown TPR excluding exact mimics: "
            f"{identifiable['unknown_tpr'].mean():.4%}"
        )

        print(
            "Mean known TPR: "
            f"{rows['known_tpr'].mean():.4%}"
        )

        print(
            "Mean normal FPR: "
            f"{rows['normal_fpr'].mean():.4%}"
        )

        print(
            "Worst normal FPR: "
            f"{rows['normal_fpr'].max():.4%}"
        )

        print(
            "Worst model FPR: "
            f"{rows['max_model_fpr'].max():.4%}"
        )

        print(
            "Zero-FP runs: "
            f"{(rows['normal_fp'] == 0).sum()}/16"
        )

        print(
            "Runs below 0.1% global FPR: "
            f"{(rows['normal_fpr'] < .001).sum()}/16"
        )

        print(
            "Runs below 0.1% model FPR: "
            f"{(rows['max_model_fpr'] < .001).sum()}/16"
        )

    elapsed = time.perf_counter() - started

    print("\n========== FINAL SUMMARY ==========")
    print("Training runs: 32")
    print("Held-out BOT models: 16")
    print("Training leakage: none detected")
    print("Calibration leakage: none detected")
    print("External dataset: not used")
    print(f"Elapsed: {elapsed:.3f}s")
    print("ALL UNKNOWN BOT CHECKS PASSED")


if __name__ == "__main__":
    main()
