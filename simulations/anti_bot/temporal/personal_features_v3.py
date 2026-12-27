from dataclasses import dataclass
from math import isfinite
from statistics import mean

from .personal_baseline_v3 import (
    evaluate_personal_day,
)

from .personal_update_v3 import (
    PersonalReferenceManager,
)


GROUPS = (
    "activity",
    "interval",
    "periodicity",
    "session",
    "transition",
    "communication",
    "fishing",
    "composition",
)

MIN_GROUP_FEATURES = 3
MIN_EVALUATED_DAYS = 2
HIGH_DEVIATION = 80.0

METRICS = (
    "maximum",
    "mean",
    "top3",
    "high_fraction",
)

FEATURE_COUNT = len(GROUPS) * len(METRICS) * 3
CONTEXT_COUNT = len(GROUPS) * 3 + 7


@dataclass(frozen=True)
class PersonalDayResult:
    day: int
    groups: dict
    counts: dict
    mature_counts: dict
    decision: object


def feature_group(name):

    if name.startswith("periodicity_"):
        return "periodicity"

    if name.startswith("transition_"):
        return "transition"

    if name.startswith("session_"):
        return "session"

    if name.startswith("distribution_"):
        return "interval"

    if name.startswith(
        ("t01_", "t03_", "t04_")
    ):
        return "interval"

    if name.startswith(
        ("t06_", "independent_")
    ):
        return "communication"

    if name.startswith("J"):
        return "fishing"

    if name == "fishing_rejections_fraction":
        return "fishing"

    if name in (
        "exploration_share",
        "arena_share",
        "fishing_share",
        "market_share",
        "same_action_transition_fraction",
        "personal_daily_switch_fraction",
    ):
        return "composition"

    if name in (
        "personal_daily_session_count",
        "personal_daily_longest_session",
        "personal_daily_rest_count",
        "personal_daily_rest_mean",
    ):
        return "session"

    if name == "personal_daily_requests":
        return "communication"

    if name.startswith("personal_daily_"):
        return "activity"

    if name.endswith("_rejections_fraction"):
        return "communication"

    if name in (
        "occupied_hour_fraction",
        "peak_daily_occupied_hours",
        "operations_per_occupied_hour",
    ):
        return "activity"

    return None


def summarize_scores(scores):

    if len(scores) < MIN_GROUP_FEATURES:

        return {
            name: None
            for name in METRICS
        }

    if not all(
        isfinite(value)
        and 0 <= value <= 100
        for value in scores
    ):
        raise ValueError("Invalid score")

    top3 = sorted(
        scores,
        reverse=True,
    )[:3]

    return {
        "maximum": max(scores),
        "mean": mean(scores),
        "top3": mean(top3),
        "high_fraction": (
            sum(
                value >= HIGH_DEVIATION
                for value in scores
            ) / len(scores)
        ),
    }


def evaluate_daily_groups(deviations):

    scores = {
        group: []
        for group in GROUPS
    }

    mature_counts = {
        group: 0
        for group in GROUPS
    }

    for name, deviation in deviations.items():

        group = feature_group(name)

        if group is None:
            continue

        scores[group].append(
            deviation.score
        )

        mature_counts[group] += int(
            deviation.mature
        )

    return (
        {
            group: summarize_scores(
                scores[group]
            )
            for group in GROUPS
        },
        {
            group: len(scores[group])
            for group in GROUPS
        },
        mature_counts,
    )


def evaluate_personal_days(
    history,
    *,
    warning_days=(),
):

    history = tuple(history)
    warning_days = frozenset(warning_days)

    manager = PersonalReferenceManager()

    results = []

    for daily in history:

        # 当日の登録より先に評価する。
        deviations = evaluate_personal_day(
            manager.references(daily),
            daily,
        )

        groups, counts, mature = (
            evaluate_daily_groups(deviations)
        )

        decision = manager.process(
            daily,
            external_warning=(
                daily.day in warning_days
            ),
        )

        results.append(
            PersonalDayResult(
                day=daily.day,
                groups=groups,
                counts=counts,
                mature_counts=mature,
                decision=decision,
            )
        )

    return tuple(results)


def extract_personal_features(
    history,
    *,
    warning_days=(),
):

    results = evaluate_personal_days(
        history,
        warning_days=warning_days,
    )

    features = {}
    context = {}

    for group in GROUPS:

        prefix = f"personal_{group}"

        valid_days = sum(
            row.groups[group]["mean"]
            is not None
            for row in results
        )

        context[f"{prefix}_evaluated_days"] = (
            valid_days
        )

        context[f"{prefix}_feature_samples"] = (
            sum(
                row.counts[group]
                for row in results
            )
        )

        context[f"{prefix}_mature_samples"] = (
            sum(
                row.mature_counts[group]
                for row in results
            )
        )

        for metric in METRICS:

            values = [
                row.groups[group][metric]
                for row in results
                if row.groups[group][metric]
                is not None
            ]

            key = f"{prefix}_{metric}"

            sufficient = (
                len(values)
                >= MIN_EVALUATED_DAYS
            )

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

    context["personal_observation_days"] = (
        len(results)
    )

    context["personal_evaluated_days"] = sum(
        any(
            values["mean"] is not None
            for values in row.groups.values()
        )
        for row in results
    )

    for status in (
        "PROVISIONAL",
        "ACCEPTED",
        "HELD",
        "SKIPPED",
    ):

        context[
            f"personal_{status.lower()}_days"
        ] = sum(
            row.decision.status == status
            for row in results
        )

    context["personal_mature_days"] = sum(
        any(
            count >= MIN_GROUP_FEATURES
            for count in row.mature_counts.values()
        )
        for row in results
    )

    if len(features) != FEATURE_COUNT:
        raise ValueError(
            "Personal feature count mismatch"
        )

    if len(context) != CONTEXT_COUNT:
        raise ValueError(
            "Personal context count mismatch"
        )

    return features, context
