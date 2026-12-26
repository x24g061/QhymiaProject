from bisect import bisect_left
from math import ceil, log2

from .order_v3 import ACTIONS

from .streaming_temporal_v3 import (
    INTERVAL_EDGES,
    IntervalStatistics,
)


MIN_SAMPLES = 30

FEATURE_NAMES = (
    "mean",
    "stddev",
    "cv",
    "minimum",
    "maximum",
    "q05",
    "q25",
    "q50",
    "q75",
    "q95",
    "iqr",
    "quartile_dispersion",
    "entropy",
    "peak_bin_fraction",
    "occupied_bin_fraction",
    "below_1_fraction",
    "below_5_fraction",
    "above_60_fraction",
    "above_300_fraction",
    "above_900_fraction",
)


def merge_intervals(statistics):

    merged = IntervalStatistics()

    for source in statistics:

        if not source.conservation_valid:
            raise ValueError(
                "Invalid source histogram"
            )

        if source.count == 0:
            continue

        previous_count = merged.count

        total = (
            previous_count + source.count
        )

        delta = source.mean - merged.mean

        merged.m2 += (
            source.m2
            + delta * delta
            * previous_count
            * source.count
            / total
        )

        merged.mean += (
            delta * source.count / total
        )

        merged.count = total

        merged.minimum = (
            source.minimum
            if merged.minimum is None
            else min(
                merged.minimum,
                source.minimum,
            )
        )

        merged.maximum = (
            source.maximum
            if merged.maximum is None
            else max(
                merged.maximum,
                source.maximum,
            )
        )

        for index, count in enumerate(
            source.histogram
        ):
            merged.histogram[index] += count

    if not merged.conservation_valid:
        raise ValueError(
            "Merged histogram mismatch"
        )

    return merged


def quantile_bounds(stats, probability):

    if not 0 <= probability <= 1:
        raise ValueError(
            "Invalid probability"
        )

    if not stats.count:
        return None

    rank = max(
        1,
        ceil(probability * stats.count),
    )

    cumulative = 0

    for index, count in enumerate(
        stats.histogram
    ):

        cumulative += count

        if cumulative < rank:
            continue

        lower = (
            0.0
            if index == 0
            else INTERVAL_EDGES[index - 1]
        )

        upper = (
            stats.maximum
            if index == len(INTERVAL_EDGES)
            else INTERVAL_EDGES[index]
        )

        lower = max(
            lower,
            stats.minimum,
        )

        upper = min(
            upper,
            stats.maximum,
        )

        return lower, upper

    raise ValueError(
        "Quantile histogram mismatch"
    )


def approximate_quantile(
    stats,
    probability,
):

    bounds = quantile_bounds(
        stats,
        probability,
    )

    if bounds is None:
        return None

    lower, upper = bounds

    return (lower + upper) / 2


def fraction_below(stats, threshold):

    if not stats.count:
        return None

    index = bisect_left(
        INTERVAL_EDGES,
        threshold,
    )

    if (
        index >= len(INTERVAL_EDGES)
        or INTERVAL_EDGES[index]
        != threshold
    ):
        raise ValueError(
            "Threshold is not a histogram edge"
        )

    return (
        sum(stats.histogram[:index + 1])
        / stats.count
    )


def fraction_at_least(stats, threshold):

    if not stats.count:
        return None

    return 1 - fraction_below(
        stats,
        threshold,
    )


def normalized_entropy(stats):

    if not stats.count:
        return None

    probabilities = (
        count / stats.count
        for count in stats.histogram
        if count
    )

    entropy = -sum(
        p * log2(p)
        for p in probabilities
    )

    return max(
        0.0,
        min(
            1.0,
            entropy / log2(
                len(stats.histogram)
            ),
        ),
    )


def distribution_features(
    stats,
    min_samples=MIN_SAMPLES,
):

    if min_samples < 1:
        raise ValueError(
            "Invalid minimum sample count"
        )

    if not stats.conservation_valid:
        raise ValueError(
            "Histogram conservation failure"
        )

    if stats.count < min_samples:

        return {
            name: None
            for name in FEATURE_NAMES
        }

    q05, q25, q50, q75, q95 = (
        approximate_quantile(stats, p)
        for p in (
            0.05,
            0.25,
            0.50,
            0.75,
            0.95,
        )
    )

    iqr = q75 - q25

    denominator = q75 + q25

    return {
        "mean": stats.mean,
        "stddev": stats.stddev,
        "cv": stats.cv,
        "minimum": stats.minimum,
        "maximum": stats.maximum,
        "q05": q05,
        "q25": q25,
        "q50": q50,
        "q75": q75,
        "q95": q95,
        "iqr": iqr,
        "quartile_dispersion": (
            iqr / denominator
            if denominator > 0
            else None
        ),
        "entropy": normalized_entropy(
            stats
        ),
        "peak_bin_fraction": (
            max(stats.histogram)
            / stats.count
        ),
        "occupied_bin_fraction": (
            sum(
                count > 0
                for count in stats.histogram
            )
            / len(stats.histogram)
        ),
        "below_1_fraction": (
            fraction_below(stats, 1)
        ),
        "below_5_fraction": (
            fraction_below(stats, 5)
        ),
        "above_60_fraction": (
            fraction_at_least(stats, 60)
        ),
        "above_300_fraction": (
            fraction_at_least(stats, 300)
        ),
        "above_900_fraction": (
            fraction_at_least(stats, 900)
        ),
    }


def extract_distribution_features(
    observations,
    min_samples=MIN_SAMPLES,
):

    observations = tuple(observations)

    if not observations:
        raise ValueError(
            "No observations"
        )

    for day in observations:

        if not day.events_complete:
            raise ValueError(
                "Incomplete observation"
            )

        if not day.collector.temporal.conservation_valid:
            raise ValueError(
                "Invalid temporal observation"
            )

    temporals = [
        day.collector.temporal
        for day in observations
    ]

    groups = {
        "all": merge_intervals(
            item.intervals
            for item in temporals
        )
    }

    for action in ACTIONS:

        groups[action] = merge_intervals(
            item.action_intervals[action]
            for item in temporals
        )

    features = {}
    context = {}

    for group, stats in groups.items():

        context[
            f"distribution_{group}_samples"
        ] = stats.count

        values = distribution_features(
            stats,
            min_samples,
        )

        for name, value in values.items():

            features[
                f"distribution_{group}_{name}"
            ] = value

    if len(features) != 100:
        raise ValueError(
            "Distribution schema mismatch"
        )

    return features, context
