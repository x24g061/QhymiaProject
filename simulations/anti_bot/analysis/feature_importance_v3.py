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
from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
)
from .ml_optimization_v3 import build_candidates


SEED = 20261222
REPEATS = 5
TARGETS = ("HG_21", "RF_08")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, features, _ = load_dataset(args.dataset)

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

    cal = split.calibration

    X_cal = X[cal].copy()
    y_cal = y[cal]
    models_cal = models[cal]

    groups = {}

    for group, names in FEATURE_GROUPS.items():
        indices = [
            index
            for index, feature in enumerate(selected)
            if feature.removeprefix("behavior__")
            in names
        ]

        if indices:
            groups[group] = indices

    require(
        sorted(
            index
            for indices in groups.values()
            for index in indices
        ) == list(range(52)),
        "Invalid feature grouping",
    )

    print("[PASS] Feature validation")
    print("[PASS] Feature group validation")
    print("Analysis data: calibration only")
    print(f"Permutation repeats: {REPEATS}")

    records = []
    failure_records = []
    native_records = []
    profile_records = []

    for name, family, params, estimator in build_candidates():

        if name not in TARGETS:
            continue

        print(f"\n========== {name} ==========")

        estimator.fit(
            X[split.reference],
            y[split.reference],
        )

        scores = estimator.predict_proba(X)[:, 1]

        threshold = calibrate_threshold(
            scores,
            y,
            models,
            cal,
            strict=True,
        )

        baseline, _ = evaluate_threshold(
            scores[cal],
            y_cal,
            models_cal,
            threshold,
        )

        require(
            baseline["fp"] == 0,
            "Unexpected calibration false positives",
        )

        print(
            f"Baseline TPR: {baseline['tpr']:.4%}"
        )
        print(f"Baseline FP: {baseline['fp']}")

        if family == "RF":
            imputer = estimator.steps[0][1]
            forest = estimator.steps[-1][1]

            names = imputer.get_feature_names_out(
                selected
            )

            importance = forest.feature_importances_

            require(
                len(names) == len(importance),
                "Native importance mismatch",
            )

            for feature, value in zip(
                names, importance
            ):
                native_records.append({
                    "detector": name,
                    "feature": feature,
                    "importance": float(value),
                })

        targets = [
            ("feature", feature, [index])
            for index, feature in enumerate(selected)
        ]

        targets.extend(
            ("group", group, indices)
            for group, indices in groups.items()
        )

        for kind, target, indices in targets:

            rng = np.random.default_rng(SEED)

            for repeat in range(REPEATS):

                permutation = rng.permutation(
                    len(X_cal)
                )

                modified = X_cal.copy()

                modified[:, indices] = (
                    X_cal[permutation][:, indices]
                )

                shuffled_scores = (
                    estimator.predict_proba(modified)[:, 1]
                )

                metrics, _ = evaluate_threshold(
                    shuffled_scores,
                    y_cal,
                    models_cal,
                    threshold,
                )

                records.append({
                    "detector": name,
                    "kind": kind,
                    "target": target,
                    "repeat": repeat,
                    "baseline_tpr": baseline["tpr"],
                    "baseline_fpr": baseline["fpr"],
                    "shuffled_tpr": metrics["tpr"],
                    "shuffled_fpr": metrics["fpr"],
                    "tpr_drop": (
                        baseline["tpr"] - metrics["tpr"]
                    ),
                    "fpr_increase": (
                        metrics["fpr"] - baseline["fpr"]
                    ),
                })

            print(f"[PASS] {kind}: {target}")

        require(
            np.array_equal(
                X_cal, X[cal], equal_nan=True
            ),
            "Original data was modified",
        )

        # Diagnostic analysis only.
        # Do not use evaluation results for fitting.
        predicted = (
            np.isfinite(scores)
            & (scores >= threshold)
        )

        evaluation = split.evaluation

        diagnostic = evaluation & (
            (
                np.isin(models, ["B02", "B03"])
                & ~predicted
            )
            | ((y == 0) & predicted)
        )

        for index in np.flatnonzero(diagnostic):
            failure_records.append({
                "detector": name,
                "task_id": frame.iloc[index]["task_id"],
                "model_id": models[index],
                "is_bot": int(y[index]),
                "score": scores[index],
                "threshold": threshold,
                "predicted": bool(predicted[index]),
                **{
                    feature: X[index, column]
                    for column, feature
                    in enumerate(selected)
                },
            })

        for model_id in ("B02", "B03", "P13"):
            members = evaluation & (models == model_id)

            for status in (False, True):
                mask = members & (predicted == status)

                for column, feature in enumerate(selected):
                    values = X[mask, column]
                    valid = values[np.isfinite(values)]

                    profile_records.append({
                        "detector": name,
                        "model_id": model_id,
                        "alerted": status,
                        "feature": feature,
                        "players": int(mask.sum()),
                        "valid": len(valid),
                        "median": (
                            float(np.median(valid))
                            if len(valid) else np.nan
                        ),
                    })

        print(f"[PASS] Diagnostics: {name}")

    raw = pd.DataFrame(records)

    expected = (
        len(TARGETS)
        * (52 + len(groups))
        * REPEATS
    )

    require(
        len(raw) == expected,
        "Permutation result count mismatch",
    )

    summary = raw.groupby(
        ["detector", "kind", "target"],
        as_index=False,
    ).agg(
        mean_tpr_drop=("tpr_drop", "mean"),
        std_tpr_drop=("tpr_drop", "std"),
        mean_fpr_increase=("fpr_increase", "mean"),
        max_fpr_increase=("fpr_increase", "max"),
    )

    summary = summary.sort_values(
        ["detector", "kind", "mean_tpr_drop"],
        ascending=[True, True, False],
    )

    native = pd.DataFrame(native_records)
    failures = pd.DataFrame(failure_records)
    profiles = pd.DataFrame(profile_records)

    raw.to_csv(
        output / "permutation_raw.csv",
        index=False,
    )

    summary.to_csv(
        output / "permutation_summary.csv",
        index=False,
    )

    native.to_csv(
        output / "native_importance.csv",
        index=False,
    )

    failures.to_csv(
        output / "detection_failures.csv",
        index=False,
    )

    profiles.to_csv(
        output / "diagnostic_profiles.csv",
        index=False,
    )

    for name in TARGETS:
        print(f"\n========== {name} TOP 15 ==========")

        print(
            summary[
                (summary["detector"] == name)
                & (summary["kind"] == "feature")
            ].head(15).to_string(
                index=False,
                float_format=lambda x: f"{x:.6f}",
            )
        )

        print(f"\n========== {name} GROUPS ==========")

        print(
            summary[
                (summary["detector"] == name)
                & (summary["kind"] == "group")
            ].to_string(
                index=False,
                float_format=lambda x: f"{x:.6f}",
            )
        )

    print("\n========== RF NATIVE TOP 15 ==========")

    print(
        native.sort_values(
            "importance",
            ascending=False,
        ).head(15).to_string(index=False)
    )

    print("\n========== DETECTION FAILURES ==========")

    print(
        failures.groupby(
            ["detector", "model_id", "is_bot"]
        ).size().to_string()
    )

    print("\n========== FINAL SUMMARY ==========")
    print(f"Models: {len(TARGETS)}")
    print("Behavior features: 52")
    print(f"Feature groups: {len(groups)}")
    print(f"Permutation runs: {len(raw)}")
    print("Thresholds: fixed")
    print("Importance data: calibration")
    print("Failure diagnostics: internal evaluation")
    print("External evaluation: not performed")
    print("ALL FEATURE IMPORTANCE CHECKS PASSED")


if __name__ == "__main__":
    main()
