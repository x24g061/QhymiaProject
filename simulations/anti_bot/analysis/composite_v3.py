from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import (
    load_dataset,
    require,
    EXPECTED_MODELS,
)

from .discrimination_v3 import (
    threshold_for_budget,
    strict_budget,
    evaluate_threshold,
)

from .complementarity_v3 import build_masks

from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
    REDUNDANCY_CLUSTERS,
    validate_groups,
)


def anomaly_score(values, normal_mask):
    values = np.asarray(values, dtype=float)

    reference = np.sort(
        values[normal_mask & np.isfinite(values)]
    )

    result = np.full(len(values), np.nan)

    if len(reference) < 100:
        return result

    valid = np.isfinite(values)
    observed = values[valid]

    left = np.searchsorted(
        reference, observed, side="left"
    )

    right = np.searchsorted(
        reference, observed, side="right"
    )

    lower_tail = right / len(reference)
    upper_tail = 1 - left / len(reference)

    percentile = 1 - np.minimum(
        lower_tail, upper_tail
    )

    result[valid] = np.clip(
        (percentile - 0.90) * 1000,
        0,
        100,
    )

    return result


def observed_max(arrays):
    matrix = np.column_stack(arrays)

    valid = np.isfinite(matrix).any(axis=1)

    result = np.full(len(matrix), np.nan)

    result[valid] = np.max(
        np.where(
            np.isfinite(matrix[valid]),
            matrix[valid],
            -np.inf,
        ),
        axis=1,
    )

    return result


def top_k_mean(matrix, k):
    matrix = np.asarray(matrix, dtype=float)

    valid = np.isfinite(matrix).sum(axis=1)

    ordered = np.sort(
        np.where(
            np.isfinite(matrix),
            matrix,
            -np.inf,
        ),
        axis=1,
    )

    result = np.full(len(matrix), np.nan)

    eligible = valid >= k

    result[eligible] = (
        ordered[eligible, -k:].mean(axis=1)
    )

    return result


def build_group_scores(scores):
    adjusted = dict(scores)

    for cluster in REDUNDANCY_CLUSTERS:
        members = [
            feature for feature in cluster
            if feature in adjusted
        ]

        if len(members) < 2:
            continue

        representative = members[0]

        adjusted[representative] = observed_max(
            [adjusted[name] for name in members]
        )

        for name in members[1:]:
            del adjusted[name]

    group_scores = {}

    for group, members in FEATURE_GROUPS.items():
        if group in CONTEXT_ONLY_GROUPS:
            continue

        arrays = [
            adjusted[name]
            for name in members
            if name in adjusted
        ]

        if arrays:
            group_scores[group] = observed_max(
                arrays
            )

    return group_scores


def evaluate_candidate(
    name, scores, labels, models
):
    normal = labels == 0

    global_threshold = threshold_for_budget(
        scores[normal],
        strict_budget(int(normal.sum())),
    )

    strict_threshold = max(
        global_threshold,
        *[
            threshold_for_budget(
                scores[models == model],
                strict_budget(
                    int((models == model).sum())
                ),
            )
            for model, label in EXPECTED_MODELS.items()
            if label == 0
        ],
    )

    records = []
    model_records = []

    for condition, threshold in (
        ("A_global", global_threshold),
        ("B_all_models", strict_threshold),
    ):
        metrics, details = evaluate_threshold(
            scores,
            labels,
            models,
            threshold,
        )

        require(
            metrics["fpr"] < 0.001,
            "Global FPR constraint failed",
        )

        if condition == "B_all_models":
            require(
                metrics["fp"] == 0,
                "Model FPR constraint failed",
            )

        records.append({
            "detector": name,
            "condition": condition,
            "coverage": float(
                np.isfinite(scores).mean()
            ),
            **metrics,
        })

        for detail in details:
            model_records.append({
                "detector": name,
                "condition": condition,
                **detail,
            })

    return records, model_records


def check_score_logic():
    values = np.arange(100, dtype=float)

    reference = np.ones(100, dtype=bool)

    scores = anomaly_score(values, reference)

    require(
        scores[50] == 0,
        "Central value score failed",
    )

    require(
        scores[0] > scores[10],
        "Lower tail score failed",
    )

    require(
        scores[-1] > scores[-10],
        "Upper tail score failed",
    )

    missing = anomaly_score(
        np.full(100, np.nan),
        reference,
    )

    require(
        np.isnan(missing).all(),
        "Missing score failed",
    )

    matrix = np.array([
        [10., 30., np.nan],
        [np.nan, np.nan, np.nan],
        [100., 50., 0.],
    ])

    combined = top_k_mean(matrix, 2)

    require(
        combined[0] == 20,
        "Top-k score failed",
    )

    require(
        np.isnan(combined[1]),
        "Missing group handling failed",
    )

    require(
        combined[2] == 75,
        "Top-k ordering failed",
    )

    print("[PASS] Two-sided anomaly scores")
    print("[PASS] Missing value handling")
    print("[PASS] Top-k aggregation")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    check_score_logic()

    frame, features, _ = load_dataset(args.dataset)

    features = [
        feature for feature in features
        if feature.startswith("behavior__")
    ]

    names = [
        feature.removeprefix("behavior__")
        for feature in features
    ]

    validate_groups(names)

    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    normal = labels == 0
    bot = labels == 1

    masks, _ = build_masks(frame, features)

    full_union = np.logical_or.reduce(
        list(masks.values())
    )

    baseline_tp = int((full_union & bot).sum())
    baseline_fp = int((full_union & normal).sum())

    require(
        baseline_tp == 4724,
        "Baseline detection mismatch",
    )

    require(
        baseline_fp == 0,
        "Baseline false positive mismatch",
    )

    print("[PASS] C01 baseline reproduced")

    eligible = [
        name
        for group, members in FEATURE_GROUPS.items()
        if group not in CONTEXT_ONLY_GROUPS
        for name in members
    ]

    votes = np.column_stack([
        masks[name] for name in eligible
    ]).sum(axis=1)

    group_votes = np.column_stack([
        np.logical_or.reduce([
            masks[name] for name in members
        ])
        for group, members in FEATURE_GROUPS.items()
        if group not in CONTEXT_ONLY_GROUPS
    ]).sum(axis=1)

    scores = {
        name: anomaly_score(
            frame[f"behavior__{name}"].to_numpy(
                dtype=float
            ),
            normal,
        )
        for name in eligible
    }

    groups = build_group_scores(scores)

    matrix = np.column_stack(
        list(groups.values())
    )

    candidates = {
        "C01_OR_all": full_union.astype(float),

        "C01_OR_no_composition": (
            votes > 0
        ).astype(float),

        "C02_AND_2": (
            votes >= 2
        ).astype(float),

        "C02_AND_3": (
            votes >= 3
        ).astype(float),

        "C03_GROUP_2": (
            group_votes >= 2
        ).astype(float),

        "C03_GROUP_3": (
            group_votes >= 3
        ).astype(float),

        "C04_TOP_1": top_k_mean(matrix, 1),
        "C04_TOP_2": top_k_mean(matrix, 2),
        "C04_TOP_3": top_k_mean(matrix, 3),
        "C04_TOP_4": top_k_mean(matrix, 4),
    }

    records = []
    model_records = []

    for name, candidate in candidates.items():
        metrics, details = evaluate_candidate(
            name,
            candidate,
            labels,
            models,
        )

        records.extend(metrics)
        model_records.extend(details)

        print(f"[PASS] {name}")

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 20,
        "Result count mismatch",
    )

    require(
        len(details) == 720,
        "Model result count mismatch",
    )

    results.to_csv(
        output / "composite_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "composite_model_comparison.csv",
        index=False,
    )

    columns = [
        "detector",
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
        ranked = results[
            results["condition"] == condition
        ].sort_values(
            "tpr",
            ascending=False,
        )

        print(
            f"\n========== {condition} =========="
        )

        print(
            ranked[columns].to_string(
                index=False,
                float_format=lambda x: f"{x:.6f}",
            )
        )

    print("\n========== MODEL COMPARISON ==========")

    strict = details[
        details["condition"] == "B_all_models"
    ]

    print(
        strict.pivot(
            index="model_id",
            columns="detector",
            values="alert_rate",
        ).to_string(
            float_format=lambda x: f"{x:.4f}"
        )
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {len(frame):,}")
    print(f"Features: {len(names)}")
    print(f"Eligible features: {len(eligible)}")
    print(f"Score groups: {len(groups)}")
    print(f"Candidates: {len(candidates)}")
    print(f"Baseline TP: {baseline_tp}")
    print(f"Baseline FP: {baseline_fp}")
    print("Dataset split: development")
    print("Independent evaluation: not performed")
    print("ALL COMPOSITE CHECKS PASSED")


if __name__ == "__main__":
    main()
