from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .statistics_v3 import load_dataset, require


MIN_SAMPLES = 100


def analyze_group(frame, features, name, output):
    data = frame[features].copy()
    data.columns = [
        key.removeprefix("behavior__")
        for key in features
    ]

    valid = data.notna().astype("int64")
    samples = valid.T @ valid

    pearson = data.corr(
        method="pearson",
        min_periods=MIN_SAMPLES,
    )

    spearman = data.corr(
        method="spearman",
        min_periods=MIN_SAMPLES,
    )

    records = []

    for first, second in combinations(data.columns, 2):
        p = pearson.loc[first, second]
        s = spearman.loc[first, second]
        count = int(samples.loc[first, second])

        records.append({
            "group": name,
            "feature_a": first,
            "feature_b": second,
            "valid_pairs": count,
            "coverage": count / len(data),
            "pearson": p,
            "spearman": s,
            "abs_pearson": abs(p),
            "abs_spearman": abs(s),
        })

    result = pd.DataFrame(records)

    require(
        len(result) == 1596,
        "Correlation pair count mismatch",
    )

    require(
        (result["valid_pairs"] <= len(data)).all(),
        "Invalid pair count",
    )

    for matrix in (pearson, spearman):
        values = matrix.to_numpy(dtype=float)

        require(
            np.allclose(
                values,
                values.T,
                equal_nan=True,
            ),
            "Asymmetric correlation matrix",
        )

        finite = values[np.isfinite(values)]

        require(
            (np.abs(finite) <= 1.00000001).all(),
            "Invalid correlation coefficient",
        )

    pearson.to_csv(output / f"pearson_{name}.csv")
    spearman.to_csv(output / f"spearman_{name}.csv")
    samples.to_csv(output / f"pair_samples_{name}.csv")

    fig, ax = plt.subplots(figsize=(22, 20))

    cmap = plt.get_cmap("coolwarm").copy()
    cmap.set_bad("#d9d9d9")

    image = ax.imshow(
        spearman.to_numpy(),
        cmap=cmap,
        vmin=-1,
        vmax=1,
        interpolation="nearest",
    )

    ax.set_xticks(range(len(data.columns)))
    ax.set_yticks(range(len(data.columns)))

    ax.set_xticklabels(
        data.columns,
        rotation=90,
        fontsize=7,
    )

    ax.set_yticklabels(
        data.columns,
        fontsize=7,
    )

    ax.set_title(
        f"V3 Spearman Correlation - {name}"
    )

    fig.colorbar(image, ax=ax, shrink=0.7)
    fig.tight_layout()

    fig.savefig(
        output / f"correlation_{name}.png",
        dpi=150,
    )

    plt.close(fig)

    print(f"\n========== {name.upper()} ==========")
    print(f"Players: {len(data):,}")
    print(f"Feature pairs: {len(result):,}")

    for threshold in (0.95, 0.90, 0.70, 0.40):
        p_count = (
            result["abs_pearson"] >= threshold
        ).sum()

        s_count = (
            result["abs_spearman"] >= threshold
        ).sum()

        print(
            f"Correlation >= {threshold:.2f}: "
            f"Pearson={p_count}, Spearman={s_count}"
        )

    print(
        "Undefined Pearson:",
        result["pearson"].isna().sum(),
    )

    print(
        "Undefined Spearman:",
        result["spearman"].isna().sum(),
    )

    print("\nTOP 20 SPEARMAN PAIRS")

    print(
        result.sort_values(
            "abs_spearman",
            ascending=False,
        )[
            [
                "feature_a",
                "feature_b",
                "valid_pairs",
                "coverage",
                "pearson",
                "spearman",
            ]
        ].head(20).to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print(f"[PASS] Correlation: {name}")

    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, features, config = load_dataset(
        args.dataset
    )

    features = [
        key for key in features
        if key.startswith("behavior__")
    ]

    require(len(features) == 57, "Feature mismatch")

    groups = {
        "all": frame,
        "normal": frame[frame["is_bot"] == 0],
        "bot": frame[frame["is_bot"] == 1],
    }

    results = [
        analyze_group(
            group,
            features,
            name,
            output,
        )
        for name, group in groups.items()
    ]

    combined = pd.concat(
        results,
        ignore_index=True,
    )

    require(
        len(combined) == 4788,
        "Combined pair count mismatch",
    )

    combined.to_csv(
        output / "feature_correlations.csv",
        index=False,
    )

    comparison = combined.pivot(
        index=["feature_a", "feature_b"],
        columns="group",
        values=[
            "pearson",
            "spearman",
            "coverage",
            "valid_pairs",
        ],
    )

    comparison.columns = [
        f"{metric}_{group}"
        for metric, group in comparison.columns
    ]

    comparison = comparison.reset_index()

    comparison["spearman_group_difference"] = (
        comparison["spearman_normal"]
        - comparison["spearman_bot"]
    ).abs()

    comparison["stable_high_correlation"] = (
        (comparison["spearman_all"].abs() >= 0.90)
        & (comparison["spearman_normal"].abs() >= 0.90)
        & (comparison["spearman_bot"].abs() >= 0.90)
        & (comparison["coverage_normal"] >= 0.50)
        & (comparison["coverage_bot"] >= 0.50)
        & (
            np.sign(comparison["spearman_all"])
            == np.sign(comparison["spearman_normal"])
        )
        & (
            np.sign(comparison["spearman_normal"])
            == np.sign(comparison["spearman_bot"])
        )
    )

    comparison.to_csv(
        output / "correlation_group_comparison.csv",
        index=False,
    )

    stable = comparison[
        comparison["stable_high_correlation"]
    ]

    stable.to_csv(
        output / "redundancy_candidates.csv",
        index=False,
    )

    print("\n========== REDUNDANCY CANDIDATES ==========")

    print(
        stable[
            [
                "feature_a",
                "feature_b",
                "spearman_all",
                "spearman_normal",
                "spearman_bot",
            ]
        ].to_string(index=False)
    )

    print("\n========== GROUP DIFFERENCE TOP 20 ==========")

    print(
        comparison.sort_values(
            "spearman_group_difference",
            ascending=False,
        )[
            [
                "feature_a",
                "feature_b",
                "spearman_normal",
                "spearman_bot",
                "spearman_group_difference",
                "coverage_normal",
                "coverage_bot",
            ]
        ].head(20).to_string(index=False)
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Players: {len(frame):,}")
    print(f"Features: {len(features)}")
    print("Groups: 3")
    print(f"Correlation pairs: {len(combined):,}")
    print(f"Stable redundancy candidates: {len(stable)}")
    print(f"Minimum valid pairs: {MIN_SAMPLES}")
    print("Missing values: pairwise exclusion")
    print("Undefined correlations: retained as missing")
    print("Feature removal: none")
    print("ALL CORRELATION CHECKS PASSED")


if __name__ == "__main__":
    main()
