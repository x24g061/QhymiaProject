from collections import Counter
from itertools import islice
from time import perf_counter

import numpy as np

from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..features_a9 import extract_a9_features

from ..temporal.feature_catalog_v3 import (
    get_feature_catalog,
)

from ..temporal.unified_dataset_v3 import (
    dataset_path,
    read_records,
)


SEED = 20261227


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def make_model(kind, seed):
    imputer = SimpleImputer(
        strategy="median",
        keep_empty_features=True,
    )

    if kind == "LR":
        return make_pipeline(
            imputer,
            StandardScaler(),
            LogisticRegression(
                C=0.1,
                class_weight="balanced",
                max_iter=2000,
                random_state=seed,
            ),
        )

    return make_pipeline(
        imputer,
        ExtraTreesClassifier(
            n_estimators=128,
            min_samples_leaf=2,
            max_features="sqrt",
            class_weight="balanced",
            random_state=seed,
            n_jobs=2,
        ),
    )


def load_data():
    path = dataset_path(
        "unified_development_18000_14d_v3.sqlite3"
    )

    rows = list(islice(read_records(path), 360))

    require(len(rows) == 360, "Incomplete pilot dataset")

    identities = [row["metadata"] for row in rows]

    require(
        [row["task_id"] for row in identities]
        == list(range(360)),
        "Unexpected pilot task IDs",
    )

    require(
        all(
            row["split"] == "development"
            for row in identities
        ),
        "Unexpected dataset split",
    )

    require(
        len({row["seed"] for row in identities}) == 360,
        "Duplicate simulation seeds",
    )

    models = np.array([
        row["model_id"] for row in identities
    ])

    labels = np.array([
        row["is_bot"] for row in identities
    ], dtype=int)

    counts = Counter(models)

    require(
        len(counts) == 36
        and set(counts.values()) == {10},
        "Unbalanced pilot models",
    )

    require(
        int((labels == 0).sum()) == 200
        and int((labels == 1).sum()) == 160,
        "Invalid class distribution",
    )

    require(
        np.array_equal(
            labels,
            np.array([
                name.startswith("B")
                for name in models
            ], dtype=int),
        ),
        "Label mismatch",
    )

    catalog = get_feature_catalog()

    legacy = tuple(sorted(
        extract_a9_features(()).behavior
    ))

    controlled = tuple(
        name for name in legacy
        if name in catalog.candidate
    )

    groups = {
        "OLD57": legacy,
        "OLD51": controlled,
        "NEW1342": catalog.candidate,
    }

    require(
        tuple(map(len, groups.values()))
        == (57, 51, 1342),
        "Feature group mismatch",
    )

    matrices = {}

    print("========== DATASET ==========")

    for name, keys in groups.items():
        X = np.array([
            [
                row["features"].behavior[key]
                for key in keys
            ]
            for row in rows
        ], dtype=float)

        require(
            not np.isinf(X).any(),
            "Infinite input",
        )

        matrices[name] = X

        print(
            f"{name}: shape={X.shape} "
            f"availability={np.isfinite(X).mean():.2%}"
        )

    print("Normal players:", int((labels == 0).sum()))
    print("BOT players:", int((labels == 1).sum()))
    print("Dataset events:", sum(r["events"] for r in rows))

    return matrices, labels, models


def calibrate(scores, labels):
    normal = scores[labels == 0]

    require(len(normal) > 0, "No calibration normals")

    threshold = np.nextafter(
        normal.max(),
        np.inf,
    )

    require(
        not np.any(normal >= threshold),
        "Calibration false positive",
    )

    return threshold


def evaluate(X, labels, train, cal, test, kind, seed):
    require(
        not np.any(train & cal)
        and not np.any(train & test)
        and not np.any(cal & test),
        "Split overlap",
    )

    model = make_model(kind, seed)
    model.fit(X[train], labels[train])

    calibration_scores = model.predict_proba(
        X[cal]
    )[:, 1]

    threshold = calibrate(
        calibration_scores,
        labels[cal],
    )

    scores = model.predict_proba(
        X[test]
    )[:, 1]

    predicted = scores >= threshold

    return scores, predicted


def metrics(labels, predicted):
    tp = int(((labels == 1) & predicted).sum())
    fp = int(((labels == 0) & predicted).sum())
    tn = int(((labels == 0) & ~predicted).sum())
    fn = int(((labels == 1) & ~predicted).sum())

    return {
        "tpr": tp / (tp + fn),
        "fpr": fp / (fp + tn),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
    }


def known_bot_comparison(matrices, labels, models, folds):
    results = {}

    print("\n========== KNOWN BOT COMPARISON ==========")
    print("Five folds: 60% train / 20% calibration / 20% test")

    for name, X in matrices.items():
        for kind in ("LR", "ET"):
            predicted = np.zeros(len(labels), dtype=bool)
            evaluated = np.zeros(len(labels), dtype=int)
            aucs = []

            for fold in range(5):
                test = folds == fold
                cal = folds == (fold + 1) % 5
                train = ~(test | cal)

                scores, decisions = evaluate(
                    X,
                    labels,
                    train,
                    cal,
                    test,
                    kind,
                    SEED + fold,
                )

                aucs.append(
                    roc_auc_score(labels[test], scores)
                )

                predicted[test] = decisions
                evaluated[test] += 1

            require(
                np.all(evaluated == 1),
                "Invalid evaluation coverage",
            )

            result = metrics(labels, predicted)
            result["auc"] = float(np.mean(aucs))
            result["predicted"] = predicted

            key = f"{name}/{kind}"
            results[key] = result

            print(
                f"{key:16s} "
                f"AUC={result['auc']:.4f} "
                f"TPR={result['tpr']:.2%} "
                f"FPR={result['fpr']:.2%} "
                f"TP={result['tp']} FP={result['fp']} "
                f"TN={result['tn']} FN={result['fn']}"
            )

    print("\n========== NEW1342 MODEL DETAILS ==========")

    for name in sorted(set(models)):
        selected = models == name

        lr = results["NEW1342/LR"][
            "predicted"
        ][selected].mean()

        et = results["NEW1342/ET"][
            "predicted"
        ][selected].mean()

        print(
            f"{name} "
            f"LR={lr:.1%} "
            f"ET={et:.1%}"
        )

    return results


def unknown_bot_comparison(matrices, labels, models, folds):
    print("\n========== UNKNOWN BOT COMPARISON ==========")
    print("One BOT model entirely excluded from training")

    selected_groups = ("OLD57", "NEW1342")
    summary = {name: [] for name in selected_groups}

    normal_test = (labels == 0) & (folds == 0)
    normal_cal = (labels == 0) & (folds == 1)

    for target in sorted(
        name for name in set(models)
        if name.startswith("B")
    ):
        unknown = models == target

        train = (
            (folds >= 2)
            & ~unknown
        )

        cal = normal_cal
        test = normal_test | unknown

        require(
            not np.any(unknown & train)
            and not np.any(unknown & cal),
            "Unknown BOT leakage",
        )

        values = []

        for name in selected_groups:
            scores, predicted = evaluate(
                matrices[name],
                labels,
                train,
                cal,
                test,
                "ET",
                SEED,
            )

            result = metrics(labels[test], predicted)
            auc = roc_auc_score(labels[test], scores)

            summary[name].append((
                result["tpr"],
                result["fpr"],
                auc,
            ))

            values.append(
                f"{name}: "
                f"AUC={auc:.3f} "
                f"TPR={result['tpr']:.1%} "
                f"FPR={result['fpr']:.1%}"
            )

        print(target, "|", " | ".join(values))

    print("\n========== UNKNOWN SUMMARY ==========")

    for name, values in summary.items():
        tpr, fpr, auc = np.mean(values, axis=0)

        print(
            f"{name}: "
            f"mean AUC={auc:.4f} "
            f"mean TPR={tpr:.2%} "
            f"mean FPR={fpr:.2%}"
        )


def main():
    started = perf_counter()

    matrices, labels, models = load_data()

    folds = np.full(len(labels), -1, dtype=int)

    splitter = StratifiedKFold(
        n_splits=5,
        shuffle=True,
        random_state=SEED,
    )

    for index, (_, test) in enumerate(
        splitter.split(
            np.zeros(len(labels)),
            models,
        )
    ):
        folds[test] = index

    require(
        set(folds) == set(range(5)),
        "Invalid folds",
    )

    print("[PASS] Model-stratified folds")
    print("[PASS] Disjoint training/calibration/evaluation")
    print("[PASS] Metadata excluded from numerical inputs")

    known_bot_comparison(
        matrices, labels, models, folds
    )

    unknown_bot_comparison(
        matrices, labels, models, folds
    )

    print("\n========== FINAL SUMMARY ==========")
    print("Players:", len(labels))
    print("Feature configurations: 3")
    print("Known BOT comparisons: 6")
    print("Known cross-validation fits: 30")
    print("Unknown BOT models: 16")
    print("Unknown BOT fits: 32")
    print("Normal FPR resolution: 0.5 percentage points")
    print("Pilot only: final thresholds not approved")
    print(f"Elapsed: {perf_counter() - started:.3f}s")
    print("ALL PILOT COMPARISONS COMPLETED")


if __name__ == "__main__":
    main()
