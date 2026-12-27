"""A9 observable feature contract. No detector thresholds or fault labels."""
from dataclasses import dataclass
from collections import Counter
from math import isfinite
from types import SimpleNamespace

from .player_models import ACTIONS
from .cooldown_v3 import BATTLE_ACTIONS
from .fishing_features_v3 import collect_fishing_features, merge_statistics
from .asset_features_v3 import extract_asset_features


@dataclass(frozen=True)
class A9Features:
    behavior: dict
    context: dict
    asset: dict


def ratio(n, d):
    return n / d if d else None


def extract_a9_features(observations):
    days = tuple(observations)

    for index, d in enumerate(days):
        if type(d.day) is not int or d.day < 0:
            raise ValueError("Invalid observation day")

        if index and d.day != days[index-1].day + 1:
            raise ValueError("Non-contiguous observation days")

        if not d.events_complete or not d.network.conservation_valid:
            raise ValueError("Incomplete observation")

        if (
            d.total_requests != d.collector.request_count
            or d.total_operations
            != sum(d.collector.behavior.action_counts.values())
            or d.total_requests != sum(d.collector.hourly_requests)
        ):
            raise ValueError("Inconsistent operation/request counts")

    context = {
        "days": len(days),
        "active_request_days": sum(d.total_requests > 0 for d in days),
        "total_requests": sum(d.total_requests for d in days),
        "total_operations": sum(d.total_operations for d in days),
        "independent_observed_days": sum(
            d.independent_statistics is not None for d in days
        ),
        "fishing_observed_days": sum(
            d.fishing_statistics is not None for d in days
        ),
        "debug_days": sum(
            d.exploration_cooldown_seconds == 0 for d in days
        ),
        "beginner_days": sum(d.beginner_active for d in days),
    }

    b = {}
    n = context["total_requests"]
    ops = context["total_operations"]

    hours = [
        sum(x > 0 for x in d.collector.hourly_requests)
        for d in days
    ]

    context["occupied_request_hours"] = sum(hours)

    b["occupied_hour_fraction"] = ratio(
        sum(hours), 24 * len(days)
    )

    b["peak_daily_occupied_hours"] = max(
        hours, default=None
    )

    b["operations_per_occupied_hour"] = ratio(
        ops, sum(hours)
    )

    actions = Counter()
    transitions = Counter()

    for d in days:
        actions.update(d.collector.behavior.action_counts)
        transitions.update(d.collector.behavior.transition_counts)

    b["same_action_transition_fraction"] = ratio(
        sum(v for (a,z),v in transitions.items() if a == z),
        sum(transitions.values()),
    )

    for action in ACTIONS:
        context[f"{action}_operations"] = actions[action]
        b[f"{action}_share"] = ratio(actions[action], ops)

    # 再送・並列要求は通信環境の文脈として扱う
    for field in (
        "retry_requests",
        "parallel_requests",
        "cooldown_rejections",
        "duplicate_rejections",
        "conflict_rejections",
        "fishing_rejections",
    ):
        value = sum(getattr(d.network, field) for d in days)

        if field in ("retry_requests", "parallel_requests"):
            context[f"{field}_fraction"] = ratio(value, n)
        else:
            b[f"{field}_fraction"] = ratio(value, n)

    # 内部的な意思決定時刻に依存するT02/T05、
    # 生成セッション境界に依存するT07は除外する。
    for action in ACTIONS:

        metrics = ("T03", "T04")

        if action in BATTLE_ACTIONS:
            metrics += ("T01", "T06")

        for metric in metrics:

            stats = []

            for d in days:

                s = d.collector.timing.get(metric, action)

                if s is None or not s.count:
                    continue

                if metric in ("T01", "T06"):

                    ct = getattr(d, f"{action}_cooldown_seconds")

                    if ct <= 0:
                        continue

                    if metric == "T01":
                        s = SimpleNamespace(
                            count=s.count,
                            mean=s.mean/ct,
                            m2=s.m2/(ct*ct),
                        )

                stats.append(s)

            count, mean, cv = merge_statistics(stats)

            key = f"{metric.lower()}_{action}"

            context[f"{key}_samples"] = count
            b[f"{key}_mean"] = mean
            b[f"{key}_cv"] = cv

    independent = [
        d.independent_statistics for d in days
    ]

    complete = bool(days) and all(
        s is not None for s in independent
    )

    if complete and not all(
        s.conservation_valid for s in independent
    ):
        raise ValueError("Invalid independent statistics")

    def total(field):
        return (
            sum(getattr(s, field) for s in independent)
            if complete else None
        )

    denominator = total("battle_requests")

    for field in (
        "independent_requests",
        "cooldown_rejections",
        "conflict_rejections",
    ):
        b[f"independent_{field}_fraction"] = ratio(
            total(field), denominator
        )

    b["independent_near_cooldown_fraction"] = ratio(
        total("near_cooldown_requests"),
        sum(s.cooldown_remaining.count for s in independent)
        if complete else None,
    )

    for field in (
        "max_cooldown_streak",
        "max_requests_per_second",
        "max_burst_size",
    ):
        b[f"independent_{field}"] = (
            max(getattr(s, field) for s in independent)
            if complete else None
        )

    count, mean, cv = merge_statistics(
        (s.independent_intervals for s in independent)
        if complete else ()
    )

    context["independent_interval_samples"] = count
    b["independent_interval_mean"] = mean
    b["independent_interval_cv"] = cv

    # 欠損した観測を正常操作として扱わない
    fishing = (
        collect_fishing_features(days)
        if days and context["fishing_observed_days"] == len(days)
        else {}
    )

    for key in (
        "fishing_requests",
        "completed_sessions",
        "duration_samples",
        "interval_samples",
    ):
        context[f"fishing_{key}"] = fishing.get(key)

    for i in range(1, 13):
        key = f"J{i:02d}"
        b[key] = fishing.get(key)

    # 資産監査は行動特徴量から分離
    asset = extract_asset_features(days)

    for group in (b, context, asset):
        if any(
            v is not None
            and (
                type(v) not in (int, float)
                or not isfinite(v)
                or v < 0
            )
            for v in group.values()
        ):
            raise ValueError("Non-finite or negative feature")

    return A9Features(b, context, asset)
