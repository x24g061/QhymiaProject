from copy import deepcopy
from math import isfinite

from .order_v3 import ACTIONS

from .streaming_temporal_v3 import (
    REST_THRESHOLDS,
)

from .distribution_v3 import merge_intervals

from .session_cross_day_v3 import merge_session_days


FEATURE_COUNT = 150
CONTEXT_COUNT = 40

MIN_OPERATIONS = 30
MIN_SESSIONS = 5
MIN_RESTS = 5


def ratio(numerator, denominator):

    if denominator <= 0:
        return None

    return numerator / denominator


def extract_session_features(observations):

    observations = tuple(observations)

    summaries = merge_session_days(observations)

    features = {}
    context = {}

    for threshold in REST_THRESHOLDS:

        prefix = f"session_{threshold}"

        summary = summaries[threshold]

        daily = [
            deepcopy(
                day.collector.observed_sessions
                .groups[threshold]
            )
            for day in observations
        ]

        # 日次統計に最後のセッションを追加する。
        # 元の観測データは変更しない。
        for group in daily:

            if group.current_session is not None:

                group.close_session(
                    group.current_session
                )

                group.current_session = None

        durations = merge_intervals([
            group.durations for group in daily
        ])

        operations = merge_intervals([
            group.operations for group in daily
        ])

        densities = merge_intervals([
            group.densities for group in daily
        ])

        rests = merge_intervals([
            group.rests for group in daily
        ])

        daily_sessions = durations.count

        single_sessions = sum(
            group.single_action_sessions
            for group in daily
        )

        active_days = sum(
            group.completed_count > 0
            for group in daily
        )

        long_sessions = {
            seconds: sum(
                group.long_sessions[seconds]
                for group in daily
            )
            for seconds in (
                3600,
                10800,
                21600,
                43200,
            )
        }

        same_resume = sum(
            count
            for (before, after), count
            in summary.resume_transitions.items()
            if before == after
        )

        # 活動状況: 7項目
        activity = {
            "active_seconds_per_day": ratio(
                summary.active_seconds,
                len(observations),
            ),
            "longest_seconds":
                summary.longest_session_seconds,
            "active_span_fraction": ratio(
                summary.active_seconds,
                summary.observed_span or 0,
            ),
            "operations_per_active_hour": ratio(
                max(
                    0,
                    summary.operations
                    - summary.session_count,
                ) * 3600,
                summary.active_seconds,
            ),
            "mean_session_seconds": ratio(
                summary.active_seconds,
                summary.session_count,
            ),
            "mean_session_operations": ratio(
                summary.operations,
                summary.session_count,
            ),
            "sessions_per_active_day": ratio(
                summary.session_count,
                active_days,
            ),
        }

        # 日次セッション分布: 10項目
        distribution = {
            "daily_duration_stddev":
                durations.stddev,
            "daily_duration_cv":
                durations.cv,
            "daily_operations_stddev":
                operations.stddev,
            "daily_operations_cv":
                operations.cv,
            "daily_density_cv":
                densities.cv,
            "daily_single_fraction": ratio(
                single_sessions,
                daily_sessions,
            ),
        }

        for seconds, count in long_sessions.items():

            distribution[
                f"daily_long_{seconds}_fraction"
            ] = ratio(count, daily_sessions)

        # 休憩分析: 6項目
        rest_features = {
            "mean_rest_seconds": ratio(
                summary.rest_seconds,
                summary.rest_count,
            ),
            "rest_span_fraction": ratio(
                summary.rest_seconds,
                summary.observed_span or 0,
            ),
            "daily_rest_mean":
                rests.mean if rests.count else None,
            "daily_rest_stddev":
                rests.stddev,
            "daily_rest_cv":
                rests.cv,
            "daily_rest_max":
                rests.maximum,
        }

        # 復帰行動: 5項目
        resume = {
            "same_resume_fraction": ratio(
                same_resume,
                summary.rest_count,
            ),
        }

        for action in ACTIONS:

            resume[f"resume_{action}_fraction"] = (
                ratio(
                    summary.resume_actions[action],
                    summary.rest_count,
                )
            )

        # 日付境界: 2項目
        boundary = {
            "boundary_connection_fraction": ratio(
                summary.cross_day_connections,
                summary.boundary_gaps.count,
            ),
            "boundary_gap_mean": (
                summary.boundary_gaps.mean
                if summary.boundary_gaps.count
                else None
            ),
        }

        if summary.operations < MIN_OPERATIONS:

            activity = dict.fromkeys(activity)

        if daily_sessions < MIN_SESSIONS:

            distribution = dict.fromkeys(distribution)

        if densities.count < MIN_SESSIONS:

            distribution["daily_density_cv"] = None

        if summary.rest_count < MIN_RESTS:

            rest_features = dict.fromkeys(
                rest_features
            )

            resume = dict.fromkeys(resume)

        if rests.count < MIN_RESTS:

            for name in rest_features:

                if name.startswith("daily_"):
                    rest_features[name] = None

        if summary.boundary_gaps.count < 3:

            boundary = dict.fromkeys(boundary)

        values = {
            **activity,
            **distribution,
            **rest_features,
            **resume,
            **boundary,
        }

        counts = {
            "operations": summary.operations,
            "sessions": summary.session_count,
            "daily_sessions": daily_sessions,
            "active_days": active_days,
            "rests": summary.rest_count,
            "daily_rests": rests.count,
            "density_samples": densities.count,
            "boundary_samples":
                summary.boundary_gaps.count,
        }

        features.update({
            f"{prefix}_{name}": value
            for name, value in values.items()
        })

        context.update({
            f"{prefix}_{name}": value
            for name, value in counts.items()
        })

    if len(features) != FEATURE_COUNT:
        raise ValueError("Session feature count mismatch")

    if len(context) != CONTEXT_COUNT:
        raise ValueError("Session context count mismatch")

    for name, value in features.items():

        if value is None:
            continue

        if not isfinite(value) or value < 0:
            raise ValueError(f"Invalid feature: {name}")

        if name.endswith("_fraction"):

            if value > 1 + 1e-10:
                raise ValueError(
                    f"Invalid fraction: {name}"
                )

    for name, value in context.items():

        if not isinstance(value, int) or value < 0:
            raise ValueError(f"Invalid context: {name}")

    return features, context
