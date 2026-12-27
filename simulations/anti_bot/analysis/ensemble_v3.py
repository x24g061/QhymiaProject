from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require

from .specialist_base_v3 import (
    split_dataset,
    evaluate_specialist,
)


def build_candidates(rf, et, hg):
    matrix = np.column_stack([rf, et, hg])

    return {
        "E01_RF_HG_MEAN": (rf + hg) / 2,

        "E02_ALL_MEAN": matrix.mean(axis=1),

        "E03_HG_WEIGHTED": (
            rf * 0.25
            + et * 0.15
            + hg * 0.60
        ),

        "E04_MAX": matrix.max(axis=1),

        "E05_MIN": matrix.min(axis=1),

        "E06_MEDIAN": np.median(
            matrix, axis=1
        ),

        "E07_RF_HG_GEOMETRIC": np.sqrt(
            rf * hg
        ),

        "E08_ALL_GEOMETRIC": np.cbrt(
            rf * et * hg
        ),
    }


def check_logic():
    rf = np.array([0.2, 0.8])
    et = np.array([0.4, 0.6])
    hg = np.array([0.6, 1.0])

    candidates = build_candidates(
        rf, et, hg
    )

    require(
        len(candidates) == 8,
        "Candidate count mismatch",
    )

    require(
        np.allclose(
            candidates["E02_ALL_MEAN"],
            [0.4, 0.8],
        ),
        "Mean calculation failed",
    )

    require(
        np.allclose(
            candidates["E04_MAX"],
            [0.6, 1.0],
        ),
        "Maximum calculation failed",
    )

    require(
        np.allclose(
            candidates["E05_MIN"],
            [0.2, 0.6],
        ),
        "Minimum calculation failed",
    )

    require(
        np.allclose(
            candidates["E06_MEDIAN"],
            [0.4, 0.8],
        ),
        "Median calculation failed",
    )

    for name, scores in candidates.items():
        require(
            ((scores >= 0)
             & (scores <= 1)).all(),
            f"Invalid score: {name}",
        )

    print("[PASS] Ensemble calculations")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--scores", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    check_logic()

    frame, _, _ = load_dataset(
        args.dataset
    )

    split = split_dataset(frame)

    labels = frame["is_bot"].to_numpy(
        dtype=int
    )

    models = frame["model_id"].to_numpy()

    scores = pd.read_csv(args.scores)

    require(
        len(scores) == len(frame),
        "Score row count mismatch",
    )

    require(
        scores["task_id"].is_unique,
        "Duplicate score task IDs",
    )

    require(
        set(scores["task_id"])
        == set(frame["task_id"]),
        "Task ID mismatch",
    )

    scores = (
        scores.set_index("task_id")
        .loc[frame["task_id"].to_numpy()]
        .reset_index()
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

    require(
        np.array_equal(
            scores["split"].to_numpy(),
            membership,
        ),
        "Dataset split mismatch",
    )

    print("[PASS] Score alignment")
    print("[PASS] Dataset split consistency")

    base_names = [
        "M02_RANDOM_FOREST",
        "M03_EXTRA_TREES",
        "M04_HIST_GRADIENT",
    ]

    base = {
        name: scores[name].to_numpy(
            dtype=float
        )
        for name in base_names
    }

    for name, values in base.items():
        require(
            np.isfinite(values).all(),
            f"Invalid base scores: {name}",
        )

        require(
            ((values >= 0)
             & (values <= 1)).all(),
            f"Invalid base range: {name}",
        )

    candidates = {
        **base,
        **build_candidates(
            base["M02_RANDOM_FOREST"],
            base["M03_EXTRA_TREES"],
            base["M04_HIST_GRADIENT"],
        ),
    }

    records = []
    model_records = []

    for name, values in candidates.items():

        result, details = evaluate_specialist(
            name,
            values,
            labels,
            models,
            split,
        )

        records.extend(result)
        model_records.extend(details)

        print(f"[PASS] {name}")

    results = pd.DataFrame(records)

    details = pd.DataFrame(
        model_records
    )

    require(
        len(results) == 44,
        "Result count mismatch",
    )

    require(
        len(details) == 1584,
        "Model result count mismatch",
    )

    results.to_csv(
        output / "ensemble_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "ensemble_model_comparison.csv",
        index=False,
    )

    pd.DataFrame({
        "task_id": frame["task_id"],
        "split": membership,
        **candidates,
    }).to_csv(
        output / "ensemble_scores.csv",
        index=False,
    )

    columns = [
        "detector",
        "condition",
        "tp",
        "fp",
        "tpr",
        "fpr",
        "max_model_fpr",
    ]

    calibration = results[
        results["phase"] == "calibration"
    ]

    evaluation = results[
        results["phase"] == "evaluation"
    ]

    print("\n========== CALIBRATION ==========")

    print(
        calibration[columns].sort_values(
            ["condition", "tpr"],
            ascending=[True, False],
        ).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== EVALUATION ==========")

    print(
        evaluation[columns].sort_values(
            ["condition", "tpr"],
            ascending=[True, False],
        ).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== CALIBRATION WINNERS ==========")

    for condition in (
        "A_global",
        "B_all_models",
    ):
        ranked = calibration[
            calibration["condition"]
            == condition
        ].sort_values(
            ["tpr", "fp", "detector"],
            ascending=[False, True, True],
        )

        winner = ranked.iloc[0]["detector"]

        print(f"\n{condition}: {winner}")

        print(
            evaluation[
                (evaluation["condition"]
                 == condition)
                & (evaluation["detector"]
                   == winner)
            ][columns].to_string(
                index=False,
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
    print("Base models: 3")
    print("Ensemble candidates: 8")
    print("Total candidates: 11")
    print("Model retraining: not performed")
    print("Dataset: development")
    print("External evaluation: not performed")
    print("ALL ENSEMBLE CHECKS PASSED")


if __name__ == "__main__":
    main()
