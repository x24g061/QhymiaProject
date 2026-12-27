from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import (
    load_dataset,
    require,
)

from .specialist_base_v3 import (
    MIN_OPERATIONS,
    split_dataset,
    read_context,
    read_feature,
    sampled_feature,
    reference_score,
    contextual_reference_score,
    aggregate_scores,
    evaluate_specialist,
)


def combine_contexts(*arrays):
    return np.array([
        "|".join(parts)
        for parts in zip(*arrays)
    ])


def build_contexts(frame, action):
    debug = read_context(frame, "debug_days")
    beginner = read_context(frame, "beginner_days")

    share = read_feature(
        frame,
        f"{action}_share",
    )

    debug_group = np.where(
        ~np.isfinite(debug),
        "unknown",
        np.where(debug > 0, "debug", "normal"),
    )

    beginner_group = np.where(
        ~np.isfinite(beginner),
        "unknown",
        np.where(
            beginner > 0,
            "beginner",
            "ordinary",
        ),
    )

    usage_group = np.where(
        ~np.isfinite(share),
        "unknown",
        np.where(
            share >= 0.70,
            "specialized",
            np.where(
                share >= 0.30,
                "frequent",
                "occasional",
            ),
        ),
    )

    return {
        "02_DEBUG": debug_group,
        "03_BEGINNER": beginner_group,
        "04_USAGE": usage_group,
        "05_ALL": combine_contexts(
            debug_group,
            beginner_group,
            usage_group,
        ),
    }


def build_values(frame, action):
    operations = read_context(
        frame,
        f"{action}_operations",
    )

    eligible = (
        np.isfinite(operations)
        & (operations >= MIN_OPERATIONS)
    )

    values = {}

    for metric in ("01", "03", "04", "06"):
        for stat in ("mean", "cv"):
            name = f"t{metric}_{action}_{stat}"

            values[name] = sampled_feature(
                frame,
                name,
                f"t{metric}_{action}_samples",
                eligible,
            )

    return values, eligible


def build_metric_scores(scores, action):
    groups = []

    for metric in ("01", "03", "04", "06"):
        groups.append(
            aggregate_scores([
                scores[f"t{metric}_{action}_mean"],
                scores[f"t{metric}_{action}_cv"],
            ])
        )

    return groups


def check_logic():
    values = np.arange(300, dtype=float)

    reference = np.zeros(300, dtype=bool)
    reference[:200] = True

    scores = reference_score(values, reference)

    require(
        scores[100] < scores[299],
        "Tail score failed",
    )

    modified = values.copy()
    modified[250] = 1000000

    changed = reference_score(
        modified,
        reference,
    )

    require(
        np.array_equal(
            scores[:200],
            changed[:200],
        ),
        "Evaluation leaked into reference",
    )

    missing = reference_score(
        np.full(300, np.nan),
        reference,
    )

    require(
        np.isnan(missing).all(),
        "Missing reference failed",
    )

    combined = aggregate_scores([
        np.array([10., np.nan, 30.]),
        np.array([20., np.nan, np.nan]),
    ], k=2)

    require(combined[0] == 15, "Aggregation failed")

    require(
        np.isnan(combined[1:]).all(),
        "Insufficient groups failed",
    )

    print("[PASS] Reference isolation")
    print("[PASS] Missing value handling")
    print("[PASS] Score aggregation")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)

    parser.add_argument(
        "--action",
        choices=("exploration", "arena"),
        default="exploration",
    )

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    check_logic()

    frame, _, _ = load_dataset(args.dataset)

    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    split = split_dataset(frame)

    reference = split.reference & (labels == 0)

    require(
        reference.sum() == 5000,
        "Invalid normal reference count",
    )

    print("[PASS] Stratified dataset split")

    action = args.action

    detector = (
        "D01" if action == "exploration"
        else "D02"
    )

    values, eligible = build_values(frame, action)

    contexts = build_contexts(frame, action)

    pooled = {
        name: reference_score(value, reference)
        for name, value in values.items()
    }

    candidates = {
        f"{detector}_01_POOLED": aggregate_scores(
            build_metric_scores(pooled, action)
        )
    }

    fallback_records = []
    contextual_all = None

    for strategy, cohort in contexts.items():
        scores = {}

        for name, value in values.items():
            score, fallback = contextual_reference_score(
                value,
                reference,
                cohort,
            )

            scores[name] = score

            fallback_records.append({
                "strategy": strategy,
                "feature": name,
                "fallback_count": fallback,
                "valid_count": int(
                    np.isfinite(value).sum()
                ),
            })

        metric_scores = build_metric_scores(
            scores,
            action,
        )

        candidates[
            f"{detector}_{strategy}"
        ] = aggregate_scores(metric_scores)

        if strategy == "05_ALL":
            contextual_all = metric_scores

    require(
        contextual_all is not None,
        "Missing contextual scores",
    )

    candidates[
        f"{detector}_06_TOP_2"
    ] = aggregate_scores(
        contextual_all,
        k=2,
    )

    records = []
    model_records = []

    for name, scores in candidates.items():
        require(
            np.isnan(scores[~eligible]).all(),
            "Ineligible player was scored",
        )

        finite = scores[np.isfinite(scores)]

        require(
            ((finite >= 0) & (finite <= 100)).all(),
            "Invalid score range",
        )

        result, details = evaluate_specialist(
            name,
            scores,
            labels,
            models,
            split,
        )

        records.extend(result)
        model_records.extend(details)

        print(f"[PASS] {name}")

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 24,
        "Invalid result count",
    )

    require(
        len(details) == 864,
        "Invalid model result count",
    )

    results.to_csv(
        output / f"{detector}_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / f"{detector}_model_comparison.csv",
        index=False,
    )

    pd.DataFrame(fallback_records).to_csv(
        output / f"{detector}_fallback.csv",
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

    score_frame = pd.DataFrame({
        "task_id": frame["task_id"],
        "split": membership,
        **candidates,
    })

    score_frame.to_csv(
        output / f"{detector}_scores.csv",
        index=False,
    )

    columns = [
        "detector",
        "phase",
        "coverage",
        "tp",
        "fp",
        "tpr",
        "fpr",
        "max_model_fpr",
        "threshold",
    ]

    for condition in (
        "A_global",
        "B_all_models",
    ):
        print(f"\n========== {condition} ==========")

        print(
            results[
                results["condition"] == condition
            ][columns].to_string(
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
    print(f"Detector: {detector}")
    print(f"Action: {action}")
    print(f"Players: {len(frame):,}")
    print(f"Eligible players: {eligible.sum():,}")
    print(f"Features: {len(values)}")
    print(f"Candidates: {len(candidates)}")
    print("Reference players: 9000")
    print("Reference normals: 5000")
    print("Calibration players: 4500")
    print("Evaluation players: 4500")
    print("Dataset: development")
    print("External evaluation: not performed")
    print("ALL SPECIALIST CHECKS PASSED")


if __name__ == "__main__":
    main()
