from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require
from .specialist_base_v3 import (
    split_dataset,
    calibrate_threshold,
)
from .discrimination_v3 import evaluate_threshold


BASELINES = ("HG_21", "RF_08")


def load_scores(path, frame, membership):
    scores = pd.read_csv(path)

    require(
        scores["task_id"].is_unique,
        "Duplicate task IDs",
    )

    require(
        len(scores) == len(frame),
        "Score count mismatch",
    )

    scores = scores.set_index("task_id").loc[
        frame["task_id"]
    ].reset_index()

    require(
        np.array_equal(
            scores["split"].to_numpy(),
            membership,
        ),
        "Split mismatch",
    )

    return scores


def make_mask(scores, y, models, calibration):
    require(
        not np.isinf(scores).any(),
        "Infinite scores",
    )

    threshold = calibrate_threshold(
        scores,
        y,
        models,
        calibration,
        strict=True,
    )

    mask = (
        np.isfinite(scores)
        & (scores >= threshold)
    )

    require(
        not np.any(
            mask & calibration & (y == 0)
        ),
        "Calibration false positive",
    )

    return mask


def compare(base, extra, y, models, subset):
    combined = base | extra

    bot = subset & (y == 1)
    normal = subset & (y == 0)

    base_tp = int(np.sum(base & bot))
    extra_tp = int(np.sum(extra & bot))

    overlap = int(np.sum(
        base & extra & bot
    ))

    added_tp = int(np.sum(
        ~base & extra & bot
    ))

    added_fp = int(np.sum(
        ~base & extra & normal
    ))

    metrics, details = evaluate_threshold(
        combined[subset].astype(float),
        y[subset],
        models[subset],
        0.5,
    )

    require(
        metrics["tp"] == base_tp + added_tp,
        "TP conservation failure",
    )

    require(
        extra_tp == overlap + added_tp,
        "Overlap conservation failure",
    )

    require(
        metrics["fp"] ==
        int(np.sum(base & normal)) + added_fp,
        "FP conservation failure",
    )

    return {
        **metrics,
        "base_tp": base_tp,
        "extra_tp": extra_tp,
        "overlap_tp": overlap,
        "added_tp": added_tp,
        "added_fp": added_fp,
        "gain": added_tp / int(bot.sum()),
    }, details


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--supervised", required=True)
    parser.add_argument("--unsupervised", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, _, _ = load_dataset(args.dataset)
    split = split_dataset(frame)

    y = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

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

    supervised = load_scores(
        args.supervised, frame, membership
    )

    unsupervised = load_scores(
        args.unsupervised, frame, membership
    )

    candidates = [
        name for name in unsupervised.columns
        if name.startswith("U0")
    ]

    require(
        len(candidates) == 15,
        "Unexpected candidate count",
    )

    masks = {}

    for name in BASELINES:
        masks[name] = make_mask(
            supervised[name].to_numpy(dtype=float),
            y, models, split.calibration,
        )

    for name in candidates:
        masks[name] = make_mask(
            unsupervised[name].to_numpy(dtype=float),
            y, models, split.calibration,
        )

    print("[PASS] Score alignment")
    print("[PASS] Split validation")
    print("[PASS] Threshold calibration")

    records = []
    model_records = []

    for baseline in BASELINES:
        for candidate in candidates:
            for phase, subset in (
                ("calibration", split.calibration),
                ("evaluation", split.evaluation),
            ):
                result, details = compare(
                    masks[baseline],
                    masks[candidate],
                    y,
                    models,
                    subset,
                )

                records.append({
                    "baseline": baseline,
                    "candidate": candidate,
                    "phase": phase,
                    **result,
                })

                for row in details:
                    model_records.append({
                        "baseline": baseline,
                        "candidate": candidate,
                        "phase": phase,
                        **row,
                    })

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 60,
        "Invalid result count",
    )

    require(
        len(details) == 2160,
        "Invalid model detail count",
    )

    calibration = results[
        results["phase"] == "calibration"
    ]

    require(
        (calibration["fp"] == 0).all(),
        "Unexpected calibration FP",
    )

    evaluation = results[
        results["phase"] == "evaluation"
    ]

    results.to_csv(
        output / "complement_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "complement_model_details.csv",
        index=False,
    )

    columns = [
        "baseline",
        "candidate",
        "base_tp",
        "extra_tp",
        "overlap_tp",
        "added_tp",
        "added_fp",
        "tp",
        "fp",
        "tpr",
        "fpr",
        "gain",
    ]

    print("\n========== CALIBRATION ==========")

    print(
        calibration[columns].sort_values(
            ["baseline", "added_tp", "candidate"],
            ascending=[True, False, True],
        ).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== EVALUATION ==========")

    print(
        evaluation[columns].sort_values(
            ["baseline", "candidate"]
        ).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== SELECTED CANDIDATES ==========")

    for baseline in BASELINES:
        ranked = calibration[
            calibration["baseline"] == baseline
        ].sort_values(
            ["added_tp", "candidate"],
            ascending=[False, True],
        )

        winner = ranked.iloc[0]["candidate"]

        selected = evaluation[
            (evaluation["baseline"] == baseline)
            & (evaluation["candidate"] == winner)
        ]

        print(f"\n{baseline} + {winner}")

        print(
            selected[columns].to_string(
                index=False,
                float_format=lambda x: f"{x:.6f}",
            )
        )

        print("\nAdditional detection by model:")

        base = masks[baseline]
        extra = masks[winner]

        for model_id in sorted(set(models)):
            subset = (
                split.evaluation
                & (models == model_id)
            )

            added = int(np.sum(
                ~base & extra & subset
            ))

            print(
                f"{model_id}: "
                f"additional alerts={added}"
            )

    print("\n========== FINAL SUMMARY ==========")
    print("Baseline detectors: 2")
    print("Auxiliary detectors: 15")
    print("Combinations: 30")
    print("Training runs: 0")
    print("External evaluation: not performed")
    print("ALL COMPLEMENT CHECKS PASSED")


if __name__ == "__main__":
    main()
