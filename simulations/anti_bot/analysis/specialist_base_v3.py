from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .statistics_v3 import require, EXPECTED_MODELS

from .discrimination_v3 import (
    strict_budget,
    threshold_for_budget,
    evaluate_threshold,
)


SPLIT_SEED = 20261222
MIN_REFERENCE = 100
MIN_SAMPLES = 30
MIN_OPERATIONS = 30


@dataclass(frozen=True)
class DatasetSplit:
    reference: np.ndarray
    calibration: np.ndarray
    evaluation: np.ndarray


def split_dataset(frame, seed=SPLIT_SEED):
    rng = np.random.default_rng(seed)

    models = frame["model_id"].to_numpy()
    size = len(frame)

    reference = np.zeros(size, dtype=bool)
    calibration = np.zeros(size, dtype=bool)
    evaluation = np.zeros(size, dtype=bool)

    for model in sorted(EXPECTED_MODELS):
        indices = np.flatnonzero(models == model)

        require(
            len(indices) == 500,
            f"Invalid model count: {model}",
        )

        indices = rng.permutation(indices)

        reference[indices[:250]] = True
        calibration[indices[250:375]] = True
        evaluation[indices[375:]] = True

    membership = (
        reference.astype(int)
        + calibration.astype(int)
        + evaluation.astype(int)
    )

    require(
        (membership == 1).all(),
        "Split overlap or missing rows",
    )

    require(reference.sum() == 9000, "Reference size")
    require(calibration.sum() == 4500, "Calibration size")
    require(evaluation.sum() == 4500, "Evaluation size")

    return DatasetSplit(
        reference,
        calibration,
        evaluation,
    )


def read_feature(frame, name):
    return frame[
        f"behavior__{name}"
    ].to_numpy(dtype=float)


def read_context(frame, name):
    return frame[
        f"context__{name}"
    ].to_numpy(dtype=float)


def sampled_feature(
    frame,
    name,
    sample_key,
    eligible,
    minimum=MIN_SAMPLES,
):
    values = read_feature(frame, name).copy()

    samples = read_context(
        frame,
        sample_key,
    )

    valid = (
        eligible
        & np.isfinite(values)
        & np.isfinite(samples)
        & (samples >= minimum)
    )

    values[~valid] = np.nan

    return values


def reference_score(values, reference):
    values = np.asarray(values, dtype=float)

    baseline = np.sort(
        values[
            reference & np.isfinite(values)
        ]
    )

    result = np.full(len(values), np.nan)

    if len(baseline) < MIN_REFERENCE:
        return result

    valid = np.isfinite(values)

    observed = values[valid]

    left = np.searchsorted(
        baseline,
        observed,
        side="left",
    )

    right = np.searchsorted(
        baseline,
        observed,
        side="right",
    )

    n = len(baseline)

    lower = (right + 1) / (n + 1)
    upper = (n - left + 1) / (n + 1)

    tail = np.minimum(lower, upper)

    result[valid] = np.clip(
        -np.log10(tail) * 25,
        0,
        100,
    )

    return result


def contextual_reference_score(
    values,
    reference,
    contexts,
):
    result = reference_score(
        values,
        reference,
    )

    fallback = np.isfinite(values).copy()

    for cohort in np.unique(contexts):
        members = contexts == cohort

        local_reference = (
            members
            & reference
            & np.isfinite(values)
        )

        if local_reference.sum() < MIN_REFERENCE:
            continue

        local = reference_score(
            values,
            local_reference,
        )

        result[members] = local[members]
        fallback[members] = False

    return result, int(fallback.sum())


def aggregate_scores(arrays, k=1):
    matrix = np.column_stack(arrays)

    counts = np.isfinite(matrix).sum(axis=1)

    ordered = np.sort(
        np.where(
            np.isfinite(matrix),
            matrix,
            -np.inf,
        ),
        axis=1,
    )

    result = np.full(len(matrix), np.nan)

    eligible = counts >= k

    result[eligible] = (
        ordered[eligible, -k:].mean(axis=1)
    )

    return result


def calibrate_threshold(
    scores,
    labels,
    models,
    calibration,
    strict=True,
):
    normal = calibration & (labels == 0)

    require(
        normal.sum() > 0,
        "Missing calibration normals",
    )

    valid = normal & np.isfinite(scores)

    if valid.sum() < MIN_REFERENCE:
        return np.inf

    threshold = threshold_for_budget(
        scores[normal],
        strict_budget(int(normal.sum())),
    )

    if strict:
        for model, label in EXPECTED_MODELS.items():
            if label != 0:
                continue

            members = (
                calibration
                & (models == model)
            )

            require(
                members.sum() > 0,
                f"Missing calibration model: {model}",
            )

            local = threshold_for_budget(
                scores[members],
                strict_budget(int(members.sum())),
            )

            threshold = max(threshold, local)

    return threshold


def evaluate_specialist(
    name,
    scores,
    labels,
    models,
    split,
):
    records = []
    model_records = []

    for condition, strict in (
        ("A_global", False),
        ("B_all_models", True),
    ):
        threshold = calibrate_threshold(
            scores,
            labels,
            models,
            split.calibration,
            strict=strict,
        )

        for phase, mask in (
            ("calibration", split.calibration),
            ("evaluation", split.evaluation),
        ):
            metrics, details = evaluate_threshold(
                scores[mask],
                labels[mask],
                models[mask],
                threshold,
            )

            if phase == "calibration":
                require(
                    metrics["fpr"] < 0.001,
                    "Calibration FPR exceeded",
                )

                if strict:
                    require(
                        metrics["fp"] == 0,
                        "Calibration model FPR exceeded",
                    )

            records.append({
                "detector": name,
                "condition": condition,
                "phase": phase,
                "coverage": float(
                    np.isfinite(scores[mask]).mean()
                ),
                "normal_coverage": float(
                    np.isfinite(
                        scores[mask & (labels == 0)]
                    ).mean()
                ),
                "bot_coverage": float(
                    np.isfinite(
                        scores[mask & (labels == 1)]
                    ).mean()
                ),
                **metrics,
            })

            for detail in details:
                model_records.append({
                    "detector": name,
                    "condition": condition,
                    "phase": phase,
                    **detail,
                })

    return records, model_records
