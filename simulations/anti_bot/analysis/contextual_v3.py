from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require

from .composite_v3 import (
    anomaly_score,
    build_group_scores,
    top_k_mean,
    evaluate_candidate,
)

from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
    validate_groups,
)


MIN_REFERENCE = 100

ACTIONS = (
    "exploration",
    "arena",
    "fishing",
    "market",
)


def context_values(frame, name):
    return frame[
        f"context__{name}"
    ].to_numpy(dtype=float)


def build_contexts(frame):
    debug_days = context_values(
        frame, "debug_days"
    )

    debug = np.where(
        ~np.isfinite(debug_days),
        "unknown",
        np.where(debug_days > 0, "debug", "normal"),
    )

    shares = frame[[
        f"behavior__{action}_share"
        for action in ACTIONS
    ]].to_numpy(dtype=float)

    safe = np.where(
        np.isfinite(shares), shares, -np.inf
    )

    dominant = np.argmax(safe, axis=1)
    maximum = np.max(safe, axis=1)

    action = np.array([
        ACTIONS[index]
        if value >= 0.70
        else "mixed"
        for index, value in zip(dominant, maximum)
    ])

    retry = context_values(
        frame, "retry_requests_fraction"
    )

    parallel = context_values(
        frame, "parallel_requests_fraction"
    )

    network = np.where(
        ~np.isfinite(retry)
        | ~np.isfinite(parallel),
        "unknown",
        np.where(
            (retry >= 0.10) | (parallel >= 0.10),
            "high",
            "ordinary",
        ),
    )

    def combine(*arrays):
        return np.array([
            "|".join(parts)
            for parts in zip(*arrays)
        ])

    return {
        "C05_01_DEBUG": debug,
        "C05_02_ACTION": action,
        "C05_03_NETWORK": network,
        "C05_04_DEBUG_ACTION": combine(
            debug, action
        ),
        "C05_05_ALL": combine(
            debug, action, network
        ),
    }


def contextual_score(
    values, normal, contexts
):
    result = anomaly_score(values, normal)

    fallback = np.isfinite(values).copy()

    for context in np.unique(contexts):
        members = contexts == context

        reference = (
            members
            & normal
            & np.isfinite(values)
        )

        if reference.sum() < MIN_REFERENCE:
            continue

        local = anomaly_score(
            values, reference
        )

        result[members] = local[members]
        fallback[members] = False

    require(
        np.isnan(result[~np.isfinite(values)]).all(),
        "Missing values were scored",
    )

    finite = result[np.isfinite(result)]

    require(
        ((finite >= 0) & (finite <= 100)).all(),
        "Invalid anomaly score",
    )

    return result, int(fallback.sum())


def check_context_logic():
    values = np.arange(250, dtype=float)

    normal = np.ones(250, dtype=bool)

    contexts = np.array(
        ["large"] * 200 + ["small"] * 50
    )

    result, fallback = contextual_score(
        values, normal, contexts
    )

    pooled = anomaly_score(values, normal)

    require(
        fallback == 50,
        "Fallback count mismatch",
    )

    require(
        np.array_equal(
            result[200:], pooled[200:]
        ),
        "Fallback score mismatch",
    )

    require(
        not np.array_equal(
            result[:200], pooled[:200]
        ),
        "Context adaptation failed",
    )

    print("[PASS] Context adaptation")
    print("[PASS] Small reference fallback")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    check_context_logic()

    frame, features, _ = load_dataset(
        args.dataset
    )

    names = [
        name.removeprefix("behavior__")
        for name in features
        if name.startswith("behavior__")
    ]

    validate_groups(names)

    labels = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()
    normal = labels == 0

    eligible = [
        name
        for group, members in FEATURE_GROUPS.items()
        if group not in CONTEXT_ONLY_GROUPS
        for name in members
    ]

    contexts = build_contexts(frame)

    records = []
    model_records = []
    context_records = []
    fallback_records = []

    for name, cohort in contexts.items():
        print(f"\n========== {name} ==========")

        for context in np.unique(cohort):
            members = cohort == context

            row = {
                "detector": name,
                "context": context,
                "players": int(members.sum()),
                "normal": int(
                    (members & normal).sum()
                ),
                "bot": int(
                    (members & ~normal).sum()
                ),
            }

            context_records.append(row)

            print(
                f"{context}: "
                f"normal={row['normal']}, "
                f"bot={row['bot']}"
            )

        scores = {}

        for feature in eligible:
            values = frame[
                f"behavior__{feature}"
            ].to_numpy(dtype=float)

            score, fallback = contextual_score(
                values, normal, cohort
            )

            scores[feature] = score

            fallback_records.append({
                "detector": name,
                "feature": feature,
                "fallback_count": fallback,
                "valid_count": int(
                    np.isfinite(values).sum()
                ),
            })

        groups = build_group_scores(scores)

        matrix = np.column_stack(
            list(groups.values())
        )

        for k in (1, 2, 3):
            candidate = f"{name}_TOP_{k}"

            result, details = evaluate_candidate(
                candidate,
                top_k_mean(matrix, k),
                labels,
                models,
            )

            records.extend(result)
            model_records.extend(details)

            print(f"[PASS] {candidate}")

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 30,
        "Result count mismatch",
    )

    require(
        len(details) == 1080,
        "Model result count mismatch",
    )

    results.to_csv(
        output / "contextual_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "contextual_model_comparison.csv",
        index=False,
    )

    pd.DataFrame(context_records).to_csv(
        output / "contextual_cohorts.csv",
        index=False,
    )

    fallback = pd.DataFrame(fallback_records)

    fallback.to_csv(
        output / "contextual_fallback.csv",
        index=False,
    )

    previous = pd.read_csv(
        output / "composite_comparison.csv"
    )

    comparison = pd.concat(
        [previous, results],
        ignore_index=True,
    )

    comparison.to_csv(
        output / "all_composite_comparison.csv",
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
    ]

    for condition in (
        "A_global",
        "B_all_models",
    ):
        ranked = comparison[
            comparison["condition"] == condition
        ].sort_values(
            "tpr", ascending=False
        )

        print(f"\n========== {condition} ==========")

        print(
            ranked[columns].to_string(
                index=False,
                float_format=lambda x: f"{x:.6f}",
            )
        )

    strict = details[
        details["condition"] == "B_all_models"
    ]

    print("\n========== MODEL COMPARISON ==========")

    print(
        strict.pivot(
            index="model_id",
            columns="detector",
            values="alert_rate",
        ).to_string(
            float_format=lambda x: f"{x:.4f}"
        )
    )

    print("\n========== FALLBACK SUMMARY ==========")

    print(
        fallback.groupby("detector")[
            ["fallback_count", "valid_count"]
        ].sum().to_string()
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {len(frame):,}")
    print(f"Context strategies: {len(contexts)}")
    print("New candidates: 15")
    print("Total compared candidates: 25")
    print(f"Minimum reference: {MIN_REFERENCE}")
    print("Dataset split: development")
    print("Independent evaluation: not performed")
    print("ALL CONTEXTUAL CHECKS PASSED")


if __name__ == "__main__":
    main()
