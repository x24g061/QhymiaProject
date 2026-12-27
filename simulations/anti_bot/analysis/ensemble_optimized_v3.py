from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require

from .specialist_base_v3 import (
    split_dataset,
    evaluate_specialist,
    calibrate_threshold,
)

from .discrimination_v3 import evaluate_threshold


def build_candidates(rf, hg, rf_base, hg_base):
    harmonic = np.divide(
        2 * rf * hg,
        rf + hg,
        out=np.zeros_like(rf),
        where=(rf + hg) > 0,
    )

    return {
        "RF_08": rf,
        "HG_21": hg,

        "E09_MEAN": (rf + hg) / 2,
        "E10_RF70": rf * .7 + hg * .3,
        "E11_HG70": rf * .3 + hg * .7,
        "E12_RF90": rf * .9 + hg * .1,
        "E13_HG90": rf * .1 + hg * .9,

        "E14_MAX": np.maximum(rf, hg),
        "E15_MIN": np.minimum(rf, hg),
        "E16_GEOMETRIC": np.sqrt(rf * hg),
        "E17_HARMONIC": harmonic,

        "E18_ALL_MEAN": (
            rf + hg + rf_base + hg_base
        ) / 4,
    }


def check_logic():
    rf = np.array([0., .2, .8, 1.])
    hg = np.array([0., .6, .4, 1.])

    result = build_candidates(
        rf, hg, rf, hg
    )

    require(
        len(result) == 12,
        "Candidate count mismatch",
    )

    require(
        np.allclose(
            result["E09_MEAN"],
            [0., .4, .6, 1.],
        ),
        "Mean mismatch",
    )

    require(
        np.allclose(
            result["E17_HARMONIC"],
            [0., .3, 8 / 15, 1.],
        ),
        "Harmonic mean mismatch",
    )

    for name, values in result.items():
        require(
            np.isfinite(values).all(),
            f"Nonfinite scores: {name}",
        )

        require(
            ((values >= 0)
             & (values <= 1)).all(),
            f"Invalid range: {name}",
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

    frame, _, _ = load_dataset(args.dataset)

    split = split_dataset(frame)

    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    scores = pd.read_csv(args.scores)

    require(
        len(scores) == len(frame),
        "Score count mismatch",
    )

    require(
        scores["task_id"].is_unique,
        "Duplicate task IDs",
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
        "Split mismatch",
    )

    print("[PASS] Score alignment")
    print("[PASS] Split consistency")

    base = {}

    for name in (
        "RF_08",
        "HG_21",
        "RF_BASE",
        "HG_BASE",
    ):
        values = scores[name].to_numpy(
            dtype=float
        )

        require(
            np.isfinite(values).all(),
            f"Invalid scores: {name}",
        )

        require(
            ((values >= 0)
             & (values <= 1)).all(),
            f"Invalid score range: {name}",
        )

        base[name] = values

    candidates = build_candidates(
        base["RF_08"],
        base["HG_21"],
        base["RF_BASE"],
        base["HG_BASE"],
    )

    calibration = split.calibration

    calibration_records = []

    for name, values in candidates.items():

        threshold = calibrate_threshold(
            values,
            labels,
            models,
            calibration,
            strict=True,
        )

        metrics, details = evaluate_threshold(
            values[calibration],
            labels[calibration],
            models[calibration],
            threshold,
        )

        require(
            metrics["fp"] == 0,
            f"Calibration FP: {name}",
        )

        bot_rates = {
            row["model_id"]: row["alert_rate"]
            for row in details
            if row["is_bot"] == 1
        }

        calibration_records.append({
            "detector": name,
            "b02_tpr": bot_rates["B02"],
            "b03_tpr": bot_rates["B03"],
            "weak_bot_mean": (
                bot_rates["B02"]
                + bot_rates["B03"]
            ) / 2,
            **metrics,
        })

        print(f"[PASS] Calibration: {name}")

    ranked = pd.DataFrame(
        calibration_records
    ).sort_values(
        ["tpr", "weak_bot_mean", "detector"],
        ascending=[False, False, True],
    )

    winner = ranked.iloc[0]["detector"]

    ensemble_winner = ranked[
        ranked["detector"].str.startswith("E")
    ].iloc[0]["detector"]

    print("\n========== CALIBRATION ==========")

    print(
        ranked[[
            "detector",
            "tp",
            "fp",
            "tpr",
            "b02_tpr",
            "b03_tpr",
        ]].to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print(f"\nOverall winner: {winner}")
    print(f"Ensemble winner: {ensemble_winner}")

    # Freeze candidate selection before evaluation.
    finalists = {
        "RF_08",
        "HG_21",
        winner,
        ensemble_winner,
    }

    records = []
    model_records = []

    for name in sorted(finalists):

        result, details = evaluate_specialist(
            name,
            candidates[name],
            labels,
            models,
            split,
        )

        strict_calibration = next(
            row for row in result
            if row["condition"] == "B_all_models"
            and row["phase"] == "calibration"
        )

        original = ranked[
            ranked["detector"] == name
        ].iloc[0]

        require(
            strict_calibration["tp"] == original["tp"]
            and strict_calibration["fp"] == original["fp"],
            f"Calibration mismatch: {name}",
        )

        records.extend(result)
        model_records.extend(details)

        print(f"[PASS] Evaluation: {name}")

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == len(finalists) * 4,
        "Result count mismatch",
    )

    require(
        len(details) == len(finalists) * 144,
        "Model result count mismatch",
    )

    ranked.to_csv(
        output / "optimized_ensemble_calibration.csv",
        index=False,
    )

    results.to_csv(
        output / "optimized_ensemble_evaluation.csv",
        index=False,
    )

    details.to_csv(
        output / "optimized_ensemble_models.csv",
        index=False,
    )

    pd.DataFrame({
        "task_id": frame["task_id"],
        "split": membership,
        **candidates,
    }).to_csv(
        output / "optimized_ensemble_scores.csv",
        index=False,
    )

    evaluation = results[
        results["phase"] == "evaluation"
    ]

    print("\n========== FINAL EVALUATION ==========")

    print(
        evaluation[[
            "detector",
            "condition",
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
    print("Optimized base models: 2")
    print("New ensembles: 10")
    print("Total candidates: 12")
    print(f"Finalists: {len(finalists)}")
    print(f"Calibration winner: {winner}")
    print(f"Ensemble winner: {ensemble_winner}")
    print("Model retraining: not performed")
    print("External evaluation: not performed")
    print("ALL OPTIMIZED ENSEMBLE CHECKS PASSED")


if __name__ == "__main__":
    main()
