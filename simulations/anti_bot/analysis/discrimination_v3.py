from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.metrics import (
    roc_auc_score,
    average_precision_score,
    roc_curve,
)

from .statistics_v3 import (
    load_dataset,
    require,
    EXPECTED_MODELS,
)


TARGET_FPR = 0.001


def strict_budget(count):
    return max(0, int(np.ceil(count * TARGET_FPR)) - 1)


def threshold_for_budget(scores, budget):
    valid = np.asarray(scores, dtype=float)
    valid = np.sort(valid[np.isfinite(valid)])[::-1]

    if len(valid) <= budget:
        return -np.inf

    return float(np.nextafter(valid[budget], np.inf))


def overlap_coefficient(normal, bot):
    normal = normal[np.isfinite(normal)]
    bot = bot[np.isfinite(bot)]

    if not len(normal) or not len(bot):
        return None

    combined = np.concatenate([normal, bot])

    if combined.min() == combined.max():
        return 1.0

    edges = np.unique(
        np.quantile(combined, np.linspace(0, 1, 51))
    )

    if len(edges) < 2:
        return None

    n_hist = np.histogram(normal, bins=edges)[0]
    b_hist = np.histogram(bot, bins=edges)[0]

    return float(np.minimum(
        n_hist / len(normal),
        b_hist / len(bot),
    ).sum())


def evaluate_threshold(scores, labels, models, threshold):
    predicted = np.isfinite(scores) & (scores >= threshold)

    normal = labels == 0
    bot = labels == 1

    fp = int((predicted & normal).sum())
    tp = int((predicted & bot).sum())

    details = []

    for model in sorted(EXPECTED_MODELS):
        mask = models == model

        total = int(mask.sum())
        alerts = int((predicted & mask).sum())

        if total == 0:
            continue

        details.append({
            "model_id": model,
            "is_bot": EXPECTED_MODELS[model],
            "players": total,
            "alerts": alerts,
            "alert_rate": alerts / total,
            "valid": int(
                (np.isfinite(scores) & mask).sum()
            ),
        })

    normal_rates = [
        row["alert_rate"]
        for row in details
        if row["is_bot"] == 0
    ]

    bot_rates = [
        row["alert_rate"]
        for row in details
        if row["is_bot"] == 1
    ]

    result = {
        "threshold": (
            threshold if np.isfinite(threshold) else None
        ),
        "threshold_mode": (
            "finite" if np.isfinite(threshold)
            else "all_valid" if threshold < 0
            else "no_alert"
        ),
        "tp": tp,
        "fp": fp,
        "tn": int(normal.sum()) - fp,
        "fn": int(bot.sum()) - tp,
        "tpr": tp / int(bot.sum()),
        "fpr": fp / int(normal.sum()),
        "precision": tp / (tp + fp) if tp + fp else None,
        "max_model_fpr": max(normal_rates),
        "min_bot_tpr": min(bot_rates),
        "mean_bot_tpr": float(np.mean(bot_rates)),
    }

    return result, details


def analyze_feature(frame, feature):
    values = frame[feature].to_numpy(dtype=float)
    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    valid = np.isfinite(values)
    normal = labels == 0
    bot = labels == 1

    normal_valid = int((valid & normal).sum())
    bot_valid = int((valid & bot).sum())

    overlap = overlap_coefficient(
        values[normal],
        values[bot],
    )

    results = []
    model_results = []

    for direction, sign in (
        ("high", 1),
        ("low", -1),
    ):
        scores = values * sign

        auc = None
        ap = None

        if normal_valid and bot_valid:
            auc = float(roc_auc_score(
                labels[valid],
                scores[valid],
            ))

            ap = float(average_precision_score(
                labels[valid],
                scores[valid],
            ))

        threshold_a = threshold_for_budget(
            scores[normal],
            strict_budget(int(normal.sum())),
        )

        threshold_b = max(
            threshold_a,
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

        for condition, threshold in (
            ("A_global", threshold_a),
            ("B_all_models", threshold_b),
        ):
            metrics, details = evaluate_threshold(
                scores,
                labels,
                models,
                threshold,
            )

            require(
                metrics["fpr"] < TARGET_FPR,
                "Global FPR constraint violated",
            )

            if condition == "B_all_models":
                require(
                    metrics["max_model_fpr"] < TARGET_FPR,
                    "Model FPR constraint violated",
                )

            result = {
                "feature": feature.removeprefix("behavior__"),
                "direction": direction,
                "condition": condition,
                "roc_auc_valid": auc,
                "pr_auc_ap_valid": ap,
                "overlap_valid": overlap,
                "normal_valid": normal_valid,
                "bot_valid": bot_valid,
                "normal_coverage": (
                    normal_valid / int(normal.sum())
                ),
                "bot_coverage": (
                    bot_valid / int(bot.sum())
                ),
                "coverage": float(valid.mean()),
                **metrics,
            }

            results.append(result)

            for detail in details:
                model_results.append({
                    "feature": result["feature"],
                    "direction": direction,
                    "condition": condition,
                    **detail,
                })

    return results, model_results


def check_threshold_logic():
    require(
        strict_budget(10000) == 9,
        "Global budget mismatch",
    )

    require(
        strict_budget(500) == 0,
        "Model budget mismatch",
    )

    values = np.array([1., 2., 2., 3., np.nan])

    for budget in range(5):
        threshold = threshold_for_budget(values, budget)

        count = int((
            np.isfinite(values) & (values >= threshold)
        ).sum())

        require(count <= budget, "Tie handling failed")

    require(
        threshold_for_budget(
            np.array([np.nan]), 0
        ) == -np.inf,
        "Missing handling failed",
    )

    require(
        overlap_coefficient(
            np.array([1., 1.]),
            np.array([1., 1.]),
        ) == 1.0,
        "Identical distribution check failed",
    )

    print("[PASS] Strict FPR budget")
    print("[PASS] Threshold tie handling")
    print("[PASS] Missing value handling")
    print("[PASS] Identical distribution check")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    check_threshold_logic()

    frame, features, config = load_dataset(args.dataset)

    features = [
        feature for feature in features
        if feature.startswith("behavior__")
    ]

    require(len(features) == 57, "Feature count mismatch")

    records = []
    model_records = []

    print("\n========== FEATURE DISCRIMINATION ==========")

    for index, feature in enumerate(features, 1):
        results, details = analyze_feature(frame, feature)

        records.extend(results)
        model_records.extend(details)

        print(f"[{index:02d}/57] {feature}")

    ranking = pd.DataFrame(records)
    model_ranking = pd.DataFrame(model_records)

    require(len(ranking) == 57 * 2 * 2,
            "Ranking row count mismatch")

    require(len(model_ranking) == 57 * 2 * 2 * 36,
            "Model ranking row count mismatch")

    require(
        (ranking["tp"] + ranking["fn"] == 8000).all(),
        "BOT count mismatch",
    )

    require(
        (ranking["fp"] + ranking["tn"] == 10000).all(),
        "Normal count mismatch",
    )

    ranking.to_csv(
        output / "feature_discrimination.csv",
        index=False,
    )

    model_ranking.to_csv(
        output / "feature_model_discrimination.csv",
        index=False,
    )

    columns = [
        "feature",
        "direction",
        "roc_auc_valid",
        "pr_auc_ap_valid",
        "coverage",
        "tpr",
        "fpr",
        "max_model_fpr",
        "overlap_valid",
    ]

    for condition in ("A_global", "B_all_models"):
        selected = ranking[
            ranking["condition"] == condition
        ].sort_values(
            ["tpr", "roc_auc_valid"],
            ascending=False,
        ).drop_duplicates("feature")

        selected.to_csv(
            output / f"ranking_{condition}.csv",
            index=False,
        )

        print(f"\n========== TOP 20: {condition} ==========")

        print(selected[columns].head(20).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        ))

        best = selected.iloc[0]

        print("\nBest feature:", best["feature"])
        print("Direction:", best["direction"])
        print(f"TPR: {best['tpr']:.4%}")
        print(f"FPR: {best['fpr']:.4%}")
        print(f"Maximum model FPR: {best['max_model_fpr']:.4%}")

        details = model_ranking[
            (model_ranking["feature"] == best["feature"])
            & (model_ranking["direction"] == best["direction"])
            & (model_ranking["condition"] == condition)
        ]

        print("\n========== BEST FEATURE BY MODEL ==========")
        print(details[
            ["model_id", "players", "valid", "alerts", "alert_rate"]
        ].to_string(index=False))

    auc_ranking = ranking[
        ranking["condition"] == "A_global"
    ].sort_values(
        "roc_auc_valid",
        ascending=False,
    ).drop_duplicates("feature")

    print("\n========== ROC-AUC TOP 20 ==========")
    print(auc_ranking[columns].head(20).to_string(
        index=False,
        float_format=lambda x: f"{x:.6f}",
    ))

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {len(frame):,}")
    print(f"Features: {len(features)}")
    print(f"Ranking rows: {len(ranking):,}")
    print(f"Model ranking rows: {len(model_ranking):,}")
    print("Dataset split: development")
    print("Missing values: abstain")
    print("AUC/AP: valid samples only")
    print("TPR/FPR: all players")
    print("Thresholds: fitted on development data")
    print("ALL DISCRIMINATION CHECKS PASSED")


if __name__ == "__main__":
    main()
