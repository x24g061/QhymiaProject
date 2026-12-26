from collections import Counter
from math import isfinite
from statistics import pstdev

from .transition_v3 import (
    GROUPS,
    ORDERS,
    summarize_ngram,
)

MIN_SAMPLES = 30
MIN_DAYS = 3

FEATURE_COUNT = 183
CONTEXT_COUNT = 44


def group_name(group):
    return "raw" if group == "raw" else f"rest_{group}"


def extract_transition_features(observations):

    observations = tuple(observations)

    if not observations:
        raise ValueError("No observations")

    for a, b in zip(observations, observations[1:]):
        if b.day != a.day + 1:
            raise ValueError("Non-consecutive days")

    daily = []

    for day in observations:

        if not day.events_complete:
            raise ValueError("Incomplete observation")

        stats = day.collector.action_transitions

        if not stats.conservation_valid:
            raise ValueError("Invalid transition statistics")

        daily.append(stats)

    features = {}
    context = {}
    summaries = {}

    for group in GROUPS:

        prefix = f"transition_{group_name(group)}"

        context[f"{prefix}_segments"] = sum(
            day.groups[group].segment_count
            for day in daily
        )

        for order in ORDERS:

            key = f"{prefix}_n{order}"

            counts = Counter()

            for day in daily:
                counts.update(
                    day.groups[group].counts[order]
                )

            samples = sum(counts.values())

            summary = summarize_ngram(counts, order)

            if order == 1:
                summary.pop("conditional_entropy")

            if samples < MIN_SAMPLES:
                summary = dict.fromkeys(summary)

            summaries[(group, order)] = summary

            for name, value in summary.items():
                features[f"{key}_{name}"] = value

            daily_entropy = []
            daily_dominance = []

            for day in daily:

                day_counts = day.groups[group].counts[order]

                if sum(day_counts.values()) < MIN_SAMPLES:
                    continue

                result = summarize_ngram(
                    day_counts,
                    order,
                )

                daily_entropy.append(
                    result["normalized_entropy"]
                )

                daily_dominance.append(
                    result["dominant_fraction"]
                )

            features[f"{key}_daily_entropy_stddev"] = (
                pstdev(daily_entropy)
                if len(daily_entropy) >= MIN_DAYS
                else None
            )

            features[f"{key}_daily_dominance_stddev"] = (
                pstdev(daily_dominance)
                if len(daily_dominance) >= MIN_DAYS
                else None
            )

            context[f"{key}_samples"] = samples

            context[f"{key}_valid_days"] = len(
                daily_entropy
            )

    # 休憩を除外した場合の変化
    # 3閾値 × 3次数 × 3指標 = 27項目
    for group in (60, 300, 900):

        for order in (2, 3, 5):

            raw = summaries[("raw", order)]
            filtered = summaries[(group, order)]

            for name in (
                "normalized_entropy",
                "conditional_entropy",
                "dominant_fraction",
            ):

                a = raw[name]
                b = filtered[name]

                key = (
                    f"transition_rest_{group}"
                    f"_n{order}_{name}_difference"
                )

                features[key] = (
                    b - a
                    if a is not None and b is not None
                    else None
                )

    if len(features) != FEATURE_COUNT:
        raise ValueError(
            f"Feature count mismatch: {len(features)}"
        )

    if len(context) != CONTEXT_COUNT:
        raise ValueError(
            f"Context count mismatch: {len(context)}"
        )

    for name, value in features.items():

        if value is None:
            continue

        if not isfinite(value):
            raise ValueError(f"Non-finite feature: {name}")

        if name.endswith("_difference"):

            limit = (
                2.0
                if "conditional_entropy" in name
                else 1.0
            )

            if abs(value) > limit + 1e-10:
                raise ValueError(f"Invalid difference: {name}")

        elif value < 0:
            raise ValueError(f"Negative feature: {name}")

        elif (
            "normalized_entropy" in name
            or "fraction" in name
            or "probability" in name
            or "coverage" in name
            or "stddev" in name
        ):

            if value > 1 + 1e-10:
                raise ValueError(f"Invalid ratio: {name}")

        elif "conditional_entropy" in name:

            if value > 2 + 1e-10:
                raise ValueError(f"Invalid entropy: {name}")

        elif name.endswith("_entropy"):

            order = int(name.split("_n")[-1].split("_")[0])

            if value > 2 * order + 1e-10:
                raise ValueError(f"Invalid entropy: {name}")

    for name, value in context.items():

        if not isinstance(value, int) or value < 0:
            raise ValueError(f"Invalid context: {name}")

    return features, context
