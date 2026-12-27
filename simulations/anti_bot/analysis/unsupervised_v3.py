from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.svm import OneClassSVM
from sklearn.decomposition import PCA

from .statistics_v3 import load_dataset, require

from .specialist_base_v3 import (
    split_dataset,
    evaluate_specialist,
)

from .feature_groups_v3 import (
    FEATURE_GROUPS,
    CONTEXT_ONLY_GROUPS,
)


SEED = 20261222
WORKERS = 4


def empirical_scores(reference, values):
    scores = np.full(values.shape, np.nan)

    for j in range(reference.shape[1]):

        ref = reference[:, j]
        ref = np.sort(ref[np.isfinite(ref)])

        if len(ref) < 100:
            continue

        valid = np.isfinite(values[:, j])
        x = values[valid, j]

        left = np.searchsorted(
            ref, x, side="left"
        )

        right = np.searchsorted(
            ref, x, side="right"
        )

        lower = (right + 1) / (len(ref) + 1)

        upper = (
            len(ref) - left + 1
        ) / (len(ref) + 1)

        tail = np.minimum(lower, upper)

        scores[valid, j] = -np.log10(tail)

    return scores


def aggregate_empirical(scores, top_k=3):
    result = np.full(len(scores), np.nan)

    for i, row in enumerate(scores):

        valid = row[np.isfinite(row)]

        if len(valid) == 0:
            continue

        k = min(top_k, len(valid))

        result[i] = np.sort(valid)[-k:].mean()

    return result


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame, features, _ = load_dataset(args.dataset)

    split = split_dataset(frame)

    y = frame["is_bot"].to_numpy(dtype=int)
    models = frame["model_id"].to_numpy()

    excluded = {
        name
        for group in CONTEXT_ONLY_GROUPS
        for name in FEATURE_GROUPS[group]
    }

    selected = [
        name for name in features
        if name.startswith("behavior__")
        and name.removeprefix("behavior__")
        not in excluded
    ]

    X = frame[selected].to_numpy(dtype=float)

    require(
        X.shape == (18000, 52),
        "Invalid feature matrix",
    )

    require(
        not np.isinf(X).any(),
        "Infinite feature values",
    )

    train = split.reference & (y == 0)

    require(
        train.sum() == 5000,
        "Invalid training size",
    )

    require(
        not np.any(train & (y == 1)),
        "BOT training leakage",
    )

    require(
        not np.any(train & split.calibration),
        "Calibration leakage",
    )

    require(
        not np.any(train & split.evaluation),
        "Evaluation leakage",
    )

    started = time.perf_counter()

    print("[PASS] Dataset validation")
    print("[PASS] Normal-only training")
    print("Training players: 5000")
    print("Behavior features: 52")

    # Fit preprocessing on normal reference only.

    imputer = SimpleImputer(
        strategy="median",
        add_indicator=True,
        keep_empty_features=True,
    )

    imputer.fit(X[train])

    filled = imputer.transform(X)

    scaler = RobustScaler()

    scaler.fit(filled[train])

    scaled = scaler.transform(filled)

    require(
        np.isfinite(scaled).all(),
        "Invalid preprocessed data",
    )

    eligible = np.isfinite(X).any(axis=1)

    candidates = {}

    print("\n========== U01 ISOLATION FOREST ==========")

    for samples in (256, 1024, 4096):

        name = f"U01_IF_{samples}"

        model = IsolationForest(
            n_estimators=300,
            max_samples=samples,
            random_state=SEED,
            n_jobs=WORKERS,
        )

        model.fit(filled[train])

        candidates[name] = -model.score_samples(
            filled
        )

        print(f"[PASS] {name}", flush=True)

    print("\n========== U02 LOF ==========")

    for neighbors in (20, 50, 100):

        name = f"U02_LOF_{neighbors}"

        model = LocalOutlierFactor(
            n_neighbors=neighbors,
            novelty=True,
            n_jobs=WORKERS,
        )

        model.fit(scaled[train])

        candidates[name] = -model.score_samples(
            scaled
        )

        print(f"[PASS] {name}", flush=True)

    print("\n========== U03 ONE CLASS SVM ==========")

    for nu in (0.01, 0.05, 0.10):

        name = f"U03_SVM_{nu:.2f}"

        model = OneClassSVM(
            kernel="rbf",
            gamma="scale",
            nu=nu,
            cache_size=256,
        )

        model.fit(scaled[train])

        candidates[name] = -model.score_samples(
            scaled
        )

        print(f"[PASS] {name}", flush=True)

    print("\n========== U04 EMPIRICAL TAIL ==========")

    empirical = empirical_scores(
        X[train],
        X,
    )

    for k in (1, 3, 5):

        name = f"U04_TAIL_TOP_{k}"

        candidates[name] = aggregate_empirical(
            empirical,
            top_k=k,
        )

        print(f"[PASS] {name}", flush=True)

    print("\n========== U05 PCA ==========")

    for variance in (0.80, 0.90, 0.95):

        name = f"U05_PCA_{variance:.2f}"

        model = PCA(
            n_components=variance,
            svd_solver="full",
        )

        model.fit(scaled[train])

        reconstructed = model.inverse_transform(
            model.transform(scaled)
        )

        candidates[name] = np.mean(
            (scaled - reconstructed) ** 2,
            axis=1,
        )

        print(f"[PASS] {name}", flush=True)

    require(
        len(candidates) == 15,
        "Invalid candidate count",
    )

    records = []
    model_records = []

    print("\n========== EVALUATION ==========")

    for name, scores in candidates.items():

        scores[~eligible] = np.nan

        require(
            not np.isinf(scores).any(),
            f"Infinite score: {name}",
        )

        result, details = evaluate_specialist(
            name,
            scores,
            y,
            models,
            split,
        )

        records.extend(result)
        model_records.extend(details)

        strict_cal = next(
            row for row in result
            if row["condition"] == "B_all_models"
            and row["phase"] == "calibration"
        )

        require(
            strict_cal["fp"] == 0,
            f"Calibration FP: {name}",
        )

        print(
            f"[PASS] {name} "
            f"calibration TPR="
            f"{strict_cal['tpr']:.2%}",
            flush=True,
        )

    results = pd.DataFrame(records)
    details = pd.DataFrame(model_records)

    require(
        len(results) == 60,
        "Invalid evaluation count",
    )

    require(
        len(details) == 2160,
        "Invalid model detail count",
    )

    results.to_csv(
        output / "unsupervised_comparison.csv",
        index=False,
    )

    details.to_csv(
        output / "unsupervised_model_details.csv",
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

    pd.DataFrame({
        "task_id": frame["task_id"],
        "split": membership,
        **candidates,
    }).to_csv(
        output / "unsupervised_scores.csv",
        index=False,
    )

    strict = results[
        results["condition"] == "B_all_models"
    ]

    calibration = strict[
        strict["phase"] == "calibration"
    ].sort_values(
        ["tpr", "detector"],
        ascending=[False, True],
    )

    evaluation = strict[
        strict["phase"] == "evaluation"
    ]

    columns = [
        "detector",
        "tp",
        "fp",
        "tpr",
        "fpr",
        "max_model_fpr",
    ]

    print("\n========== CALIBRATION ==========")

    print(
        calibration[columns].to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    print("\n========== EVALUATION ==========")

    print(
        evaluation[columns].to_string(
            index=False,
            float_format=lambda x: f"{x:.6f}",
        )
    )

    winner = calibration.iloc[0]["detector"]

    print("\n========== CALIBRATION WINNER ==========")
    print(winner)

    model_eval = details[
        (details["condition"] == "B_all_models")
        & (details["phase"] == "evaluation")
    ]

    print("\n========== MODEL DETAILS ==========")

    print(
        model_eval.pivot(
            index="model_id",
            columns="detector",
            values="alert_rate",
        ).to_string(
            float_format=lambda x: f"{x:.4f}",
        )
    )

    print("\n========== FINAL SUMMARY ==========")
    print("Detector families: 5")
    print("Candidates: 15")
    print("Normal training players: 5000")
    print("BOT training players: 0")
    print("External evaluation: not performed")
    print(
        f"Elapsed: "
        f"{time.perf_counter() - started:.3f}s"
    )
    print("ALL UNSUPERVISED CHECKS PASSED")


if __name__ == "__main__":
    main()
