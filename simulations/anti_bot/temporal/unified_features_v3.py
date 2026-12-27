"""Unified observable feature extraction for V3."""

from dataclasses import dataclass
from math import isfinite

from ..features_a9 import extract_a9_features

from .distribution_v3 import extract_distribution_features
from .periodicity_v3 import extract_periodicity_features
from .session_features_v3 import extract_session_features
from .transition_features_v3 import extract_transition_features
from .personal_daily_v3 import extract_daily_history
from .personal_features_v3 import extract_personal_features
from .change_features_v3 import extract_change_features


SCHEMA_VERSION = 1

BEHAVIOR_COUNT = 1448
CONTEXT_COUNT = 344
ASSET_COUNT = 58
TOTAL_COUNT = 1850

STANDARD_DAYS = 14
SHORT_DAYS = 7
LONG_DAYS = 30


@dataclass(frozen=True)
class UnifiedFeatures:

    behavior: dict
    context: dict
    asset: dict

    @property
    def total_count(self):

        return (
            len(self.behavior)
            + len(self.context)
            + len(self.asset)
        )

    def flatten(self):

        return {
            **self.behavior,
            **self.context,
            **self.asset,
        }


def merge_unique(target, source, expected_count, name):

    if len(source) != expected_count:

        raise ValueError(
            f"{name}: expected {expected_count} fields, "
            f"got {len(source)}"
        )

    overlap = target.keys() & source.keys()

    if overlap:

        raise ValueError(
            f"{name}: duplicate fields: {sorted(overlap)}"
        )

    target.update(source)


def validate_values(values, category):

    for name, value in values.items():

        if not isinstance(name, str) or not name:

            raise ValueError(
                f"{category}: invalid field name"
            )

        if value is None:
            continue

        if type(value) not in (int, float):

            raise ValueError(
                f"{category}: invalid value type: {name}"
            )

        if not isfinite(value):

            raise ValueError(
                f"{category}: nonfinite value: {name}"
            )


def validate_unified(features):

    categories = (
        ("behavior", features.behavior, BEHAVIOR_COUNT),
        ("context", features.context, CONTEXT_COUNT),
        ("asset", features.asset, ASSET_COUNT),
    )

    seen = set()

    for category, values, expected in categories:

        if len(values) != expected:

            raise ValueError(
                f"{category}: invalid field count"
            )

        overlap = seen & values.keys()

        if overlap:

            raise ValueError(
                f"Cross-category duplicates: {sorted(overlap)}"
            )

        validate_values(values, category)

        seen.update(values)

    if len(seen) != TOTAL_COUNT:

        raise ValueError("Unified field count mismatch")

    return features


def extract_unified_features(observations):

    days = tuple(observations)

    if not days:
        raise ValueError("No observations")

    for index, day in enumerate(days):

        if not day.events_complete:

            raise ValueError("Incomplete observation")

        if index and day.day != days[index - 1].day + 1:

            raise ValueError("Non-consecutive days")

    a9 = extract_a9_features(days)

    behavior = {}
    context = {}
    asset = {}

    merge_unique(behavior, a9.behavior, 57, "A9 behavior")
    merge_unique(context, a9.context, 32, "A9 context")
    merge_unique(asset, a9.asset, 58, "A9 asset")

    extractors = (
        ("distribution", extract_distribution_features, 100, 5),
        ("periodicity", extract_periodicity_features, 670, 165),
        ("session", extract_session_features, 150, 40),
        ("transition", extract_transition_features, 183, 44),
    )

    for name, extractor, feature_count, context_count in extractors:

        values, metadata = extractor(days)

        merge_unique(
            behavior, values, feature_count, name
        )

        merge_unique(
            context, metadata, context_count, name
        )

    # 個人行動基準と変化点分析で共有する。
    history = extract_daily_history(days)

    personal, personal_context = (
        extract_personal_features(history)
    )

    merge_unique(
        behavior, personal, 96, "personal"
    )

    merge_unique(
        context, personal_context, 31, "personal context"
    )

    changes, change_context = (
        extract_change_features(history)
    )

    merge_unique(
        behavior, changes, 192, "change"
    )

    merge_unique(
        context, change_context, 27, "change context"
    )

    result = UnifiedFeatures(
        behavior=behavior,
        context=context,
        asset=asset,
    )

    return validate_unified(result)
