from math import isfinite
from statistics import mean

from .autocorrelation_v3 import (
    LAGS,
    merge_daily_pairs,
)

from .repetition_v3 import (
    GROUPS,
    REST_THRESHOLDS,
    TOLERANCES,
    merge_repetition_pairs,
)


MIN_PAIRS = 30

FEATURE_COUNT = 670
CONTEXT_COUNT = 165


def summarize_correlations(values):

    available = [
        (lag, value)
        for lag, value in values.items()
        if value is not None
    ]

    if not available:
        return None, None

    lag, value = max(
        available,
        key=lambda item: (
            abs(item[1]),
            -item[0],
        ),
    )

    return abs(value), lag


def summarize_rates(values):

    available = [
        value
        for value in values
        if value is not None
    ]

    if not available:
        return None, None

    return max(available), mean(available)


def tolerance_name(tolerance):

    return str(tolerance).replace(".", "p")


def validate_values(features, context):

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
            raise ValueError(
                f"Nonfinite feature: {name}"
            )

        if name.endswith("_peak_lag"):

            if value not in LAGS:
                raise ValueError(
                    f"Invalid lag: {name}"
                )

        elif name.endswith("_longest_segment"):

            if value < 0:
                raise ValueError(
                    f"Invalid segment: {name}"
                )

        elif "_corr_lag_" in name:

            if not -1 <= value <= 1:
                raise ValueError(
                    f"Invalid correlation: {name}"
                )

        elif not 0 <= value <= 1:

            raise ValueError(
                f"Invalid normalized feature: {name}"
            )

    for name, value in context.items():

        if not isinstance(value, int) or value < 0:

            raise ValueError(
                f"Invalid context: {name}"
            )


def extract_periodicity_features(
    observations,
    min_pairs=MIN_PAIRS,
):

    observations = tuple(observations)

    if not observations:
        raise ValueError(
            "No observations"
        )

    if min_pairs < 2:
        raise ValueError(
            "Invalid minimum pairs"
        )

    for day in observations:

        if not day.events_complete:
            raise ValueError(
                "Incomplete observation"
            )

        if not day.collector.autocorrelation.conservation_valid:
            raise ValueError(
                "Invalid autocorrelation"
            )

        if not day.collector.repetition.conservation_valid:
            raise ValueError(
                "Invalid repetition statistics"
            )

    features = {}
    context = {}

    for group in GROUPS:

        prefix = f"periodicity_{group}_raw"

        correlations = {}

        for lag in LAGS:

            pair = merge_daily_pairs(
                observations,
                group,
                lag,
            )

            value = pair.correlation(
                min_pairs
            )

            correlations[lag] = value

            features[
                f"{prefix}_corr_lag_{lag}"
            ] = value

            context[
                f"{prefix}_pairs_lag_{lag}"
            ] = pair.count

        peak, peak_lag = summarize_correlations(
            correlations
        )

        features[
            f"{prefix}_peak_abs_corr"
        ] = peak

        features[
            f"{prefix}_peak_lag"
        ] = peak_lag

        for threshold in REST_THRESHOLDS:

            prefix = (
                f"periodicity_{group}"
                f"_rest_{threshold}"
            )

            correlations = {}

            rates_by_tolerance = {
                tolerance: []
                for tolerance in TOLERANCES
            }

            segments = [
                day.collector.repetition
                .groups[group][threshold]
                for day in observations
            ]

            total = sum(
                segment.total_intervals
                for segment in segments
            )

            accepted = sum(
                segment.accepted_intervals
                for segment in segments
            )

            excluded = sum(
                segment.excluded_intervals
                for segment in segments
            )

            if total != accepted + excluded:
                raise ValueError(
                    "Interval conservation failure"
                )

            context[
                f"{prefix}_total_intervals"
            ] = total

            context[
                f"{prefix}_accepted_intervals"
            ] = accepted

            context[
                f"{prefix}_segment_count"
            ] = sum(
                segment.segment_count
                for segment in segments
            )

            features[
                f"{prefix}_excluded_fraction"
            ] = (
                excluded / total
                if total >= min_pairs
                else None
            )

            features[
                f"{prefix}_longest_segment"
            ] = (
                max(
                    segment.longest_segment
                    for segment in segments
                )
                if total >= min_pairs
                else None
            )

            for lag in LAGS:

                pair = merge_repetition_pairs(
                    observations,
                    group,
                    threshold,
                    lag,
                )

                value = pair.statistics.correlation(
                    min_pairs
                )

                correlations[lag] = value

                features[
                    f"{prefix}_corr_lag_{lag}"
                ] = value

                context[
                    f"{prefix}_pairs_lag_{lag}"
                ] = pair.statistics.count

                for tolerance, rate in zip(
                    TOLERANCES,
                    pair.rates(min_pairs),
                ):

                    name = tolerance_name(
                        tolerance
                    )

                    features[
                        f"{prefix}_repeat_{name}_lag_{lag}"
                    ] = rate

                    rates_by_tolerance[
                        tolerance
                    ].append(rate)

            peak, peak_lag = summarize_correlations(
                correlations
            )

            features[
                f"{prefix}_peak_abs_corr"
            ] = peak

            features[
                f"{prefix}_peak_lag"
            ] = peak_lag

            for tolerance, rates in (
                rates_by_tolerance.items()
            ):

                name = tolerance_name(
                    tolerance
                )

                maximum, average = summarize_rates(
                    rates
                )

                features[
                    f"{prefix}_repeat_{name}_max"
                ] = maximum

                features[
                    f"{prefix}_repeat_{name}_mean"
                ] = average

    validate_values(
        features,
        context,
    )

    return features, context
