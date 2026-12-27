from __future__ import annotations

import numpy as np

from .specialist_base_v3 import MIN_REFERENCE


def reference_score_v2(
    values,
    reference,
    direction="both",
):
    if direction not in ("both", "high", "low"):
        raise ValueError("Invalid direction")

    values = np.asarray(values, dtype=float)

    baseline = values[
        reference & np.isfinite(values)
    ]

    result = np.full(len(values), np.nan)

    if len(baseline) < MIN_REFERENCE:
        return result

    q01, q05, q25, q50, q75, q95, q99 = (
        np.quantile(
            baseline,
            [.01, .05, .25, .50, .75, .95, .99],
        )
    )

    valid = np.isfinite(values)
    observed = values[valid]

    iqr = q75 - q25

    magnitude = max(
        abs(q50),
        abs(q05),
        abs(q95),
        1e-12,
    )

    minimum_scale = max(
        iqr * 0.05,
        magnitude * 0.01,
        1e-12,
    )

    lower_scale = max(
        q05 - q01,
        minimum_scale,
    )

    upper_scale = max(
        q99 - q95,
        minimum_scale,
    )

    lower_distance = np.maximum(
        (q05 - observed) / lower_scale,
        0,
    )

    upper_distance = np.maximum(
        (observed - q95) / upper_scale,
        0,
    )

    if direction == "high":
        distance = upper_distance

    elif direction == "low":
        distance = lower_distance

    else:
        distance = np.maximum(
            lower_distance,
            upper_distance,
        )

    result[valid] = (
        100 * (1 - 1 / (1 + distance))
    )

    return result


def contextual_reference_score_v2(
    values,
    reference,
    contexts,
):
    result = reference_score_v2(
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

        local = reference_score_v2(
            values,
            local_reference,
        )

        result[members] = local[members]
        fallback[members] = False

    return result, int(fallback.sum())
