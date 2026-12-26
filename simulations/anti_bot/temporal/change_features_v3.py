from dataclasses import dataclass
from math import isfinite
from statistics import mean

from .personal_features_v3 import (
    GROUPS,
    feature_group,
)

from .change_point_v3 import (
    ChangePointTracker,
)

from .change_pattern_v3 import (
    ChangePatternTracker,
    MIN_OBSERVED_DAYS,
)

from .personal_baseline_v3 import (
    evaluate_personal_day,
)

from .personal_update_v3 import (
    PersonalReferenceManager,
)


MIN_GROUP_FEATURES = 3
MIN_EVALUATED_DAYS = 2

METRICS = (
    "cp01_sudden",
    "cp02_gradual",
    "cp03_persistent",
    "cp04_intermittent",
    "cp05_recovered",
    "cp06_strength",
    "cp07_streak",
    "cp08_active",
)

FEATURE_COUNT = 192
CONTEXT_COUNT = 27


@dataclass(frozen=True)
class ChangeFeatureDay:
    day: int
    groups: dict
    counts: dict
    mature_counts: dict
    intermittent_counts: dict
    decision: object


def safe_mean(values):
    if len(values) < MIN_GROUP_FEATURES:
        return None

    return mean(values)


def normalized_distance(distance):
    if not isfinite(distance):
        raise ValueError("Invalid distance")

    magnitude = abs(distance)

    return 100.0 * (
        magnitude / (magnitude + 3.0)
    )


def summarize_group(changes, patterns):

    if changes.keys() != patterns.keys():
        raise ValueError("Feature identity mismatch")

    cp = tuple(changes.values())
    pt = tuple(patterns.values())

    intermittent = tuple(
        result
        for result in pt
        if result.observed_days >= MIN_OBSERVED_DAYS
    )

    metrics = {
        "cp01_sudden": safe_mean([
            int(r.sudden) for r in cp
        ]),

        "cp02_gradual": safe_mean([
            int(r.gradual) for r in cp
        ]),

        "cp03_persistent": safe_mean([
            int(r.persistent) for r in pt
        ]),

        "cp04_intermittent": safe_mean([
            int(r.intermittent)
            for r in intermittent
        ]),

        "cp05_recovered": safe_mean([
            int(r.recovered) for r in pt
        ]),

        "cp06_strength": safe_mean([
            normalized_distance(r.distance)
            for r in cp
        ]),

        "cp07_streak": safe_mean([
            max(
                r.positive_streak,
                r.negative_streak,
            )
            for r in pt
        ]),

        "cp08_active": safe_mean([
            int(r.active_change) for r in pt
        ]),
    }

    return (
        metrics,
        len(cp),
        sum(r.mature for r in cp),
        len(intermittent),
    )


def evaluate_change_feature_days(history):

    manager = PersonalReferenceManager()

    change_tracker = ChangePointTracker()
    pattern_tracker = ChangePatternTracker()

    output = []

    for daily in history:

        deviations = evaluate_personal_day(
            manager.references(daily),
            daily,
        )

        changes = change_tracker.process(
            daily,
            deviations,
        )

        patterns = pattern_tracker.process(
            daily,
            changes,
        )

        if changes.keys() != patterns.keys():
            raise ValueError(
                "Change/pattern identity mismatch"
            )

        grouped_changes = {
            group: {} for group in GROUPS
        }

        grouped_patterns = {
            group: {} for group in GROUPS
        }

        for name, result in changes.items():

            group = feature_group(name)

            if group is None:
                continue

            grouped_changes[group][name] = result
            grouped_patterns[group][name] = (
                patterns[name]
            )

        groups = {}
        counts = {}
        mature_counts = {}
        intermittent_counts = {}

        for group in GROUPS:

            (
                groups[group],
                counts[group],
                mature_counts[group],
                intermittent_counts[group],
            ) = summarize_group(
                grouped_changes[group],
                grouped_patterns[group],
            )

        # 当日の比較が終わってから更新する。
        # 新しい特徴量で更新判定を変更しない。
        decision = manager.process(daily)

        output.append(
            ChangeFeatureDay(
                day=daily.day,
                groups=groups,
                counts=counts,
                mature_counts=mature_counts,
                intermittent_counts=intermittent_counts,
                decision=decision,
            )
        )

    return tuple(output)


def extract_change_features(history):

    rows = evaluate_change_feature_days(history)

    features = {}
    context = {}

    for group in GROUPS:

        prefix = f"change_{group}"

        context[f"{prefix}_evaluated_days"] = sum(
            row.counts[group] >= MIN_GROUP_FEATURES
            for row in rows
        )

        context[f"{prefix}_compared_samples"] = sum(
            row.counts[group]
            for row in rows
        )

        context[f"{prefix}_mature_samples"] = sum(
            row.mature_counts[group]
            for row in rows
        )

        for metric in METRICS:

            values = [
                row.groups[group][metric]
                for row in rows
                if row.groups[group][metric]
                is not None
            ]

            sufficient = (
                len(values) >= MIN_EVALUATED_DAYS
            )

            key = f"{prefix}_{metric}"

            features[f"{key}_mean"] = (
                mean(values)
                if sufficient else None
            )

            features[f"{key}_max"] = (
                max(values)
                if sufficient else None
            )

            features[f"{key}_last"] = (
                values[-1]
                if sufficient else None
            )

    context["change_observation_days"] = len(rows)

    context["change_evaluated_days"] = sum(
        any(
            count >= MIN_GROUP_FEATURES
            for count in row.counts.values()
        )
        for row in rows
    )

    context["change_intermittent_evaluated_days"] = sum(
        any(
            count >= MIN_GROUP_FEATURES
            for count in row.intermittent_counts.values()
        )
        for row in rows
    )

    if len(features) != FEATURE_COUNT:
        raise ValueError("Feature count mismatch")

    if len(context) != CONTEXT_COUNT:
        raise ValueError("Context count mismatch")

    if features.keys() & context.keys():
        raise ValueError("Duplicate feature names")

    for value in features.values():

        if value is not None:
            if not isfinite(value) or value < 0:
                raise ValueError("Invalid feature value")

    return features, context
