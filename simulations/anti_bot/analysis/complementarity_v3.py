from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import (
    load_dataset,
    require,
    EXPECTED_MODELS,
)

from .discrimination_v3 import (
    analyze_feature,
    evaluate_threshold,
)


def restore_threshold(row):
    mode = row["threshold_mode"]

    if mode == "all_valid":
        return -np.inf

    if mode == "no_alert":
        return np.inf

    require(mode == "finite", "Unknown threshold mode")

    return float(row["threshold"])


def build_masks(frame, features):
    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    normal = labels == 0
    bot = labels == 1

    masks = {}
    records = []

    for feature in features:
        results, _ = analyze_feature(frame, feature)

        candidates = [
            row for row in results
            if row["condition"] == "B_all_models"
        ]

        best = max(
            candidates,
            key=lambda row: (
                row["tpr"],
                row["roc_auc_valid"]
                if row["roc_auc_valid"] is not None
                else -1,
            ),
        )

        name = best["feature"]

        sign = (
            1 if best["direction"] == "high"
            else -1
        )

        scores = (
            frame[feature].to_numpy(dtype=float)
            * sign
        )

        threshold = restore_threshold(best)

        mask = (
            np.isfinite(scores)
            & (scores >= threshold)
        )

        tp = int((mask & bot).sum())
        fp = int((mask & normal).sum())

        require(tp == best["tp"], "TP mismatch")
        require(fp == best["fp"], "FP mismatch")
        require(fp == 0, "Unexpected false positive")

        masks[name] = mask

        records.append({
            "feature": name,
            "direction": best["direction"],
            "threshold": best["threshold"],
            "threshold_mode": best["threshold_mode"],
            "tp": tp,
            "fp": fp,
            "tpr": tp / int(bot.sum()),
            "coverage": best["coverage"],
        })

    print("[PASS] All feature masks restored")

    return masks, pd.DataFrame(records)


def analyze_pairs(masks, labels):
    bot = labels == 1
    normal = labels == 0

    bot_count = int(bot.sum())
    records = []

    for first, second in combinations(masks, 2):
        a = masks[first]
        b = masks[second]

        a_count = int((a & bot).sum())
        b_count = int((b & bot).sum())

        intersection = int((a & b & bot).sum())
        union = int(((a | b) & bot).sum())

        fp = int(((a | b) & normal).sum())

        require(fp == 0, "Pair false positive")

        require(
            union == a_count + b_count - intersection,
            "Union mismatch",
        )

        records.append({
            "feature_a": first,
            "feature_b": second,
            "tp_a": a_count,
            "tp_b": b_count,
            "intersection": intersection,
            "union": union,
            "only_a": a_count - intersection,
            "only_b": b_count - intersection,
            "jaccard": (
                intersection / union
                if union else None
            ),
            "overlap_coefficient": (
                intersection / min(a_count, b_count)
                if min(a_count, b_count) else None
            ),
            "combined_tpr": union / bot_count,
            "additional_tp": (
                union - max(a_count, b_count)
            ),
            "fp": fp,
        })

    result = pd.DataFrame(records)

    require(
        len(result) == 1596,
        "Pair count mismatch",
    )

    return result


def greedy_selection(masks, labels, models):
    bot = labels == 1
    normal = labels == 0

    selected = []
    remaining = set(masks)

    combined = np.zeros(len(labels), dtype=bool)

    records = []
    model_records = []

    while remaining:
        gains = {
            name: int((
                masks[name]
                & ~combined
                & bot
            ).sum())
            for name in remaining
        }

        best = min(
            remaining,
            key=lambda name: (-gains[name], name),
        )

        gain = gains[best]

        if gain == 0:
            break

        previous = int((combined & bot).sum())

        combined |= masks[best]

        selected.append(best)
        remaining.remove(best)

        tp = int((combined & bot).sum())
        fp = int((combined & normal).sum())

        require(tp - previous == gain, "Gain mismatch")
        require(fp == 0, "Greedy false positive")

        step = len(selected)

        records.append({
            "step": step,
            "feature": best,
            "additional_tp": gain,
            "cumulative_tp": tp,
            "cumulative_tpr": tp / int(bot.sum()),
            "fp": fp,
        })

        for model in sorted(EXPECTED_MODELS):
            group = models == model

            count = int(group.sum())
            detected = int((combined & group).sum())

            model_records.append({
                "step": step,
                "model_id": model,
                "players": count,
                "detected": detected,
                "undetected": count - detected,
                "alert_rate": detected / count,
            })

    full_union = np.logical_or.reduce(
        list(masks.values())
    )

    require(
        np.array_equal(combined, full_union),
        "Greedy coverage mismatch",
    )

    require(
        not (full_union & normal).any(),
        "Full union false positive",
    )

    return (
        pd.DataFrame(records),
        pd.DataFrame(model_records),
        combined,
    )


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, features, _ = load_dataset(args.dataset)

    features = [
        key for key in features
        if key.startswith("behavior__")
    ]

    require(len(features) == 57, "Feature count mismatch")

    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    masks, single = build_masks(frame, features)

    pairs = analyze_pairs(masks, labels)

    greedy, model_steps, combined = greedy_selection(
        masks,
        labels,
        models,
    )

    single.to_csv(
        output / "feature_detection_masks_summary.csv",
        index=False,
    )

    pairs.to_csv(
        output / "feature_detection_overlap.csv",
        index=False,
    )

    greedy.to_csv(
        output / "greedy_feature_selection.csv",
        index=False,
    )

    model_steps.to_csv(
        output / "greedy_model_progress.csv",
        index=False,
    )

    print("\n========== BEST FEATURE PAIRS ==========")

    print(
        pairs.sort_values(
            "combined_tpr",
            ascending=False,
        )[
            [
                "feature_a",
                "feature_b",
                "intersection",
                "union",
                "additional_tp",
                "combined_tpr",
            ]
        ].head(20).to_string(index=False)
    )

    print("\n========== COMPLEMENTARY PAIRS ==========")

    print(
        pairs.sort_values(
            "additional_tp",
            ascending=False,
        )[
            [
                "feature_a",
                "feature_b",
                "intersection",
                "additional_tp",
                "jaccard",
                "combined_tpr",
            ]
        ].head(20).to_string(index=False)
    )

    print("\n========== GREEDY SELECTION ==========")
    print(greedy.to_string(index=False))

    final_models = []

    for model in sorted(EXPECTED_MODELS):
        group = models == model

        count = int(group.sum())
        detected = int((combined & group).sum())

        final_models.append({
            "model_id": model,
            "is_bot": EXPECTED_MODELS[model],
            "players": count,
            "detected": detected,
            "undetected": count - detected,
            "alert_rate": detected / count,
        })

    final_models = pd.DataFrame(final_models)

    final_models.to_csv(
        output / "combined_detection_by_model.csv",
        index=False,
    )

    print("\n========== FINAL MODEL RESULTS ==========")
    print(final_models.to_string(index=False))

    tp = int((combined & (labels == 1)).sum())
    fp = int((combined & (labels == 0)).sum())

    print("\n========== FINAL SUMMARY ==========")
    print("Players: 18,000")
    print("Features: 57")
    print(f"Feature pairs: {len(pairs):,}")
    print(f"Selected features: {len(greedy)}")
    print(f"Detected bots: {tp:,}/8,000")
    print(f"Undetected bots: {8000 - tp:,}")
    print(f"False positives: {fp:,}/10,000")
    print(f"Combined TPR: {tp / 8000:.4%}")
    print(f"Combined FPR: {fp / 10000:.4%}")
    print("Threshold condition: B_all_models")
    print("Combination rule: OR")
    print("Dataset split: development")
    print("Independent evaluation: not performed")
    print("ALL COMPLEMENTARITY CHECKS PASSED")


if __name__ == "__main__":
    main()
